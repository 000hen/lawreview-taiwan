"""What every relative form shares: its target shape, the `RelativeRule` interface and the
lookups of the paragraph or item named earlier in the sentence."""

import re

from ..lex import NUM
from ..parse import ArticleKey, Line, to_int

Target = tuple[ArticleKey, int, int]

COUNT = "[兩二三四五六七八九十][一二三四五六七八九十]*"
ITEM_TAIL = rf"第({NUM})款(?:至第({NUM})款)?"

LAST_PARA_RE = re.compile(rf"(?:第({NUM})條(?:之({NUM}))?)?(?:第({NUM})|(前))項")
LAST_ITEM_RE = re.compile(
    rf"(?:第({NUM})條(?:之({NUM}))?)?(?:第({NUM})項|(前)項)?第({NUM})款"
)
# `第十三條第一項同款`: the item of that paragraph numbered like the one just cited; only the paragraph is checked.
# `第一項前二款`: the first items of that paragraph.
PARA_BEFORE_ITEM_RE = re.compile(rf"(?:(?:第{NUM}條(?:之{NUM})?)?第{NUM}|前)項$")


class RelativeRule:
    """One written form of a relative reference."""

    pattern: str
    """Regex of the form; `relative.RELATIVE_RE` tries the forms in `RELATIVE_RULES` order."""

    def target(
        self, m: re.Match, prefix: str, key: ArticleKey, line: Line, order: list[ArticleKey]
    ) -> Target | None:
        """Target of the match `m` written in `line` of article `key` after `prefix` in its sentence;
        None when it points before the first or after the last unit."""
        raise NotImplementedError


def last_mention(
    regex: re.Pattern, prefix: str, key: ArticleKey, line: Line
) -> tuple[ArticleKey, int, int]:
    """Article, paragraph, item named last before `同項`/`同款`; the current position when none is named."""
    matches = list(regex.finditer(prefix))
    if not matches:
        return key, line.para, line.item
    g = matches[-1].groups()
    art = (to_int(g[0]), to_int(g[1]) if g[1] else 0) if g[0] else key
    if regex is LAST_PARA_RE:
        return art, to_int(g[2]) if g[2] else line.para - 1, 0
    if g[2]:
        para = to_int(g[2])
    elif g[3]:
        para = line.para - 1
    else:
        para = line.para if art == key else 0
    return art, para, to_int(g[4])


def paragraph_before(prefix: str, key: ArticleKey, line: Line) -> tuple[ArticleKey, int] | None:
    """Article and paragraph written right before an item reference (`第一項前二款`, `前項同款`)."""
    para = PARA_BEFORE_ITEM_RE.search(prefix)
    return last_mention(LAST_PARA_RE, para.group(0), key, line)[:2] if para else None


def last_item(first: str | None, last: str | None) -> int:
    """The item a trailing `第X款(至第Y款)` checks: the last one of a range."""
    return to_int(last or first) if first else 0
