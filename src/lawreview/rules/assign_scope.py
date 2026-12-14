from .scan import Rule, Scan, Step


class AssignScope(Rule):
    def apply(self, scan: Scan, step: Step) -> bool:
        step.ref.external = scan.scope or None
        step.ref.fallback = scan.abbreviations.get(scan.fallback, scan.fallback)
        return False
