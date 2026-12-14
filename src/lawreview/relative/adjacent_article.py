from ..lex import NUM
from ..parse import to_int
from .base import ITEM_TAIL, RelativeRule, last_item


class AdjacentArticle(RelativeRule):
    """`前條`, `次條` by article order, with the paragraph and items written after them."""

    pattern = rf"([前次]條)(?:第({NUM})項)?(?:{ITEM_TAIL})?"

    def target(self, m, prefix, key, line, order):
        i = order.index(key) + (-1 if m.group(1) == "前條" else 1)
        if not 0 <= i < len(order):
            return None
        para = to_int(m.group(2)) if m.group(2) else 0
        return order[i], para, last_item(m.group(3), m.group(4))
