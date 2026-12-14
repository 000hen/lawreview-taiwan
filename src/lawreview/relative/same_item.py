from .base import LAST_ITEM_RE, RelativeRule, last_mention, paragraph_before


class SameItem(RelativeRule):
    """`同款` is the item named last in the sentence; right after a paragraph (`第十三條第一項同款`)
    only that paragraph is checked."""

    pattern = "同款"

    def target(self, m, prefix, key, line, order):
        if named := paragraph_before(prefix, key, line):
            art, para = named
            return (art, para, 0) if para > 0 else None
        return last_mention(LAST_ITEM_RE, prefix, key, line)
