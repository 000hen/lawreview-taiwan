import re

from .scan import Rule, Scan, Step

HISTORICAL_RE = re.compile(
    r"修正(?:公布|施行|通過|生效)?(?:之|前|後|條文)|行為時|施行前|刪除"
)
EFFECTIVE_CLAUSE_RE = re.compile(r"自[^，]{0,30}施行|施行日期|修正之?條文施行後[^。；]{0,30}始適用")


class HistoricalContext(Rule):
    """Citations after 修正…之、行為時、施行前… or in an effective-date clause point at an old version."""

    def apply(self, scan: Scan, step: Step) -> bool:
        start, end = scan.sentence
        step.ref.historical = bool(
            HISTORICAL_RE.search(scan.text, start, step.token.start)
            or EFFECTIVE_CLAUSE_RE.search(scan.text[start:end])
        )
        return False
