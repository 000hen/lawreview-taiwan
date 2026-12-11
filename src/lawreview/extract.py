import re
from dataclasses import dataclass

from .parse import ArticleKey, Law, to_int

NUM = r"[0-9０-９零〇○一二三四五六七八九十百千兩]+"
ARTICLE_RE = re.compile(
    rf"第({NUM})條(?:之({NUM})(?![0-9０-９零〇○一二三四五六七八九十百千兩億萬元定]))?((?:第{NUM}[項款目])*)"
)
PARA_RE = re.compile(rf"^第({NUM})項")
ITEM_RE = re.compile(rf"第({NUM})款")
ABBREVIATION_NOTE_RE = re.compile(r"（以下簡稱[^）]*）")
SENTENCE_RE = re.compile(r"(?:「[^」]*」|[^。\n])+")
RANGE_GAP_RE = re.compile(rf"(?:第{NUM}[項款目])*至")
INTERNAL_MARK = r"本(?:施行)?(?:法|條例|通則|律|憲法)"
SAME_LAW_MARK = r"(?:同|該)(法|條例|通則)"
UNKNOWN_LAW_RE = re.compile(
    r"[一-鿿]{1,12}(?:法|條例|通則|律|細則|規則|辦法|規程|公約)(?:（[^）]*）)?$"
)
UNKNOWN_LAW_LEAD_RE = re.compile(r"^.*(?:依|適用|準用|違反|再任|應由|曾犯|不受)")
ATTACHED_RE = re.compile(
    r"(?:（[^）]*）)?(?:[^，、；]{0,12}?(?:編|章|節|總則|分則|前|後|之))?"
)
HISTORICAL_RE = re.compile(
    r"修正(?:公布|施行|通過|生效)?(?:之|前|後|條文)|行為時|施行前|刪除"
)
EFFECTIVE_CLAUSE_RE = re.compile(r"自[^，]{0,30}施行|施行日期")
AUTHORITY_RE = re.compile(
    r"^本(?:施行)?(?:法|條例|通則|辦法|細則|規則|規程|準則|標準)依.*(?:制定|訂定)|^依.*(?:制定|訂定)本(?:法|條例|通則)"
)

ITEM_LINE_RE = re.compile(r"[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）")

INTERNAL = ""


@dataclass
class Ref:
    text: str
    start: ArticleKey
    end: ArticleKey
    external: str | None
    historical: bool
    fallback: str | None = None
    authority: bool = False
    span: tuple[int, int] = (0, 0)
    para: int = 0
    item: int = 0
    written: str | None = None
    """The law as written when it differs from `external`: an abbreviation or 同法・該條例."""


