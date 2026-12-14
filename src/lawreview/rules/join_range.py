import re

from ..lex import NUM
from .scan import Rule, Scan, Step

RANGE_GAP_RE = re.compile(rf"(?:第{NUM}[項款目])*至")


class JoinRange(Rule):
    """`第三條至第五條` is one reference with both ends."""

    def apply(self, scan: Scan, step: Step) -> bool:
        if not (scan.joinable and RANGE_GAP_RE.fullmatch(step.gap)):
            return False
        last = scan.refs[-1]
        last.end = step.ref.start
        last.span = (last.span[0], step.token.end)
        last.text = scan.text[last.span[0] : step.token.end]
        return True
