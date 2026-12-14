import re

from .scan import Rule, Scan, Step

AUTHORITY_RE = re.compile(
    r"^本(?:施行)?(?:法|條例|通則|辦法|細則|規則|規程|準則|標準)依.*(?:制定|訂定)|^依.*(?:制定|訂定)本(?:法|條例|通則)"
)


class AuthorityClause(Rule):
    """`本法依○○法第X條制定之`."""

    def apply(self, scan: Scan, step: Step) -> bool:
        start, end = scan.sentence
        step.ref.authority = bool(AUTHORITY_RE.match(scan.text[start:end]))
        return False
