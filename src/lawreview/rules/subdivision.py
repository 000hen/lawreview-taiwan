import re

from ..lex import NUM
from ..parse import to_int
from .scan import Rule, Scan, Step

PARA_RE = re.compile(rf"^第({NUM})項")
ITEM_RE = re.compile(rf"第({NUM})款")


class Subdivision(Rule):
    def apply(self, scan: Scan, step: Step) -> bool:
        tail = step.token.match.group(3)
        para, item = PARA_RE.match(tail), ITEM_RE.search(tail)
        step.ref.para = to_int(para.group(1)) if para else 0
        step.ref.item = to_int(item.group(1)) if item else 0
        return False
