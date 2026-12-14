"""Rules that decide each 第X條 citation, one per file. `Extractor.refs` runs `RULES` in this order on
every citation; each rule reads and updates one shared `Scan`. A new rule is a `Rule` subclass in its own file,
added to `RULES` where it belongs."""

from .assign_scope import AssignScope
from .authority_clause import AuthorityClause
from .comma_ends_scope import CommaEndsScope
from .historical_context import HistoricalContext
from .join_range import JoinRange
from .named_law import NamedLaw
from .resolve_names import ResolveNames
from .scan import INTERNAL, Ref, Rule, Scan, Step, track_name
from .subdivision import Subdivision

RULES: list[Rule] = [
    JoinRange(),
    NamedLaw(),
    CommaEndsScope(),
    AssignScope(),
    ResolveNames(),
    HistoricalContext(),
    AuthorityClause(),
    Subdivision(),
]

__all__ = ["INTERNAL", "RULES", "Ref", "Rule", "Scan", "Step", "track_name"]
