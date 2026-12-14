from .scan import INTERNAL, Rule, Scan, Step


class CommaEndsScope(Rule):
    """Past a `，` with no law named, the earlier law is only a fallback."""

    def apply(self, scan: Scan, step: Step) -> bool:
        if step.marker[0] is None and "，" in step.gap and scan.scope:
            scan.scope, scan.fallback = INTERNAL, scan.scope
        return False
