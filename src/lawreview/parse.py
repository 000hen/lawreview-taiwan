import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser

ArticleKey = tuple[int, int]

DIGITS = {
    "零": 0,
    "〇": 0,
    "○": 0,
    "一": 1,
    "二": 2,
    "兩": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
UNITS = {"十": 10, "百": 100, "千": 1000}
DELETED_TEXT = "（刪除）"
CN_NUM = "零〇○一二三四五六七八九十百千"
# The constitution writes items as `一　省縣自治通則`.
ITEM_RE = re.compile(rf"([{CN_NUM}]+)(?:、|[　 ]+)")
SUB_RE = re.compile(rf"（([{CN_NUM}]+)）")


def to_int(text: str) -> int:
    text = text.strip().translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    if text.isdigit():
        return int(text)
    total, digit = 0, 0
    for ch in text:
        if ch in DIGITS:
            digit = DIGITS[ch]
        elif ch in UNITS:
            total += (digit or 1) * UNITS[ch]
            digit = 0
        else:
            raise ValueError(f"not a number: {text}")
    return total + digit


def parse_article_no(raw: str) -> ArticleKey:
    m = re.fullmatch(r"(?:第\s*)?(\d+)(?:-(\d+))?(?:\s*條)?", raw.strip())
    if not m:
        raise ValueError(f"unexpected article number: {raw!r}")
    return int(m.group(1)), int(m.group(2) or 0)


def article_label(key: ArticleKey) -> str:
    return f"第{key[0]}條" + (f"之{key[1]}" if key[1] else "")


@dataclass
class Article:
    key: ArticleKey
    text: str
    deleted: bool


@dataclass
class Law:
    name: str
    pcode: str
    repealed: bool
    articles: dict[ArticleKey, Article] = field(default_factory=dict)
    layout: list[str | ArticleKey] = field(default_factory=list)
    pending: set[ArticleKey] = field(default_factory=set)
    pending_text: set[ArticleKey] = field(default_factory=set)
    category: str = ""
    former_names: list[str] = field(default_factory=list)
    order: bool = False
    """A regulation (命令) rather than an act; regulations are only citation targets."""

    def existing(self) -> set[ArticleKey]:
        return {k for k, a in self.articles.items() if not a.deleted}


ROC_DATE_RE = re.compile(rf"([{CN_NUM}]+)年([{CN_NUM}]+)月([{CN_NUM}]+)日")
CLAUSE_SPLIT_RE = re.compile(rf"\d\.(?=[{CN_NUM}])")
PENDING_MARK_RE = re.compile(r"由行政院.*?定之|另定之|以命令定之")
EFFECTIVE_ON_RE = re.compile(rf"自([{CN_NUM}]+年[{CN_NUM}]+月[{CN_NUM}]+日)起?施行")
AFTER_PROMULGATION_RE = re.compile(rf"自公布日?後?([{CN_NUM}]+)個?(月|年)後?施行")
CHANGED_ARTICLES_RE = re.compile(
    r"(增訂|制定|修正)(?:公布)?之?((?:第[\d\-～、]+條(?!第)(?:條文)?[、及]?)+)"
)
WHOLE_LAW_RE = re.compile(r"制定(?:公布)?之?全文")
FORMER_NAME_RE = re.compile(r"原名稱[：:]([^：:；;]{1,60}?)[；;：:]新名稱")


@dataclass
class Dataset:
    source_date: date
    laws: list[Law]


def roc_date(text: str) -> date:
    y, m, d = ROC_DATE_RE.search(text).groups()
    return date(to_int(y) + 1911, to_int(m), to_int(d))


def _clause_pending(clause: str, source_date: date) -> bool:
    if PENDING_MARK_RE.search(clause):
        return True
    if m := EFFECTIVE_ON_RE.search(clause):
        return roc_date(m.group(1)) > source_date
    m = AFTER_PROMULGATION_RE.search(clause)
    if m and ROC_DATE_RE.search(clause):
        base = roc_date(clause)
        months = to_int(m.group(1)) * (12 if m.group(2) == "年" else 1) + base.month - 1
        return (
            date(base.year + months // 12, months % 12 + 1, min(base.day, 28))
            > source_date
        )
    return False


def _article_span(text: str, keys: list[ArticleKey]) -> set[ArticleKey]:
    """Articles named by `1～3、5-1`, expanding ranges over the law's own article keys."""
    found = set()
    for part in text.split("、"):
        ends = [parse_article_no(p) for p in part.split("～")]
        found |= {k for k in keys if ends[0] <= k <= ends[-1]}
    return found


def pending_articles(
    effective_date: str, note: str, keys: list[ArticleKey], source_date: date
) -> tuple[set[ArticleKey], set[ArticleKey]]:
    """Articles not yet in force at the source date: (added or enacted, amended)."""
    added: set[ArticleKey] = set()
    amended: set[ArticleKey] = set()
    if not effective_date or effective_date <= source_date.strftime("%Y%m%d"):
        return added, amended
    for clause in CLAUSE_SPLIT_RE.split(re.sub(r"\s+", "", note)):
        if not _clause_pending(clause, source_date):
            continue
        if WHOLE_LAW_RE.search(clause) or not re.search(r"第|修正|增訂|刪除", clause):
            return set(keys), set()
        for m in CHANGED_ARTICLES_RE.finditer(clause):
            for span in re.findall(r"第([\d\-～、]+)條(?!第)", m.group(2)):
                (amended if m.group(1) == "修正" else added).update(
                    _article_span(span, keys)
                )
    return added, amended - added


def parse_law_element(el: ET.Element, source_date: date) -> Law:
    url = el.findtext("LawURL") or ""
    m = re.search(r"pcode=(\w+)", url)
    law = Law(
        name=(el.findtext("LawName") or "").strip(),
        pcode=m.group(1) if m else "",
        repealed=(el.findtext("LawAbandonNote") or "").strip() == "廢",
        category=(el.findtext("LawCategory") or "").strip(),
        former_names=FORMER_NAME_RE.findall(re.sub(r"\s+", "", el.findtext("LawHistories") or "")),
        order=(el.findtext("LawLevel") or "").strip() == "命令",
    )
    for child in el.iter("Article"):
        # The official schema misspells "Content".
        text = (child.find("ArticleConctent").text or "").strip()
        if child.findtext("ArticleType") == "C":
            law.layout.append(text)
        else:
            key = parse_article_no(child.findtext("ArticleNo") or "")
            law.articles[key] = Article(key, text, text == DELETED_TEXT)
            law.layout.append(key)
    effective = (el.findtext("LawEffectiveDate") or "").strip()
    added, amended = pending_articles(
        effective, el.findtext("LawEffectiveNote") or "", sorted(law.articles), source_date
    )
    law.pending, law.pending_text = added, added | amended
    return law


def parse_xml(data: bytes) -> Dataset:
    root = ET.fromstring(data)
    if root.tag != "Laws":
        raise ValueError(f"unexpected root <{root.tag}>; delete the cached ZIP and download it again")
    source_date = date(
        *map(int, re.match(r"(\d+)/(\d+)/(\d+)", root.get("UpdateDate", "")).groups())
    )
    return Dataset(
        source_date, [parse_law_element(el, source_date) for el in root.findall("Law")]
    )


def load_zip(path: str) -> Dataset:
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".xml"))
        return parse_xml(z.read(name))


