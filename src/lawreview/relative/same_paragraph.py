from .base import ITEM_TAIL, LAST_PARA_RE, RelativeRule, last_item, last_mention


class SameParagraph(RelativeRule):
    """`同項` is the paragraph named last in the sentence (`前項` counts), else the current one."""

    pattern = rf"同項(?:{ITEM_TAIL})?"

    def target(self, m, prefix, key, line, order):
        art, para, _ = last_mention(LAST_PARA_RE, prefix, key, line)
        return art, para, last_item(m.group(1), m.group(2))
