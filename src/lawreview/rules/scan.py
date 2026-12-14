"""What every rule reads: the shared `Scan` of one text and the `Step` of one citation."""

import re
from dataclasses import dataclass, field
from functools import cached_property

from ..lex import ITS_RULES, LAW, RULES_SUFFIX, SAME, SAME_MARKS, SELF, Token
from ..parse import ArticleKey

UNKNOWN_LAW_RE = re.compile(
    r"[一-鿿]{1,30}(?:法|條例|通則|律|細則|規則|辦法|規程|綱要|標準|準則|要點|公約)(?:（[^）]*）)?$"
)
UNKNOWN_LAW_LEAD_RE = re.compile(r"^.*(?:依|適用|準用|違反|再任|應由|曾犯|不受)")
ATTACHED_RE = re.compile(
    r"(?:（[^）]*）)?(?:[^，、；]{0,12}?(?:編|章|節|總則|分則|前|後|之))?"
)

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
    self_named: bool = False
    """Whether 本法 was named after `last_named`, so 其施行細則 is this law's rules, not that law's."""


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


class Rule:
    """One step in deciding a citation."""

    def apply(self, scan: Scan, step: Step) -> bool:
        """Reads the citation and the scan; True when it consumed the citation, so later rules and the ref are skipped."""
        raise NotImplementedError


def resolve_name(scan: Scan, written: str | None) -> str | None:
    """Abbreviations to full names; 同法・該條例 to the law named last before it; 其施行細則 to that law's rules."""
    if written in scan.abbreviations:
        return scan.abbreviations[written]
    if written in SAME_MARKS:
        return scan.last_named or written
    if written == ITS_RULES and scan.last_named and not scan.self_named:
        return scan.last_named + RULES_SUFFIX
    return written


def track_name(scan: Scan, token: Token) -> None:
    """Keep the law a later 同法・該條例 points at; one of another kind (`同條例` after 民法) points nowhere.
    本法 does not change it: 同法 never means this law."""
    if token.kind == LAW:
        scan.last_named = scan.abbreviations.get(token.text, token.text)
    scan.self_named = token.kind == SELF or (scan.self_named and token.text == ITS_RULES)
    if token.kind == SAME and token.text in SAME_MARKS:
        named = scan.last_named
        scan.last_named = named if named and named.endswith(token.text[1:]) else None
