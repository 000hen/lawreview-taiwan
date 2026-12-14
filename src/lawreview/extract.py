"""Text → references: `lex` reads a text into tokens, then `Extractor.refs` walks them sentence by
sentence and runs `RULES` on every citation."""

import copy
import re

from .lex import (
    ARTICLE,
    ITS_RULES,
    LAW,
    NOTE,
    NOTE_OPEN,
    OLD_LAW,
    RULES_SUFFIX,
    SAME,
    SAME_MARKS,
    SELF,
    SELF_MARKS,
    Token,
    Trie,
    lex,
)
from .parse import Law, to_int
from .rules import INTERNAL, RULES, Ref, Scan, Step, track_name

SENTENCE_RE = re.compile(r"(?:「[^」]*」|[^。\n])+")
ITEM_LINE_RE = re.compile(r"[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）")


class Extractor:
    def __init__(self, known_names: list[str]):
        words = {name: LAW for name in known_names} | {OLD_LAW: LAW}
        words |= {mark: SELF for mark in SELF_MARKS} | {
            mark: SAME for mark in [*SAME_MARKS, ITS_RULES]
        }
        self.names = Trie(words)
        self.abbreviations: dict[str, str] = {}

    def for_law(self, text: str) -> "Extractor":
        """This extractor plus the abbreviations a law defines anywhere in `text` (`幼兒教育及照顧法（以下簡稱幼照法）`),
        and the enforcement rules of each (`退撫法施行細則`). A 該條例 defined for a law outside the dataset keeps
        meaning that law, so it maps to itself."""
        if NOTE_OPEN not in text:
            return self
        found = {}

        def define(abbreviation: str, name: str) -> None:
            if 0 < len(abbreviation) <= 10 and abbreviation not in SELF_MARKS:
                found[abbreviation] = name

        previous = None
        for token in lex(text, self.names):
            if token.kind == NOTE and token.text in SAME_MARKS:
                found.setdefault(token.text, token.text)
            if token.kind == NOTE and previous and previous.kind == LAW and previous.end == token.start:
                define(token.text, previous.text)
            elif token.kind == LAW and token.note and token.note[1]:
                define(*token.note)
            previous = token
        for abbreviation, name in list(found.items()):
            if self.names.has(name + RULES_SUFFIX):
                found.setdefault(abbreviation + RULES_SUFFIX, name + RULES_SUFFIX)
        if not found:
            return self
        law = copy.copy(self)
        law.abbreviations = found
        law.names = self.names.extended(
            {abbreviation: LAW for abbreviation in found if abbreviation not in SAME_MARKS}
        )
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
        step = Step(
            token,
            gap,
            names,
            Ref(m.group(0), key, key, None, False, span=(token.start, token.end)),
        )
        for rule in RULES:
            if rule.apply(scan, step):
                return
        scan.refs.append(step.ref)
        scan.joinable = True


ENACTMENT_SUFFIX_RE = re.compile(r"（[^（）]*制定）$")


def law_aliases(name: str) -> set[str]:
    """Names a law is cited by: the dataset drops 中華民國 in citations and tags same-name laws with `（新 84.08.09 制定）`."""
    base = ENACTMENT_SUFFIX_RE.sub("", name)
    return {name, base, name.removeprefix("中華民國"), base.removeprefix("中華民國")}


def known_law_names(laws: list[Law]) -> list[str]:
    return sorted(
        {alias for law in laws for name in (law.name, *law.former_names) for alias in law_aliases(name)}
    )
