from ..lex import SAME_MARKS
from .scan import Rule, Scan, Step


class ResolveNames(Rule):
    """Abbreviations to full names; 同法・該條例 to the law named last before it."""

    def apply(self, scan: Scan, step: Step) -> bool:
        written = step.ref.external
        if written in scan.abbreviations:
            step.ref.external = scan.abbreviations[written]
        elif written in SAME_MARKS:
            step.ref.external = scan.last_named or written
        if step.ref.external != written:
            step.ref.written = written
        return False