@dataclass
class Line:
    text: str
    para: int
    item: int
    sub: int


class _ArticlePageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.articles: dict[ArticleKey, list[tuple[str, bool]]] = {}
        self.current: ArticleKey | None = None
        self.in_col_no = False
        self.line: list[str] | None = None
        self.show_number = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag == "div" and "col-no" in classes:
            self.in_col_no = True
        elif tag == "a" and self.in_col_no and a.get("name"):
            self.current = parse_article_no(a["name"])
            self.articles[self.current] = []
            self.in_col_no = False
        elif (
            tag == "div"
            and self.current
            and any(c.startswith("line-") for c in classes)
        ):
            self.line = []
            self.show_number = "show-number" in classes

    def handle_endtag(self, tag):
        if tag == "div" and self.in_col_no:
            self.in_col_no = False
        elif tag == "div" and self.line is not None:
            self.articles[self.current].append(
                ("".join(self.line).strip(), self.show_number)
            )
            self.line = None

    def handle_data(self, data):
        if self.line is not None:
            self.line.append(data)


def structure_lines(raw: list[tuple[str, bool]]) -> list[Line]:
    """Paragraphs come from the show-number flag; items and sub-items from sequential numbering."""
    has_show_number = any(show for _, show in raw)
    para = item = sub = 0
    lines = []
    for text, show in raw:
        item_m, sub_m = ITEM_RE.match(text), SUB_RE.match(text)
        if show or (not has_show_number and para == 0):
            para, item, sub = para + 1, 0, 0
        elif item_m and to_int(item_m.group(1)) == item + 1:
            item, sub = item + 1, 0
        elif sub_m and item and to_int(sub_m.group(1)) == sub + 1:
            sub += 1
        lines.append(Line(text, para, item, sub))
    return lines


def plain_lines(text: str) -> list[Line]:
    """Article lines without HTML structure: every line is its own paragraph."""
    return [Line(line.strip(), i, 0, 0) for i, line in enumerate(text.split("\n"), 1)]


def parse_html(html: str) -> dict[ArticleKey, list[Line]]:
    parser = _ArticlePageParser()
    parser.feed(html)
    return {key: structure_lines(raw) for key, raw in parser.articles.items()}


Structure = dict[ArticleKey, list[list[int]]]


def structure_of(articles: dict[ArticleKey, list[Line]]) -> Structure:
    """Per article: one entry per paragraph, holding the sub-item count of each item."""
    result: Structure = {}
    for key, lines in articles.items():
        paras: list[list[int]] = []
        for line in lines:
            while len(paras) < line.para:
                paras.append([])
            items = paras[line.para - 1]
            while len(items) < line.item:
                items.append(0)
            if line.item:
                items[line.item - 1] = max(items[line.item - 1], line.sub)
        result[key] = paras
    return result
