from .base import ITEM_TAIL, RelativeRule, last_item


class PreviousParagraph(RelativeRule):
    """`前項`, with the items written after it."""

    pattern = rf"前項(?:{ITEM_TAIL})?"

    def target(self, m, prefix, key, line, order):
        if line.para <= 1:
            return None
        return key, line.para - 1, last_item(m.group(1), m.group(2))
