"""Text → references.

`lex` reads a text once, left to right, into tokens: law names (the longest known name at each
position, from a trie), 本法・同法 marks, `（以下簡稱…）` notes and 第X條 citations. `Extractor.refs`
then walks the tokens sentence by sentence and runs `RULES` on every citation; each rule reads and
updates one shared `Scan`.
"""

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property

from .parse import ArticleKey, Law, to_int

NUM = r"[0-9０-９零〇○一二三四五六七八九十百千兩]+"
ARTICLE_RE = re.compile(
    rf"第({NUM})條(?:之({NUM})(?![0-9０-９零〇○一二三四五六七八九十百千兩億萬元定]))?((?:第{NUM}[項款目])*)"
)
PARA_RE = re.compile(rf"^第({NUM})項")
ITEM_RE = re.compile(rf"第({NUM})款")
SENTENCE_RE = re.compile(r"(?:「[^」]*」|[^。\n])+")
RANGE_GAP_RE = re.compile(rf"(?:第{NUM}[項款目])*至")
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
EFFECTIVE_CLAUSE_RE = re.compile(r"自[^，]{0,30}施行|施行日期|修正之?條文施行後[^。；]{0,30}始適用")
AUTHORITY_RE = re.compile(
    r"^本(?:施行)?(?:法|條例|通則|辦法|細則|規則|規程|準則|標準)依.*(?:制定|訂定)|^依.*(?:制定|訂定)本(?:法|條例|通則)"
)
ITEM_LINE_RE = re.compile(r"[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）")

INTERNAL = ""
LAW_KINDS = ("法", "條例", "通則")
SELF_MARKS = [f"本{x}{kind}" for x in ("", "施行") for kind in ("法", "條例", "通則", "律", "憲法")]
SAME_MARKS = [f"{x}{kind}" for x in "同該" for kind in LAW_KINDS]
NOTE_OPEN = "（以下簡稱"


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


# ── Tokens ──

LAW, SELF, SAME, NOTE, ARTICLE = "law", "self", "same", "note", "article"


@dataclass(frozen=True)
class Token:
    kind: str
    start: int
    end: int
    text: str
    """LAW, SELF, SAME: the words; NOTE: the abbreviation inside the note; ARTICLE: the citation."""
    match: re.Match | None = field(default=None, compare=False)


class Trie:
    def __init__(self, words: dict[str, str]):
        self.root: dict = {}
        self.add(words)

    def add(self, words: dict[str, str]) -> None:
        for word, kind in words.items():
            node = self.root
            for char in word:
                node = node.setdefault(char, {})
            node[None] = kind

    def longest(self, text: str, i: int) -> tuple[int, str] | None:
        """End and kind of the longest word starting at `i`."""
        node, found = self.root, None
        for j in range(i, len(text)):
            node = node.get(text[j])
            if node is None:
                break
            if None in node:
                found = (j + 1, node[None])
        return found


def lex(text: str, names: Trie) -> list[Token]:
    """Citations, notes and the longest name at each position; a name never starts inside another token."""
    articles = {m.start(): m for m in ARTICLE_RE.finditer(text)}
    tokens: list[Token] = []
    i = 0
    while i < len(text):
        if text[i] not in names.root and text[i] != "（" and i not in articles:
            i += 1
            continue
        if m := articles.get(i):
            tokens.append(Token(ARTICLE, i, m.end(), m.group(0), m))
            i = m.end()
            continue
        if text.startswith(NOTE_OPEN, i) and (close := text.find("）", i)) >= 0:
            tokens.append(Token(NOTE, i, close + 1, text[i + len(NOTE_OPEN) : close]))
            i = close + 1
            continue
        if hit := names.longest(text, i):
            end, kind = hit
            tokens.append(Token(kind, i, end, text[i:end]))
            i = end
            continue
        i += 1
    return tokens


# ── Rules ──


