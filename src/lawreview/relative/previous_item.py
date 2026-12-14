from .base import RelativeRule


class PreviousItem(RelativeRule):
    """`前款` is the item before the current one in the same paragraph."""

    pattern = "前款"

    def target(self, m, prefix, key, line, order):
        return (key, line.para, line.item - 1) if line.item > 1 else None
