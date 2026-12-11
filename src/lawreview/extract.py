import re
from dataclasses import dataclass

from .parse import ArticleKey, Law, Line, Structure, article_label, structure_of, to_int

NUM = r"[0-9０-９零〇○一二三四五六七八九十百千兩]+"
ARTICLE_RE = re.compile(
    rf"第({NUM})條(?:之({NUM})(?![0-9０-９零〇○一二三四五六七八九十百千兩億萬元定]))?(?:第{NUM}[項款目])*"
)
SENTENCE_RE = re.compile(r"(?:「[^」]*」|[^。\n])+")
RANGE_GAP_RE = re.compile(rf"(?:第{NUM}[項款目])*至")
INTERNAL_MARK = r"本(?:施行)?(?:法|條例|通則|律|憲法)"
SAME_LAW_MARK = r"(?:同|該)(?:法|條例|通則)"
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

RELATIVE_RE = re.compile(r"(前|同)(項|款)|(前|次)條")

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


class Extractor:
    def __init__(self, known_names: list[str]):
        names = sorted(set(known_names), key=len, reverse=True)
        self.mention_re = re.compile(
            "|".join([INTERNAL_MARK, SAME_LAW_MARK] + [re.escape(n) for n in names])
        )

    def scope_marker(self, gap: str) -> tuple[str | None, bool]:
        """Scope named since the previous reference (INTERNAL, a law name, or None) and whether it is attached."""
        mentions = list(self.mention_re.finditer(gap))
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
        return refs


ENACTMENT_SUFFIX_RE = re.compile(r"（[^（）]*制定）$")


def law_aliases(name: str) -> set[str]:
    """Names a law is cited by: the dataset drops 中華民國 in citations and tags same-name laws with `（新 84.08.09 制定）`."""
    base = ENACTMENT_SUFFIX_RE.sub("", name)
    return {name, base, name.removeprefix("中華民國"), base.removeprefix("中華民國")}


def known_law_names(laws: list[Law]) -> list[str]:
    return sorted({alias for law in laws for alias in law_aliases(law.name)})


def parent_law(law: Law, laws_by_name: dict[str, Law]) -> Law | None:
    """The law an enforcement act (X施行法) implements; its bare references may point there."""
    if not law.name.endswith("施行法"):
        return None
    base = law.name.removesuffix("施行法")
    part = re.fullmatch(r"(.+?法)(?:總則|.{1,2}編)", base)
    return laws_by_name.get(base) or (laws_by_name.get(part.group(1)) if part else None)


RELATIVE_TOKEN_RE = re.compile(r"前項|同項|前款|同款|前條|次條")
LAST_PARA_RE = re.compile(rf"(?:第({NUM})條(?:之({NUM}))?)?第({NUM})項")
LAST_ITEM_RE = re.compile(
    rf"(?:第({NUM})條(?:之({NUM}))?)?(?:第({NUM})項|(前)項)?第({NUM})款"
)

# `第十三條第一項同款`: the item of that paragraph numbered like the one just cited; only the paragraph is checked.
PARA_BEFORE_SAME_ITEM_RE = re.compile(rf"(?:第{NUM}條(?:之{NUM})?)?第{NUM}項$")

Target = tuple[ArticleKey, int, int]


def target_label(target: Target) -> str:
    key, para, item = target
    return (
        article_label(key)
        + (f"第{para}項" if para else "")
        + (f"第{item}款" if item else "")
    )


def _last_mention(
    regex: re.Pattern, prefix: str, key: ArticleKey, line: Line
) -> tuple[ArticleKey, int, int]:
    """Article, paragraph, item named last before `同項`/`同款`; the current position when none is named."""
    matches = list(regex.finditer(prefix))
    if not matches:
        return key, line.para, line.item
    g = matches[-1].groups()
    art = (to_int(g[0]), to_int(g[1]) if g[1] else 0) if g[0] else key
    if regex is LAST_PARA_RE:
        return art, to_int(g[2]), 0
    if g[2]:
        para = to_int(g[2])
    elif g[3]:
        para = line.para - 1
    else:
        para = line.para if art == key else 0
    return art, para, to_int(g[4])


def resolve_relative(
    token: str, prefix: str, key: ArticleKey, line: Line, order: list[ArticleKey]
) -> Target | None:
    """Concrete target of a relative reference, or None when it points before the first or after the last unit."""
    if token in ("前條", "次條"):
        i = order.index(key) + (-1 if token == "前條" else 1)
        return (order[i], 0, 0) if 0 <= i < len(order) else None
    if token == "前項":
        return (key, line.para - 1, 0) if line.para > 1 else None
    if token == "前款":
        return (key, line.para, line.item - 1) if line.item > 1 else None
    if token == "同項":
        return _last_mention(LAST_PARA_RE, prefix, key, line)[:2] + (0,)
    if para := PARA_BEFORE_SAME_ITEM_RE.search(prefix):
        return _last_mention(LAST_PARA_RE, para.group(0), key, line)[:2] + (0,)
    return _last_mention(LAST_ITEM_RE, prefix, key, line)