@dataclass
class Scan:
    """What the rules read and update while walking one text."""

    text: str
    abbreviations: dict[str, str]
    refs: list[Ref] = field(default_factory=list)
    sentence: tuple[int, int] = (0, 0)
    scope: str | None = INTERNAL
    """Law a citation belongs to unless something else is named: INTERNAL, a law name, or None."""
    fallback: str | None = None
    """Law to try when this law has no such article: named loosely, before a comma, or by a lead-in line."""
    joinable: bool = False
    """Whether the sentence already has a citation that a `至` can extend."""
    last_named: str | None = None
    """Law the next 同法・該條例 points at."""


@dataclass
class Step:
    """One 第X條 citation and the text since the previous citation of its sentence."""

    token: Token
    gap: str
    names: list[Token]
    ref: Ref

    @cached_property
    def marker(self) -> tuple[str | None, bool]:
        """Law named last in the gap (INTERNAL, a name, or None) and whether it is attached to the citation."""
        unknown = UNKNOWN_LAW_RE.search(self.gap)
        unknown_name = re.sub(r"（.*", "", unknown.group(0)) if unknown else ""
        gap_start = self.token.start - len(self.gap)
        last = self.names[-1] if self.names else None
        if unknown and (not last or last.end - gap_start < unknown.start() + len(unknown_name)):
            return UNKNOWN_LAW_LEAD_RE.sub("", unknown_name), True
        if not last:
            return None, False
        name = INTERNAL if last.kind == SELF else last.text
        return name, bool(ATTACHED_RE.fullmatch(self.gap, last.end - gap_start))


Rule = Callable[[Scan, Step], bool]
"""Reads the citation and the scan; True when it consumed the citation, so later rules and the ref are skipped."""


def join_range(scan: Scan, step: Step) -> bool:
    """`第三條至第五條` is one reference with both ends."""
    if not (scan.joinable and RANGE_GAP_RE.fullmatch(step.gap)):
        return False
    last = scan.refs[-1]
    last.end = step.ref.start
    last.span = (last.span[0], step.token.end)
    last.text = scan.text[last.span[0] : step.token.end]
    return True


def named_law(scan: Scan, step: Step) -> bool:
    """A law named right before the citation sets its scope; one named loosely (`依公司法之規定…第X條`) is only a fallback."""
    marker, attached = step.marker
    if marker is None:
        return False
    if attached or marker == INTERNAL:
        scan.scope, scan.fallback = marker, None
    else:
        scan.scope, scan.fallback = INTERNAL, marker
    return False


def comma_ends_scope(scan: Scan, step: Step) -> bool:
    """Past a `，` with no law named, the earlier law is only a fallback."""
    if step.marker[0] is None and "，" in step.gap and scan.scope:
        scan.scope, scan.fallback = INTERNAL, scan.scope
    return False


def assign_scope(scan: Scan, step: Step) -> bool:
    step.ref.external = scan.scope or None
    step.ref.fallback = scan.abbreviations.get(scan.fallback, scan.fallback)
    return False


def resolve_names(scan: Scan, step: Step) -> bool:
    """Abbreviations to full names; 同法・該條例 to the law named last before it."""
    written = step.ref.external
    if written in scan.abbreviations:
        step.ref.external = scan.abbreviations[written]
    elif written in SAME_MARKS:
        step.ref.external = scan.last_named or written
    if step.ref.external != written:
        step.ref.written = written
    return False


def historical_context(scan: Scan, step: Step) -> bool:
    """Citations after 修正…之、行為時、施行前… or in an effective-date clause point at an old version."""
    start, end = scan.sentence
    step.ref.historical = bool(
        HISTORICAL_RE.search(scan.text, start, step.token.start)
        or EFFECTIVE_CLAUSE_RE.search(scan.text[start:end])
    )
    return False


def authority_clause(scan: Scan, step: Step) -> bool:
    """`本法依○○法第X條制定之`."""
    start, end = scan.sentence
    step.ref.authority = bool(AUTHORITY_RE.match(scan.text[start:end]))
    return False


def subdivision(scan: Scan, step: Step) -> bool:
    tail = step.token.match.group(3)
    para, item = PARA_RE.match(tail), ITEM_RE.search(tail)
    step.ref.para = to_int(para.group(1)) if para else 0
    step.ref.item = to_int(item.group(1)) if item else 0
    return False


