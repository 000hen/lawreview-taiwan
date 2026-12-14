from .scan import INTERNAL, Rule, Scan, Step


class NamedLaw(Rule):
    """A law named right before the citation sets its scope; one named loosely (`依公司法之規定…第X條`) is only a fallback."""

    def apply(self, scan: Scan, step: Step) -> bool:
        marker, attached = step.marker
        if marker is None:
            return False
        if attached or marker == INTERNAL:
            scan.scope, scan.fallback = marker, None
        else:
            scan.scope, scan.fallback = INTERNAL, marker
        return False
