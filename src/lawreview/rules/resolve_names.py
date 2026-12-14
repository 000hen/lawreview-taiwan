from .scan import Rule, Scan, Step, resolve_name


class ResolveNames(Rule):
    """Abbreviations to full names; 同法・該條例 to the law named last before it."""

    def apply(self, scan: Scan, step: Step) -> bool:
        written = step.ref.external
        step.ref.external = resolve_name(scan, written)
        if step.ref.external != written:
            step.ref.written = written
        return False