RULES: list[Rule] = [
    join_range,
    named_law,
    comma_ends_scope,
    assign_scope,
    resolve_names,
    historical_context,
    authority_clause,
    subdivision,
]


def track_name(scan: Scan, token: Token) -> None:
    """Keep the law a later 同法・該條例 points at; one of another kind (`同條例` after 民法) points nowhere."""
    if token.kind == LAW:
        scan.last_named = scan.abbreviations.get(token.text, token.text)
    elif token.kind == SELF:
        scan.last_named = None
    elif token.kind == SAME:
        named = scan.last_named
        scan.last_named = named if named and named.endswith(token.text[1:]) else None


# ── Extractor ──


class Extractor:
    def __init__(self, known_names: list[str]):
        words = {name: LAW for name in known_names}
        words |= {mark: SELF for mark in SELF_MARKS} | {mark: SAME for mark in SAME_MARKS}
        self.names = Trie(words)
        self.abbreviations: dict[str, str] = {}

    def for_law(self, text: str) -> "Extractor":
        """This extractor plus the abbreviations a law defines anywhere in `text` (`幼兒教育及照顧法（以下簡稱幼照法）`).
        A 該條例 defined for a law outside the dataset keeps meaning that law, so it maps to itself."""
        if NOTE_OPEN not in text:
            return self
        found = {}
        previous = None
        for token in lex(text, self.names):
            if token.kind == NOTE and token.text in SAME_MARKS:
                found.setdefault(token.text, token.text)
            if (
                token.kind == NOTE
                and previous
                and previous.kind == LAW
                and previous.end == token.start
                and 0 < len(token.text) <= 10
                and token.text not in SELF_MARKS
            ):
                found[token.text] = previous.text
            previous = token
        if not found:
            return self
        law = copy.copy(self)
        law.abbreviations = found
        extra = {abbreviation: LAW for abbreviation in found if abbreviation not in SAME_MARKS}
        law.names = copy.deepcopy(self.names)
        law.names.add(extra)
        return law

    def refs(self, text: str) -> list[Ref]:
        """References per sentence; list items under a lead-in line fall back to the law that line names."""
        scan = Scan(text, self.abbreviations)
        tokens = iter(lex(text, self.names))
        token = next(tokens, None)
        lead = None
        offset = 0
        for line in text.split("\n"):
            if not ITEM_LINE_RE.match(line.lstrip()):
                lead = None
            line_laws = []
            for s in SENTENCE_RE.finditer(line):
                start, end = offset + s.start(), offset + s.end()
                scan.sentence = (start, end)
                scan.scope, scan.fallback, scan.joinable = INTERNAL, lead, False
                gap_start, names = start, []
                while token and token.start < end:
                    if token.start < start:
                        pass
                    elif token.kind == ARTICLE:
                        self.cite(scan, token, text[gap_start : token.start], names)
                        gap_start, names = token.end, []
                    elif token.kind != NOTE:
                        names.append(token)
                        track_name(scan, token)
                        if token.kind == LAW:
                            line_laws.append(token.text)
                    token = next(tokens, None)
            if line.rstrip().endswith("：") and line_laws:
                lead = line_laws[-1]
            offset += len(line) + 1
        return scan.refs

    def cite(self, scan: Scan, token: Token, gap: str, names: list[Token]) -> None:
        m = token.match
        key = (to_int(m.group(1)), to_int(m.group(2)) if m.group(2) else 0)
        step = Step(token, gap, names, Ref(m.group(0), key, key, None, False, span=(token.start, token.end)))
        for rule in RULES:
            if rule(scan, step):
                return
        scan.refs.append(step.ref)
        scan.joinable = True


ENACTMENT_SUFFIX_RE = re.compile(r"（[^（）]*制定）$")


def law_aliases(name: str) -> set[str]:
    """Names a law is cited by: the dataset drops 中華民國 in citations and tags same-name laws with `（新 84.08.09 制定）`."""
    base = ENACTMENT_SUFFIX_RE.sub("", name)
    return {name, base, name.removeprefix("中華民國"), base.removeprefix("中華民國")}


def known_law_names(laws: list[Law]) -> list[str]:
    return sorted({alias for law in laws for alias in law_aliases(law.name)})
