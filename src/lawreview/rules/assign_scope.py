from .scan import Rule, Scan, Step, resolve_name


class AssignScope(Rule):
    def apply(self, scan: Scan, step: Step) -> bool:
        step.ref.external = scan.scope or None
        step.ref.fallback = resolve_name(scan, scan.fallback)
        return False
