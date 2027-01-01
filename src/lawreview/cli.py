import argparse
import hashlib
import http.client
import json
import re
import shutil
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from .document import article_key, changes_of, law_document
from .extract import Extractor, known_law_names
from .resolve import (
    Resolved,
    law_index,
    parent_law,
    resolve_explicit,
    resolve_relative_refs,
    status,
)
from .parse import (
    ArticleKey,
    Dataset,
    Law,
    Line,
    Structure,
    article_label,
    load_zip,
    parse_html,
    plain_lines,
    structure_of,
)

LAW_ZIP_URL = "https://law.moj.gov.tw/api/Ch/Law/XML"
ORDER_ZIP_URL = "https://law.moj.gov.tw/api/Ch/Order/XML"
HTML_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode={}"
USER_AGENT = "lawreview-taiwan/0.1 (cross-reference checker)"
FAILURES = {"target_missing", "target_deleted", "not_in_force"}


def ensure_zip(path: Path, url: str) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=300) as resp:
        path.write_bytes(resp.read())


def fetch_page(pcode: str) -> bytes:
    req = urllib.request.Request(
        HTML_URL.format(pcode), headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read()
    if b'class="law-article"' not in body or b'class="col-no"' not in body:
        raise ValueError("unexpected page content")
    return body


def cmd_fetch_html(args: argparse.Namespace) -> int:
    zip_path = Path(args.zip)
    ensure_zip(zip_path, LAW_ZIP_URL)
    out_dir = Path(args.dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    targets = [
        law for law in load_zip(str(zip_path)).laws if not law.repealed and law.pcode
    ]
    fetched = failed = 0
    with (out_dir / "errors.tsv").open("a", encoding="utf-8", newline="\n") as log:
        for law in targets:
            path = out_dir / f"{law.pcode}.html"
            if path.exists():
                continue
            if fetched + failed:
                time.sleep(args.delay)
            try:
                path.write_bytes(fetch_page(law.pcode))
                fetched += 1
            except (OSError, http.client.HTTPException, ValueError) as e:
                failed += 1
                log.write(
                    f"{time.strftime('%Y-%m-%dT%H:%M:%S')}\t{law.pcode}\t{law.name}\t{e}\n"
                )
                log.flush()
                if failed >= args.max_failures:
                    print("too many failures, stopping")
                    break
    print(f"targets={len(targets)} fetched={fetched} failed={failed}")
    return 0


KINDS = ("internal", "relative", "external", "authority")
STATUSES = (
    "ok",
    "historical",
    "target_missing",
    "target_deleted",
    "not_in_force",
    "unparsed",
)


@dataclass
class Result:
    law: Law
    html: dict[ArticleKey, list[Line]] | None
    structure: Structure
    resolved: list[Resolved]


def analyze(
    args: argparse.Namespace,
) -> tuple[Dataset, dict[str, Law], dict[str, Structure], list[Result]]:
    zip_path = Path(args.zip)
    ensure_zip(zip_path, LAW_ZIP_URL)
    dataset = load_zip(str(zip_path))
    laws = dataset.laws
    orders_path = Path(args.orders)
    ensure_zip(orders_path, ORDER_ZIP_URL)
    targets = laws + load_zip(str(orders_path)).laws
    extractor = Extractor(known_law_names(targets))
    index = law_index(targets)
    by_name = {law.name: law for law in laws}
    results = []
    for law in laws:
        page = Path(args.html_dir) / f"{law.pcode}.html"
        html = parse_html(page.read_text(encoding="utf-8")) if page.exists() else None
        articles = html or {k: plain_lines(a.text) for k, a in law.articles.items()}
        law_extractor = extractor.for_law("\n".join(a.text for a in law.articles.values()))
        resolved = resolve_explicit(law, law_extractor, parent_law(law, by_name))
        if not law.repealed:
            resolved += resolve_relative_refs(law, articles, law_extractor)
        results.append(Result(law, html, structure_of(articles), resolved))
    structures = {r.law.pcode: r.structure for r in results if r.html}
    return dataset, index, structures, results


def issue_id(pcode: str, article: str, kind: str, ref_text: str) -> str:
    return hashlib.sha1(f"{pcode}|{article}|{kind}|{ref_text}".encode()).hexdigest()


def target_pcode(ref: Resolved, law: Law, index: dict[str, Law]) -> str | None:
    if ref.target is None:
        return None
    if ref.law is None:
        return law.pcode
    return index[ref.law].pcode if ref.law in index else None


def evaluate(result: Result, index: dict[str, Law], structures: dict[str, Structure]):
    """Each reference of a law with its status, issue id (None unless it is an issue) and target pcode."""
    law = result.law
    for ref in sorted(result.resolved, key=lambda r: r.src):
        reason = status(ref, law, result.structure, index, structures) or "ok"
        problem = reason not in ("ok", "historical") and not law.repealed
        id_ = (
            issue_id(law.pcode, article_label(ref.src), ref.kind, ref.text)
            if problem
            else None
        )
        yield ref, reason, id_, target_pcode(ref, law, index)


def grouped_refs(
    result: Result, index: dict[str, Law], structures: dict[str, Structure]
) -> dict[ArticleKey, list[dict]]:
    """Per article, one entry per reference occurrence; a range keeps both ends as targets."""
    groups: dict[tuple, dict] = {}
    for ref, reason, id_, pcode in evaluate(result, index, structures):
        entry = groups.setdefault(
            (ref.src, ref.kind, ref.span),
            {
                "src": ref.src,
                "span": ref.span,
                "line_text": ref.line_text,
                "kind": ref.kind,
                "targets": [],
                "statuses": [],
                "issue": None,
            },
        )
        if pcode:
            key, para, item = ref.target
            entry["targets"].append(
                {"pcode": pcode, "key": article_key(key), "para": para, "item": item}
            )
        entry["statuses"].append(reason)
        entry["issue"] = entry["issue"] or id_
    refs: dict[ArticleKey, list[dict]] = defaultdict(list)
    for entry in groups.values():
        statuses = entry.pop("statuses")
        problems = [s for s in statuses if s not in ("ok", "historical")]
        entry["status"] = (
            problems[0]
            if problems
            else "historical"
            if "historical" in statuses
            else "ok"
        )
        refs[entry.pop("src")].append(entry)
    return refs


def issues_of(
    results: list[Result], index: dict[str, Law], structures: dict[str, Structure]
) -> list[dict]:
    issues = {}
    for result in results:
        for ref, reason, id_, pcode in evaluate(result, index, structures):
            if id_ is None:
                continue
            issues.setdefault(
                id_,
                {
                    "id": id_,
                    "pcode": result.law.pcode,
                    "law": result.law.name,
                    "article": article_label(ref.src),
                    "kind": ref.kind,
                    "ref_text": ref.text,
                    "reason": reason,
                    "target": f"{pcode}:{article_key(ref.target[0])}"
                    if pcode
                    else None,
                },
            )
    return sorted(issues.values(), key=lambda i: (i["pcode"], i["id"]))


def write_json(path: Path, data, indent: int | None = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=indent) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def stats_of(dataset: Dataset, documents: list[dict], refs: list[dict]) -> dict:
    """Counts over every reference of current laws, including any that could not be placed in the text."""
    by_kind = {kind: {"checked": 0, **{s: 0 for s in STATUSES}} for kind in KINDS}
    for ref in refs:
        by_kind[ref["kind"]]["checked"] += 1
        by_kind[ref["kind"]][ref["status"]] += 1
    return {
        "laws": len(dataset.laws),
        "current": sum(not law.repealed for law in dataset.laws),
        "missing_html": sorted(
            d["pcode"] for d in documents if not d["repealed"] and not d["has_html"]
        ),
        "by_kind": by_kind,
    }


def cmd_check(args: argparse.Namespace) -> int:
    laws_dir = Path(args.laws)
    previous = {p.stem: read_json(p) for p in sorted(laws_dir.glob("*.json"))}
    dataset, index, structures, results = analyze(args)
    source_date = dataset.source_date.isoformat()
    snapshot = dataset.source_date.strftime("%Y-%m")
    out = Path(args.out) / snapshot

    documents, current_refs, lost = [], [], 0
    for result in results:
        refs = grouped_refs(result, index, structures)
        if not result.law.repealed:
            current_refs += [ref for group in refs.values() for ref in group]
        doc, n = law_document(result.law, source_date, result.html, refs)
        documents.append(doc)
        lost += n
    current = {doc["pcode"]: doc for doc in documents}

    previous_date = next(iter(previous.values()))["source_date"] if previous else None
    changes_path = out / "changes.json"
    if previous_date is None or previous_date[:7] != snapshot or not changes_path.exists():
        changes = {"snapshot": snapshot, "previous_source_date": previous_date}
        if previous:
            changes["laws"] = changes_of(previous, current)
        else:
            changes.update(laws=[], baseline=True)
        write_json(changes_path, changes)

    if laws_dir.exists():
        shutil.rmtree(laws_dir)
    for pcode, doc in current.items():
        write_json(laws_dir / f"{pcode}.json", doc)

    issues = issues_of(results, index, structures)
    write_json(
        out / "issues.json",
        {
            "snapshot": snapshot,
            "source_date": source_date,
            "stats": stats_of(dataset, documents, current_refs),
            "issues": issues,
        },
    )
    counts = Counter(i["reason"] for i in issues)
    with_html = sum(1 for r in results if r.html is not None and not r.law.repealed)
    print(
        f"laws={sum(not law.repealed for law in dataset.laws)} with_html={with_html} "
        f"unplaced_refs={lost} {dict(sorted(counts.items()))} -> {out}"
    )
    return 1 if any(i["reason"] in FAILURES for i in issues) else 0


def cmd_diff(args: argparse.Namespace) -> int:
    old_dir, new_dir = Path(args.old), Path(args.new)
    old = {i["id"]: i for i in read_json(old_dir / "issues.json")["issues"]}
    new_data = read_json(new_dir / "issues.json")
    new = {i["id"]: i for i in new_data["issues"]}
    changes_path = new_dir / "changes.json"
    changed_laws = read_json(changes_path)["laws"] if changes_path.exists() else []

    added = [new[i] for i in sorted(new.keys() - old.keys())]
    resolved = [old[i] for i in sorted(old.keys() - new.keys())]

    no_html = set(new_data.get("stats", {}).get("missing_html", []))
    skipped = [
        i["id"] for i in resolved if i["kind"] == "relative" and i["pcode"] in no_html
    ]
    resolved = [i for i in resolved if i["id"] not in skipped]

    def signature(issue: dict) -> tuple:
        return issue["pcode"], issue["article"], issue["kind"], issue.get("target")

    candidates = defaultdict(list)
    for issue in added:
        candidates[signature(issue)].append(issue)
    moved = []
    for issue in resolved:
        if candidates[signature(issue)]:
            moved.append(
                {"old": issue["id"], "new": candidates[signature(issue)].pop(0)["id"]}
            )
    moved_ids = {m["old"] for m in moved} | {m["new"] for m in moved}
    added = [i for i in added if i["id"] not in moved_ids]
    resolved = [i for i in resolved if i["id"] not in moved_ids]

    whole_laws = {law["pcode"] for law in changed_laws if law["change"] != "modified"}
    labels = {
        (law["pcode"], a["label"]) for law in changed_laws for a in law["articles"]
    }
    keys = {
        f"{law['pcode']}:{a['key']}" for law in changed_laws for a in law["articles"]
    }

    def amended(issue: dict) -> bool:
        target = issue.get("target")
        return (
            issue["pcode"] in whole_laws
            or (issue["pcode"], issue["article"]) in labels
            or (
                target is not None
                and (target in keys or target.split(":")[0] in whole_laws)
            )
        )

    result = {
        "added": [i["id"] for i in added],
        "resolved": [i["id"] for i in resolved],
        "moved": moved,
        "skipped": skipped,
        "by_amendment": sorted(i["id"] for i in added + resolved if amended(i)),
        "counts": {
            "added": len(added),
            "resolved": len(resolved),
            "moved": len(moved),
            "skipped": len(skipped),
        },
    }
    if args.out:
        write_json(Path(args.out), result)
    else:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


CHANGE_TYPES = {
    "rule": "規則調整",
    "fix": "錯誤修正",
    "data": "資料",
    "site": "網站",
    "triage": "人工判定",
}
FRAGMENT_FIELDS = {"title", "type", "scope", "delta"}


def parse_fragment(path: Path) -> dict:
    """A change note: `---` front matter of `key: value` lines (title, type, scope as [a, b], delta), then a markdown body."""
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        raise ValueError(f"{path}: missing front matter")
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        raise ValueError(f"{path}: front matter is not closed")
    meta = {}
    for line in filter(str.strip, head.splitlines()):
        key, colon, value = line.partition(":")
        if not colon:
            raise ValueError(f"{path}: bad front matter line {line!r}")
        meta[key.strip()] = value.strip().strip('"')
    if unknown := meta.keys() - FRAGMENT_FIELDS:
        raise ValueError(f"{path}: unknown fields {sorted(unknown)}")
    if not meta.get("title"):
        raise ValueError(f"{path}: title is required")
    if meta.get("type") not in CHANGE_TYPES:
        raise ValueError(f"{path}: type must be one of {list(CHANGE_TYPES)}")
    scope = [s.strip() for s in meta.get("scope", "").strip("[]").split(",") if s.strip()]
    if bad := [s for s in scope if s not in KINDS]:
        raise ValueError(f"{path}: unknown scope {bad}")
    return {
        "title": meta["title"],
        "type": meta["type"],
        "scope": scope,
        "delta": meta.get("delta", ""),
        "body": body.strip(),
    }


def render_release(month: str, data: dict, diff: dict | None, entries: list[dict]) -> str:
    stats = data["stats"]
    failures = [i for i in data["issues"] if i["reason"] in FAILURES]
    lines = [
        f"# {month}",
        "",
        f"資料日期 {data['source_date']}：法規 {stats['laws']:,} 部（現行 {stats['current']:,} 部）。"
        f"懸空 {len(failures)} 筆，分布在 {len({i['pcode'] for i in failures})} 部法規。",
        "",
        "| `kind` | 檢查 | " + " | ".join(f"`{s}`" for s in STATUSES) + " |",
        "|---|" + "---:|" * (len(STATUSES) + 1),
    ]
    for kind in KINDS:
        row = stats["by_kind"][kind]
        lines.append(
            f"| `{kind}` | " + " | ".join(f"{row[k]:,}" for k in ("checked", *STATUSES)) + " |"
        )
    if diff:
        lines += [
            "",
            f"與上一份快照相比：新增 {diff['added']}、解決 {diff['resolved']}、"
            f"換 id {diff['moved']}、略過 {diff['skipped']}。",
        ]
    for type_, heading in CHANGE_TYPES.items():
        group = [e for e in entries if e["type"] == type_]
        if not group:
            continue
        lines += ["", f"## {heading}"]
        for entry in group:
            lines += ["", f"### {entry['title']}"]
            tags = [f"`{s}`" for s in entry["scope"]]
            if entry["delta"]:
                tags.append(entry["delta"])
            if tags:
                lines += ["", " · ".join(tags)]
            if entry["body"]:
                lines += ["", entry["body"]]
    return "\n".join(lines) + "\n"


def cmd_release(args: argparse.Namespace) -> int:
    changelog = Path(args.dir)
    out = changelog / f"{args.month}.md"
    if out.exists():
        sys.exit(f"{out} already exists")
    snapshot = Path(args.snapshots) / args.month
    if not (snapshot / "issues.json").exists():
        sys.exit(f"{snapshot / 'issues.json'} not found")
    fragments = sorted((changelog / "unreleased").glob("*.md"))
    try:
        entries = [parse_fragment(p) for p in fragments]
    except ValueError as e:
        sys.exit(str(e))
    diff_path = snapshot / "diff.json"
    diff = read_json(diff_path)["counts"] if diff_path.exists() else None
    out.write_text(
        render_release(args.month, read_json(snapshot / "issues.json"), diff, entries),
        encoding="utf-8",
        newline="\n",
    )
    for path in fragments:
        path.unlink()
    print(f"{len(fragments)} fragments -> {out}")
    return 0


def month_arg(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}", value):
        raise argparse.ArgumentTypeError("expected YYYY-MM")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lawreview")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_inputs(p):
        p.add_argument("--zip", default="data/law.zip")
        p.add_argument("--orders", default="data/order.zip")
        p.add_argument("--html-dir", default="data/html")

    check = sub.add_parser("check")
    add_inputs(check)
    check.add_argument("--out", default="data/snapshots")
    check.add_argument("--laws", default="data/laws")
    check.set_defaults(func=cmd_check)
    diff = sub.add_parser("diff")
    diff.add_argument("old")
    diff.add_argument("new")
    diff.add_argument("--out")
    diff.set_defaults(func=cmd_diff)
    fetch = sub.add_parser("fetch-html")
    fetch.add_argument("--zip", default="data/law.zip")
    fetch.add_argument("--dir", default="data/html")
    fetch.add_argument("--delay", type=float, default=1.5)
    fetch.add_argument("--max-failures", type=int, default=20)
    fetch.set_defaults(func=cmd_fetch_html)
    release = sub.add_parser("release")
    release.add_argument("month", type=month_arg)
    release.add_argument("--dir", default="changelog")
    release.add_argument("--snapshots", default="data/snapshots")
    release.set_defaults(func=cmd_release)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