class Extractor:
    def __init__(self, known_names: list[str], abbreviations: dict[str, str] | None = None):
        self.known_names = known_names
        self.abbreviations = abbreviations or {}
        names = sorted(set(known_names) | set(self.abbreviations), key=len, reverse=True)
        self.names_re = "|".join(re.escape(n) for n in names)
        self.mention_re = re.compile(f"{INTERNAL_MARK}|{SAME_LAW_MARK}|{self.names_re}")

    def for_law(self, text: str) -> "Extractor":
        """This extractor plus the abbreviations a law defines anywhere in `text` (`幼兒教育及照顧法（以下簡稱幼照法）`)."""
        # A 該條例 defined for a law outside the dataset keeps meaning that law, so it maps to itself.
        found = {
            m.group(0)[5:-1]: m.group(0)[5:-1]
            for m in re.finditer(f"（以下簡稱(?:{SAME_LAW_MARK})）", text)
        }
        found |= {
            m.group(2): self.abbreviations.get(m.group(1), m.group(1))
            for m in re.finditer(f"({self.names_re})（以下簡稱([^）]{{1,10}})）", text)
            if not re.fullmatch(INTERNAL_MARK, m.group(2))
        }
        if not found:
            return self
        return Extractor(self.known_names, {**self.abbreviations, **found})

    def scope_marker(self, gap: str) -> tuple[str | None, bool]:
        """Scope named since the previous reference (INTERNAL, a law name, or None) and whether it is attached."""
        notes_masked = ABBREVIATION_NOTE_RE.sub(lambda m: "（" * len(m.group(0)), gap)
        mentions = list(self.mention_re.finditer(notes_masked))
        unknown = UNKNOWN_LAW_RE.search(gap)
        unknown_name = re.sub(r"（.*", "", unknown.group(0)) if unknown else ""
        if unknown and (not mentions or mentions[-1].end() < unknown.start() + len(unknown_name)):
            return UNKNOWN_LAW_LEAD_RE.sub("", unknown_name), True
        if not mentions:
            return None, False
        last = mentions[-1]
        name = INTERNAL if re.fullmatch(INTERNAL_MARK, last.group(0)) else last.group(0)
        return name, bool(ATTACHED_RE.fullmatch(gap, last.end()))

    def sentence_refs(
        self, sentence: str, offset: int = 0, lead: str | None = None
    ) -> list[Ref]:
        refs: list[Ref] = []
        scope: str | None = INTERNAL
        fallback: str | None = lead
        prev_start = prev_end = 0
        for m in ARTICLE_RE.finditer(sentence):
            key = (to_int(m.group(1)), to_int(m.group(2)) if m.group(2) else 0)
            if refs and RANGE_GAP_RE.fullmatch(sentence, prev_end, m.start()):
                refs[-1].end = key
                refs[-1].text = sentence[prev_start : m.end()]
                refs[-1].span = (offset + prev_start, offset + m.end())
                prev_end = m.end()
                continue
            gap = sentence[prev_end : m.start()]
            marker, attached = self.scope_marker(gap)
            if marker is not None and (attached or not marker):
                scope, fallback = marker, None
            elif marker is not None:
                scope, fallback = INTERNAL, marker
            elif "，" in gap and scope:
                scope, fallback = INTERNAL, scope
            tail = m.group(3)
            para = PARA_RE.match(tail)
            item = ITEM_RE.search(tail)
            historical = bool(
                HISTORICAL_RE.search(sentence, 0, m.start())
                or EFFECTIVE_CLAUSE_RE.search(sentence)
            )
            authority = bool(AUTHORITY_RE.match(sentence))
            refs.append(
                Ref(
                    m.group(0),
                    key,
                    key,
                    scope or None,
                    historical,
                    fallback,
                    authority,
                    (offset + m.start(), offset + m.end()),
                    to_int(para.group(1)) if para else 0,
                    to_int(item.group(1)) if item else 0,
                )
            )
            prev_start, prev_end = m.start(), m.end()
        return refs

    def lead_law(self, line: str) -> str | None:
        """Last other law named in a line that introduces a list (`犯刑法下列之罪者，除本法另有規定外，…：`)."""
        if not line.rstrip().endswith("："):
            return None
        names = [
            m.group(0)
            for m in self.mention_re.finditer(line)
            if not re.fullmatch(f"{INTERNAL_MARK}|{SAME_LAW_MARK}", m.group(0))
        ]
        return names[-1] if names else None

    def refs(self, text: str) -> list[Ref]:
        """References per sentence; list items under a lead-in line fall back to the law that line names."""
        refs: list[Ref] = []
        lead = None
        offset = 0
        for line in text.split("\n"):
            if not ITEM_LINE_RE.match(line.lstrip()):
                lead = None
            for s in SENTENCE_RE.finditer(line):
                refs += self.sentence_refs(s.group(0), offset + s.start(), lead)
            lead = self.lead_law(line) or lead
            offset += len(line) + 1
        self.resolve_names(text, refs)
        return refs

    def resolve_names(self, text: str, refs: list[Ref]) -> None:
        """Expand abbreviations, and point 同法・該條例 at the law named last before it."""
        named: list[tuple[int, str | None]] = []
        for m in self.mention_re.finditer(ABBREVIATION_NOTE_RE.sub(lambda n: "（" * len(n.group(0)), text)):
            name = m.group(0)
            if same := re.fullmatch(SAME_LAW_MARK, name):
                previous = named[-1][1] if named else None
                named.append((m.start(), previous if previous and previous.endswith(same.group(1)) else None))
            else:
                named.append((m.start(), None if re.fullmatch(INTERNAL_MARK, name) else self.abbreviations.get(name, name)))
        for ref in refs:
            written = ref.external
            if written in self.abbreviations:
                ref.external = self.abbreviations[written]
            elif written and re.fullmatch(SAME_LAW_MARK, written):
                marks = [name for start, name in named if start < ref.span[0]]
                ref.external = (marks[-1] if marks else None) or written
            if ref.external != written:
                ref.written = written
            ref.fallback = self.abbreviations.get(ref.fallback, ref.fallback)


ENACTMENT_SUFFIX_RE = re.compile(r"（[^（）]*制定）$")


def law_aliases(name: str) -> set[str]:
    """Names a law is cited by: the dataset drops 中華民國 in citations and tags same-name laws with `（新 84.08.09 制定）`."""
    base = ENACTMENT_SUFFIX_RE.sub("", name)
    return {name, base, name.removeprefix("中華民國"), base.removeprefix("中華民國")}


def known_law_names(laws: list[Law]) -> list[str]:
    return sorted({alias for law in laws for alias in law_aliases(law.name)})
