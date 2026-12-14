from ..parse import to_int
from .base import COUNT, RelativeRule, paragraph_before


class Counted(RelativeRule):
    """`前二條`, `前三項`, `前二款` check the farthest unit; `第一項前二款` is the first items of that paragraph."""

    pattern = rf"前({COUNT})([條項款])"

    def target(self, m, prefix, key, line, order):
        count, unit = to_int(m.group(1)), m.group(2)
        if unit == "條":
            i = order.index(key) - count
            return (order[i], 0, 0) if i >= 0 else None
        if unit == "項":
            return (key, line.para - count, 0) if line.para > count else None
        if named := paragraph_before(prefix, key, line):
            art, para = named
            return (art, para, count) if para > 0 else None
        return (key, line.para, line.item - count) if line.item > count else None
