import re

from .parse import Article, ArticleKey, Law, Line, article_label, plain_lines

Place = tuple[int, int, int]


def article_key(key: ArticleKey) -> str:
    return f"{key[0]}-{key[1]}"


def display_lines(article: Article, html_lines: list[Line] | None) -> list[Line]:
    """HTML lines when they carry the same text as the XML article, otherwise one paragraph per XML line."""
    plain = plain_lines(article.text)
    if html_lines and [line.text for line in html_lines] == [
        line.text for line in plain
    ]:
        return html_lines
    return plain


def locate(
    lines: list[Line], span: tuple[int, int, int], surface: str
) -> tuple[int, int, int] | None:
    """The span in `lines`; searched for by its text when the lines differ from the ones it was found in."""
    index, start, end = span
    if index < len(lines) and lines[index].text[start:end] == surface:
        return span
    for i in sorted(range(len(lines)), key=lambda i: abs(i - index)):
        found = lines[i].text.find(surface)
        if found >= 0:
            return i, found, found + len(surface)
    return None


def segments(lines: list[Line]) -> tuple[list[dict], list[tuple[Place, int]]]:
    """Paragraphs with items and sub-items, and for each line its place and offset in that place's text."""
    texts: dict[Place, list[str]] = {}
    positions = []
    for line in lines:
        place = (line.para, line.item, line.sub)
        parts = texts.setdefault(place, [])
        positions.append((place, sum(len(p) + 1 for p in parts)))
        parts.append(line.text)
    paragraphs: list[dict] = []
    for (para, item, sub), parts in texts.items():
        text = "\n".join(parts)
        while len(paragraphs) < para:
            paragraphs.append({"text": "", "items": []})
        if not item:
            paragraphs[para - 1]["text"] = text
            continue
        items = paragraphs[para - 1]["items"]
        while len(items) < item:
            items.append({"text": "", "subitems": []})
        if not sub:
            items[item - 1]["text"] = text
            continue
        subitems = items[item - 1]["subitems"]
        while len(subitems) < sub:
            subitems.append("")
        subitems[sub - 1] = text
    return paragraphs, positions


def article_text(article: dict) -> str:
    """Full article text: every paragraph, item and sub-item in order."""
    parts = []
    for para in article["paragraphs"]:
        parts.append(para["text"])
        for item in para["items"]:
            parts.append(item["text"])
            parts += item["subitems"]
    return "\n".join(parts)


def normalized(text: str) -> str:
    return re.sub(r"\s+", "", text)


def law_document(
    law: Law,
    source_date: str,
    html: dict[ArticleKey, list[Line]] | None,
    refs: dict[ArticleKey, list[dict]],
) -> tuple[dict, int]:
    """The law's JSON document and the number of references whose span could not be placed."""
    body: list[dict] = []
    lost = 0
    for entry in law.layout:
        if isinstance(entry, str):
            body.append({"type": "heading", "text": entry})
            continue
        article = law.articles[entry]
        lines = display_lines(article, (html or {}).get(entry))
        paragraphs, positions = segments(lines)
        placed = []
        for ref in refs.get(entry, []):
            span = locate(lines, ref.pop("span"), ref.pop("surface"))
            if span is None:
                lost += 1
                continue
            index, start, end = span
            (para, item, sub), offset = positions[index]
            placed.append(
                {
                    "para": para,
                    "item": item,
                    "subitem": sub,
                    "start": offset + start,
                    "end": offset + end,
                    **ref,
                }
            )
        body.append(
            {
                "type": "article",
                "key": article_key(entry),
                "label": article_label(entry),
                "deleted": article.deleted,
                "pending": entry in law.pending,
                "paragraphs": paragraphs,
                "refs": placed,
            }
        )
    document = {
        "pcode": law.pcode,
        "name": law.name,
        "repealed": law.repealed,
        "source_date": source_date,
        "has_html": html is not None,
        "body": body,
    }
    return document, lost


def article_changes(old: dict | None, new: dict | None) -> list[dict]:
    """Article-level differences between two versions of a law document, matched by key."""

    def texts(doc: dict | None) -> dict[str, tuple[str, str]]:
        if doc is None:
            return {}
        return {
            a["key"]: (a["label"], article_text(a))
            for a in doc["body"]
            if a["type"] == "article"
        }

    before, after = texts(old), texts(new)
    changes = []
    for key in list(before) + [k for k in after if k not in before]:
        old_label, old_text = before.get(key, (None, None))
        new_label, new_text = after.get(key, (None, None))
        if old_text is None:
            change = "added"
        elif new_text is None or (
            normalized(new_text) == "（刪除）" and normalized(old_text) != "（刪除）"
        ):
            change = "deleted"
        elif normalized(old_text) != normalized(new_text):
            change = "modified"
        else:
            continue
        changes.append(
            {
                "key": key,
                "label": new_label or old_label,
                "change": change,
                "old": old_text,
                "new": new_text,
            }
        )
    return changes


def changes_of(old_docs: dict[str, dict], new_docs: dict[str, dict]) -> list[dict]:
    """Laws added, repealed or with changed articles between two sets of law documents."""
    laws = []
    for pcode in sorted(old_docs.keys() | new_docs.keys()):
        old, new = old_docs.get(pcode), new_docs.get(pcode)
        if old is None:
            laws.append(
                {"pcode": pcode, "name": new["name"], "change": "added", "articles": []}
            )
            continue
        if new is None or (new["repealed"] and not old["repealed"]):
            articles = article_changes(old, new) if new else []
            laws.append(
                {
                    "pcode": pcode,
                    "name": old["name"],
                    "change": "repealed",
                    "articles": articles,
                }
            )
            continue
        articles = article_changes(old, new)
        if articles:
            laws.append(
                {
                    "pcode": pcode,
                    "name": new["name"],
                    "change": "modified",
                    "articles": articles,
                }
            )
    return laws
