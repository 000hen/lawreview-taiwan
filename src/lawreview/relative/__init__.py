"""Relative references (前條, 前二項, 同款…), one written form per file. `RELATIVE_RE` finds them,
trying the forms in `RELATIVE_RULES` order; `resolve_relative` turns one into a target in this law.
A new form is a `RelativeRule` subclass in its own file, added to `RELATIVE_RULES` where it belongs."""

import re

from ..parse import ArticleKey, Line
from .adjacent_article import AdjacentArticle
from .base import RelativeRule, Target
from .counted import Counted
from .previous_item import PreviousItem
from .previous_paragraph import PreviousParagraph
from .same_item import SameItem
from .same_paragraph import SameParagraph

RELATIVE_RULES: list[RelativeRule] = [
    Counted(),
    AdjacentArticle(),
    PreviousParagraph(),
    SameParagraph(),
    PreviousItem(),
    SameItem(),
]
RELATIVE_RE = re.compile("|".join(f"(?:{rule.pattern})" for rule in RELATIVE_RULES))
_COMPILED = [(re.compile(rule.pattern), rule) for rule in RELATIVE_RULES]


def resolve_relative(
    token: str, prefix: str, key: ArticleKey, line: Line, order: list[ArticleKey]
) -> Target | None:
    """Target of `token`, a match of `RELATIVE_RE`; None when it points before the first or after the last unit."""
    for pattern, rule in _COMPILED:
        if m := pattern.fullmatch(token):
            return rule.target(m, prefix, key, line, order)
    raise ValueError(f"not a relative reference: {token}")


__all__ = ["RELATIVE_RE", "RELATIVE_RULES", "RelativeRule", "Target", "resolve_relative"]