def target_exists(
    target: Target, existing: set[ArticleKey], structure: Structure
) -> bool:
    key, para, item = target
    if key not in existing:
        return False
    paras = structure.get(key, [])
    if para and para > len(paras):
        return False
    if item and (not para or item > len(paras[para - 1])):
        return False
    return True


@dataclass
class Resolved:
    src: ArticleKey
    kind: str
    text: str
    law: str | None
    target: Target | None
    historical: bool = False
    span: tuple[int, int, int] | None = None
    line_text: str = ""


def line_span(text: str, start: int, end: int) -> tuple[int, int, int]:
    """(line index, start, end) of a span of `text`, counted in the stripped line."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", start)
    line = text[line_start : len(text) if line_end < 0 else line_end]
    indent = len(line) - len(line.lstrip())
    shift = line_start + indent
    return text.count("\n", 0, start), start - shift, end - shift


def resolve_explicit(
    law: Law, extractor: Extractor, parent: Law | None = None
) -> list[Resolved]:
    """Explicit 第X條 references; `law` is None for this law, else the cited law's name as written."""
    existing = law.existing()
    resolved = []
    for src, article in law.articles.items():
        if article.deleted:
            continue
        for ref in extractor.refs(article.text):
            targets = list(dict.fromkeys((ref.start, ref.end)))
            external = (
                None
                if ref.external in law_aliases(law.name)
                else ref.external
            )
            if not external and any(t not in existing for t in targets):
                if ref.fallback:
                    external = ref.fallback
                elif parent and all(t in parent.existing() for t in targets):
                    external = parent.name
            text = (external or "") + ref.text
            start, end = ref.span
            if ref.external and external == ref.external and article.text.endswith(external, 0, start):
                start -= len(external)
            span = line_span(article.text, start, end)
            line_text = article.text.split("\n")[span[0]].strip()
            kind = (
                "internal"
                if not external
                else "authority"
                if ref.authority
                else "external"
            )
            resolved += [
                Resolved(src, kind, text, external, (t, 0, 0), ref.historical, span, line_text)
                for t in targets
            ]
    return resolved


def resolve_relative_refs(
    law: Law, articles: dict[ArticleKey, list[Line]], extractor: Extractor
) -> list[Resolved]:
    """前項・同項・前款・同款・前條・次條 resolved to concrete targets in this law."""
    existing = law.existing()
    order = sorted(articles)
    resolved = []
    for key, lines in articles.items():
        if key not in existing:
            continue
        for index, line in enumerate(lines):
            for sentence in SENTENCE_RE.finditer(line.text):
                for m in RELATIVE_TOKEN_RE.finditer(sentence.group(0)):
                    prefix = sentence.group(0)[: m.start()]
                    if m.group(0).startswith("同"):
                        prior = extractor.refs(prefix)
                        if prior and prior[-1].external:
                            continue
                    target = resolve_relative(m.group(0), prefix, key, line, order)
                    text = f"{m.group(0)}->{target_label(target) if target else 'none'}"
                    start = sentence.start() + m.start()
                    span = (index, start, start + len(m.group(0)))
                    resolved.append(
                        Resolved(key, "relative", text, None, target, False, span, line.text)
                    )
    return resolved


def law_index(laws: list[Law]) -> dict[str, Law]:
    """Law by each of its aliases; a current law wins over a repealed one of the same name."""
    index = {}
    for law in sorted(laws, key=lambda law: not law.repealed):
        for alias in law_aliases(law.name):
            index[alias] = law
    return index


def status(
    ref: Resolved, law: Law, structure: Structure, index: dict[str, Law]
) -> str | None:
    """None when the target exists and is in force; otherwise historical (old-version context, not an issue),
    unparsed (cited law unknown), target_missing, target_deleted, or not_in_force."""
    target_law = index.get(ref.law) if ref.law else law
    if target_law is None:
        return "unparsed"
    existing = target_law.existing()
    if ref.target and target_exists(
        ref.target, existing, structure if target_law is law else {}
    ):
        pending = (
            ref.target[0] in target_law.pending and ref.src not in law.pending_text
        )
        return "not_in_force" if pending and not ref.historical else None
    if ref.historical:
        return "historical"
    if (
        ref.target
        and ref.target[0] in target_law.articles
        and ref.target[0] not in existing
    ):
        return "target_deleted"
    return "target_missing"
