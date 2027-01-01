import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from lawreview.cli import main  # noqa: E402
from lawreview.extract import Extractor, known_law_names  # noqa: E402
from lawreview.relative import resolve_relative  # noqa: E402
from lawreview.resolve import Resolved, law_index, resolve_explicit, resolve_relative_refs, status, target_exists  # noqa: E402
from lawreview.parse import Article, Law, article_label, parse_article_no, parse_html, parse_xml, pending_articles, structure_lines, structure_of, to_int  # noqa: E402
from datetime import date  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "laws.xml"
ORDERS = ROOT / "tests" / "fixtures" / "orders.xml"


def load_fixture():
    laws = parse_xml(FIXTURE.read_bytes()).laws
    return {law.name: law for law in laws}, Extractor(known_law_names(laws))


def findings(law, resolved, index, structure=None, structures=None):
    rows = [
        (article_label(r.src), r.text, status(r, law, structure or {}, index, structures or {}))
        for r in resolved
    ]
    return sorted(row for row in rows if row[2])


class NumberTest(unittest.TestCase):
    def test_chinese_numerals(self):
        cases = {"一": 1, "十": 10, "十五": 15, "二十": 20, "一百零一": 101, "七百五十六": 756,
                 "一千零七十七": 1077, "一百十二": 112, "１２": 12, "7": 7}
        for text, value in cases.items():
            self.assertEqual(to_int(text), value, text)

    def test_article_numbers(self):
        self.assertEqual(parse_article_no("第 101-1 條"), (101, 1))
        self.assertEqual(parse_article_no("第 5 條"), (5, 0))
        self.assertEqual(parse_article_no("28"), (28, 0))


class PendingTest(unittest.TestCase):
    keys = [(1, 0), (5, 0), (6, 0), (6, 1), (7, 0)]

    def pending(self, note, effective="99991231"):
        return pending_articles(effective, note, self.keys, date(2026, 11, 27))

    def test_added_articles_await_a_date(self):
        note = "1.一百十年一月一日增訂之第 6-1  條條文施行日期，由行政院定之。\n2.一百十二年修正第 1 條，自公布日施行。"
        self.assertEqual(self.pending(note), ({(6, 1)}, set()))

    def test_amended_articles_are_only_pending_text(self):
        note = "一百十四年六月二十七日修正第 5、6 條條文，除第 5  條第 1  項第 5\n款自一百十五年一月一日施行外；其餘條文施行日期，由行政院定之。"
        self.assertEqual(self.pending(note), (set(), {(5, 0), (6, 0)}))

    def test_whole_law_and_dated_clauses(self):
        self.assertEqual(self.pending("施行日期以命令定之。")[0], set(self.keys))
        self.assertEqual(self.pending("一百十五年九月十一日制定之第 1～6  條條文，自公布後六個月施行。")[0], {(1, 0), (5, 0), (6, 0)})
        self.assertEqual(self.pending("一百十五年一月一日增訂第 7 條，自公布後三個月施行。")[0], set())
        self.assertEqual(self.pending("施行日期以命令定之。", effective="20260101"), (set(), set()))


class ExtractTest(unittest.TestCase):
    def setUp(self):
        self.laws, self.extractor = load_fixture()

    def refs(self, text):
        return [(r.start, r.end, r.external) for r in self.extractor.refs(text)]

    def test_branch_article(self):
        self.assertEqual(self.refs("依第一百零一條之一規定"), [((101, 1), (101, 1), None)])

    def test_numeric_suffix_is_not_branch(self):
        self.assertEqual(self.refs("併計第五條之三十億元限額"), [((5, 0), (5, 0), None)])

    def test_range(self):
        self.assertEqual(self.refs("第三條至第五條"), [((3, 0), (5, 0), None)])

    def test_external_chain(self):
        self.assertEqual(
            self.refs("依民法第一百八十四條、第一百八十五條處理"),
            [((184, 0), (184, 0), "民法"), ((185, 0), (185, 0), "民法")],
        )

    def test_internal_marker_after_external(self):
        self.assertEqual(self.refs("依民法第一條及本法第二條"), [((1, 0), (1, 0), "民法"), ((2, 0), (2, 0), None)])

    def test_list_items_fall_back_to_lead_in_law(self):
        refs = self.extractor.refs("犯民法下列之罪者，除本法另有規定外，依其規定：\n一、某罪章第一百條之罪。\n前項各罪，依第二條。")
        self.assertEqual([(r.start, r.external, r.fallback) for r in refs], [((100, 0), None, "民法"), ((2, 0), None, None)])

    def test_enactment_suffix_is_not_part_of_cited_name(self):
        old = Law("總統副總統選舉罷免法（舊 36.03.31 制定）", "A0020001", True)
        new = Law("總統副總統選舉罷免法（新 84.08.09 制定）", "D0020053", False)
        extractor = Extractor(known_law_names([old, new]))
        self.assertEqual(
            [r.external for r in extractor.refs("總統副總統選舉罷免法第八十條")],
            ["總統副總統選舉罷免法"],
        )
        self.assertIs(law_index([new, old])["總統副總統選舉罷免法"], new)

    def test_findings(self):
        law = self.laws["測試法"]
        resolved = resolve_explicit(law, self.extractor)
        self.assertEqual(
            findings(law, resolved, law_index(list(self.laws.values()))),
            sorted([
                ("第1條", "民法第一千條", "target_missing"),
                ("第2條", "第三條至第五條", "target_deleted"),
                ("第2條", "第九條", "target_missing"),
                ("第4條", "第三條", "target_deleted"),
                ("第4條", "某某辦法第三條", "unparsed"),
                ("第5條", "民法第七百條", "target_missing"),
                ("第5條", "第六條", "not_in_force"),
                ("第101條之1", "第七條", "historical"),
            ]),
        )

    def test_same_law_mark(self):
        refs = self.extractor.refs("依測試法第一條及民法第二條，並依同法第三條")
        self.assertEqual([(r.external, r.written) for r in refs], [("測試法", None), ("民法", None), ("民法", "同法")])
        refs = self.extractor.refs("依民法第一條，並依同條例第三條")
        self.assertEqual([r.external for r in refs], ["民法", "同條例"])

    def test_its_rules_after_this_law_is_not_the_earlier_law(self):
        names = Extractor(["所得稅法", "所得稅法施行細則"])
        refs = names.refs("依所得稅法第一條規定辦理。違反本法及其施行細則第五條者，處罰鍰。")
        self.assertEqual([r.external for r in refs], ["所得稅法", "其施行細則"])

    def test_old_law_in_enforcement_act(self):
        parent = Law("行政訴訟法", "A1", False, {(235, 1): Article((235, 1), "x", False)})
        act = Law("行政訴訟法施行法", "A2", False, {(22, 0): Article((22, 0), "除舊法第二百三十五條之一規定外，適用之。", False)})
        names = Extractor(known_law_names([parent, act]))
        [ref] = resolve_explicit(act, names, parent)
        self.assertEqual((ref.law, ref.historical), ("行政訴訟法", True))

    def test_kinds(self):
        law = self.laws["測試法"]
        kinds = {(article_label(r.src), r.text): r.kind for r in resolve_explicit(law, self.extractor)}
        self.assertEqual(kinds[("第1條", "民法第一千條")], "authority")
        self.assertEqual(kinds[("第1條", "第二條")], "internal")
        self.assertEqual(kinds[("第2條", "民法第一百八十四條")], "external")
        for text in ("本施行法依民法第九條之規定制定之。", "依民法第九條規定制定本條例。"):
            self.assertTrue(self.extractor.refs(text)[0].authority, text)
        self.assertFalse(self.extractor.refs("本法施行前依民法第九條核准者，仍有效。")[0].authority)


class TargetIndexTest(unittest.TestCase):
    def test_regulation_and_former_name(self):
        data = parse_xml(ORDERS.read_bytes()).laws[0]
        self.assertEqual((data.order, data.former_names), (True, ["測試法實施細則"]))
        act = Law("性別平等工作法", "N1", False, {(23, 0): Article((23, 0), "x", False)}, former_names=["性別工作平等法"])
        civil = Law("民法", "B1", False)
        regulation = Law("民法", "B2", False, order=True)
        index = law_index([civil, regulation, act])
        self.assertIs(index["民法"], civil)
        self.assertIs(index["性別工作平等法"], act)
        self.assertIn("性別工作平等法", known_law_names([act]))

        source = Law("幼兒教育及照顧法", "H1", False)
        cite = lambda key: Resolved((7, 0), "external", "性別工作平等法", "性別工作平等法", (key, 0, 0))
        self.assertIsNone(status(cite((23, 0)), source, {}, index, {}))
        self.assertEqual(status(cite((99, 0)), source, {}, index, {}), "historical")

    def test_former_name_of_two_laws_points_at_neither(self):
        one = Law("甲法", "C1", False, former_names=["舊名法"])
        two = Law("乙法", "C2", False, former_names=["舊名法"])
        self.assertNotIn("舊名法", law_index([one, two]))


NEXT_FIXTURE = ROOT / "tests" / "fixtures" / "laws_next.xml"


def write_zip(path: Path, xml: Path) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        z.write(xml, "ChLaw.xml")
    return path


def html_page(law) -> str:
    """A LawAll page for `law` without show-number marks: every article is a single paragraph."""
    rows = []
    for (no, sub), article in law.articles.items():
        name = f"{no}-{sub}" if sub else str(no)
        lines = "".join(f'<div class="line-0000">{line.strip()}</div>' for line in article.text.split("\n"))
        rows.append(f'<div class="row"><div class="col-no"><a name="{name}">x</a></div><div class="law-article">{lines}</div></div>')
    return "<html><body>" + "".join(rows) + "</body></html>"


def segment(article: dict, ref: dict) -> str:
    para = article["paragraphs"][ref["para"] - 1]
    if not ref["item"]:
        return para["text"]
    item = para["items"][ref["item"] - 1]
    return item["subitems"][ref["subitem"] - 1] if ref["subitem"] else item["text"]


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.zip = write_zip(self.dir / "law.zip", FIXTURE)
        self.orders = write_zip(self.dir / "order.zip", ORDERS)
        self.laws = self.dir / "laws"
        self.snapshots = self.dir / "snapshots"

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, zip_path: Path | None = None, html: Path | None = None) -> int:
        return main([
            "check", "--zip", str(zip_path or self.zip), "--orders", str(self.orders),
            "--html-dir", str(html or self.dir / "html"),
            "--out", str(self.snapshots), "--laws", str(self.laws),
        ])

    def read(self, path: Path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_issues_contract(self):
        self.assertEqual(self.check(), 1)
        data = self.read(self.snapshots / "2026-11" / "issues.json")
        self.assertEqual((data["snapshot"], data["source_date"]), ("2026-11", "2026-11-27"))
        self.assertEqual(set(data), {"snapshot", "source_date", "stats", "issues"})
        for issue in data["issues"]:
            self.assertEqual(set(issue), {"id", "pcode", "law", "article", "kind", "ref_text", "reason", "target"})
            self.assertIn(issue["reason"], {"target_missing", "target_deleted", "not_in_force", "unparsed"})
        self.assertNotIn("舊法", {i["law"] for i in data["issues"]})
        by_ref = {(i["article"], i["ref_text"]): i for i in data["issues"]}
        self.assertEqual(by_ref[("第2條", "第三條至第五條")]["reason"], "target_deleted")
        self.assertEqual(by_ref[("第2條", "第三條至第五條")]["target"], "Z0000001:3-0")
        self.assertEqual(by_ref[("第5條", "第六條")]["reason"], "not_in_force")
        self.assertEqual(by_ref[("第1條", "民法第一千條")]["target"], "Z0000002:1000-0")
        self.assertIsNone(by_ref[("第4條", "某某辦法第三條")]["target"])
        self.assertNotIn(("第101條之1", "第七條"), by_ref)

    def test_stats(self):
        self.check()
        stats = self.read(self.snapshots / "2026-11" / "issues.json")["stats"]
        self.assertEqual((stats["laws"], stats["current"]), (3, 2))
        self.assertEqual(stats["missing_html"], ["Z0000001", "Z0000002"])
        internal = stats["by_kind"]["internal"]
        self.assertEqual(internal["checked"], sum(v for k, v in internal.items() if k != "checked"))
        self.assertEqual(
            {k: v for k, v in internal.items() if v},
            {"checked": 10, "ok": 5, "historical": 1, "target_missing": 1, "target_deleted": 2, "not_in_force": 1},
        )
        self.assertEqual(stats["by_kind"]["external"]["unparsed"], 1)
        self.assertEqual(stats["by_kind"]["relative"], {"checked": 1, "ok": 1, "historical": 0, "target_missing": 0,
                                                       "target_deleted": 0, "not_in_force": 0, "unparsed": 0})

    def test_law_document(self):
        self.check()
        doc = self.read(self.laws / "Z0000001.json")
        self.assertEqual(
            {k: doc[k] for k in ("pcode", "name", "repealed", "category", "source_date", "has_html")},
            {"pcode": "Z0000001", "name": "測試法", "repealed": False, "category": "行政＞法務部", "source_date": "2026-11-27", "has_html": False},
        )
        self.assertEqual(
            [e["text"] if e["type"] == "heading" else e["key"] for e in doc["body"]],
            ["第 一 章 總則", "1-0", "2-0", "3-0", "4-0", "5-0", "6-0", "第 二 章 附則", "101-1"],
        )
        articles = {e["key"]: e for e in doc["body"] if e["type"] == "article"}
        self.assertTrue(articles["3-0"]["deleted"])
        self.assertTrue(articles["6-0"]["pending"])
        self.assertEqual([p["text"] for p in articles["2-0"]["paragraphs"]], [
            "違反第三條至第五條規定者，依民法第一百八十四條、第一百八十五條處理。", "前項情形，不適用本法第九條規定。"])
        spans = {
            (key, segment(a, r)[r["start"]:r["end"]]): r
            for key, a in articles.items() for r in a["refs"]
        }
        self.assertEqual(sorted(k for k in spans if k[0] == "2-0"), sorted([
            ("2-0", "第三條至第五條"), ("2-0", "民法第一百八十四條"), ("2-0", "第一百八十五條"),
            ("2-0", "前項"), ("2-0", "第九條"),
        ]))
        rng = spans[("2-0", "第三條至第五條")]
        self.assertEqual([t["key"] for t in rng["targets"]], ["3-0", "5-0"])
        self.assertEqual((rng["para"], rng["status"]), (1, "target_deleted"))
        self.assertEqual(spans[("2-0", "前項")]["targets"], [{"pcode": "Z0000001", "key": "2-0", "para": 1, "item": 0}])
        self.assertEqual(spans[("2-0", "第九條")]["para"], 2)
        civil = spans[("1-0", "民法第一千條")]
        self.assertEqual((civil["kind"], civil["status"], civil["targets"][0]["pcode"]), ("authority", "target_missing", "Z0000002"))
        issues = self.read(self.snapshots / "2026-11" / "issues.json")["issues"]
        self.assertIn(civil["issue"], {i["id"] for i in issues})
        self.assertIsNone(spans[("2-0", "民法第一百八十四條")]["issue"])
        self.assertEqual(spans[("101-1", "第七條")]["status"], "historical")
        self.assertTrue((self.laws / "Z0000003.json").exists())

    def test_html_structure_and_positions(self):
        html = self.dir / "html"
        html.mkdir()
        law = parse_xml(FIXTURE.read_bytes()).laws[0]
        (html / "Z0000001.html").write_text(html_page(law), encoding="utf-8")
        self.check()
        doc = self.read(self.laws / "Z0000001.json")
        self.assertTrue(doc["has_html"])
        article = next(e for e in doc["body"] if e.get("key") == "2-0")
        self.assertEqual(len(article["paragraphs"]), 1)
        relative = next(r for r in article["refs"] if r["kind"] == "relative")
        self.assertEqual(segment(article, relative)[relative["start"]:relative["end"]], "前項")
        self.assertEqual((relative["status"], relative["targets"]), ("target_missing", []))

    def test_first_run_is_baseline(self):
        self.check()
        changes = self.read(self.snapshots / "2026-11" / "changes.json")
        self.assertEqual(changes, {"snapshot": "2026-11", "previous_source_date": None, "laws": [], "baseline": True})
        self.check()
        self.assertEqual(self.read(self.snapshots / "2026-11" / "changes.json"), changes)

    def next_month(self):
        html = self.dir / "html"
        html.mkdir()
        law = parse_xml(FIXTURE.read_bytes()).laws[0]
        (html / "Z0000001.html").write_text(html_page(law), encoding="utf-8")
        self.check()
        self.check(write_zip(self.dir / "next.zip", NEXT_FIXTURE), self.dir / "empty")
        return self.snapshots / "2026-11", self.snapshots / "2026-12"

    def test_changes(self):
        _, new = self.next_month()
        changes = self.read(new / "changes.json")
        self.assertEqual((changes["snapshot"], changes["previous_source_date"]), ("2026-12", "2026-11-27"))
        self.assertNotIn("baseline", changes)
        summary = {
            (law["pcode"], law["change"]): [(a["key"], a["change"]) for a in law["articles"]]
            for law in changes["laws"]
        }
        self.assertEqual(summary, {
            ("Z0000001", "modified"): [("1-0", "modified"), ("4-0", "modified"), ("7-0", "added")],
            ("Z0000002", "modified"): [("185-0", "deleted")],
        })
        deleted = changes["laws"][1]["articles"][0]
        self.assertEqual((deleted["label"], deleted["new"]), ("第185條", "（刪除）"))
        added = changes["laws"][0]["articles"][2]
        self.assertEqual((added["old"], added["new"]), (None, "依第八條辦理。"))
        self.assertEqual(self.read(self.laws / "Z0000001.json")["source_date"], "2026-12-27")

    def test_layout_only_change_is_not_modified(self):
        self.check()
        doc = self.read(self.laws / "Z0000001.json")
        article = next(e for e in doc["body"] if e.get("key") == "2-0")
        article["paragraphs"] = [{"text": "\n".join(p["text"] for p in article["paragraphs"]) + " ", "items": []}]
        doc["source_date"] = "2026-10-01"
        (self.laws / "Z0000001.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        self.check()
        self.assertEqual(self.read(self.snapshots / "2026-11" / "changes.json")["laws"], [])

    def test_diff(self):
        old, new = self.next_month()
        main(["diff", str(old), str(new), "--out", str(self.dir / "diff.json")])
        diff = self.read(self.dir / "diff.json")
        old_issues = {i["id"]: i for i in self.read(old / "issues.json")["issues"]}
        new_issues = {i["id"]: i for i in self.read(new / "issues.json")["issues"]}
        describe = lambda ids, issues: sorted((issues[i]["article"], issues[i]["ref_text"]) for i in ids)  # noqa: E731
        self.assertEqual(describe(diff["added"], new_issues), [("第2條", "民法第一百八十五條"), ("第7條", "第八條")])
        self.assertEqual(describe(diff["resolved"], old_issues), [("第1條", "民法第一千條")])
        self.assertEqual(describe(diff["skipped"], old_issues), [("第2條", "前項->none")])
        self.assertEqual(len(diff["moved"]), 1)
        self.assertEqual(old_issues[diff["moved"][0]["old"]]["ref_text"], "第三條")
        self.assertEqual(new_issues[diff["moved"][0]["new"]]["ref_text"], "第三條第一項")
        self.assertEqual(sorted(diff["by_amendment"]), sorted(diff["added"] + diff["resolved"]))
        self.assertEqual(diff["counts"], {"added": 2, "resolved": 1, "moved": 1, "skipped": 1})

    def test_diff_of_same_input_is_empty(self):
        self.check()
        a = self.snapshots / "2026-11"
        main(["diff", str(a), str(a), "--out", str(self.dir / "diff.json")])
        self.assertEqual(self.read(self.dir / "diff.json"), {
            "added": [], "resolved": [], "moved": [], "skipped": [], "by_amendment": [],
            "counts": {"added": 0, "resolved": 0, "moved": 0, "skipped": 0},
        })


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.changelog = self.dir / "changelog"
        self.unreleased = self.changelog / "unreleased"
        self.unreleased.mkdir(parents=True)
        self.snapshots = self.dir / "snapshots"
        main(["check", "--zip", str(write_zip(self.dir / "law.zip", FIXTURE)),
              "--orders", str(write_zip(self.dir / "order.zip", ORDERS)), "--html-dir", str(self.dir / "html"),
              "--out", str(self.snapshots), "--laws", str(self.dir / "laws")])

    def tearDown(self):
        self.tmp.cleanup()

    def fragment(self, name: str, text: str) -> Path:
        path = self.unreleased / name
        path.write_text(text, encoding="utf-8")
        return path

    def release(self) -> int:
        return main(["release", "2026-11", "--dir", str(self.changelog), "--snapshots", str(self.snapshots)])

    def test_release_groups_fragments_and_removes_them(self):
        self.fragment("b.md", "---\ntitle: 網站修正\ntype: site\n---\n\n憲法前言。\n")
        self.fragment("a.md", "---\ntitle: 跨逗號回退\ntype: rule\nscope: [internal, external]\n"
                              "delta: \"懸空 22 → 15\"\n---\n\n先查本法。\n")
        self.assertEqual(self.release(), 0)
        text = (self.changelog / "2026-11.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# 2026-11\n\n資料日期 2026-11-27：法規 3 部（現行 2 部）。"))
        self.assertIn("| `internal` | 10 | 5 | 1 | 1 | 2 | 1 | 0 |", text)
        self.assertLess(text.index("## 規則調整"), text.index("## 網站"))
        self.assertIn("### 跨逗號回退\n\n`internal` · `external` · 懸空 22 → 15\n\n先查本法。\n", text)
        self.assertEqual(list(self.unreleased.iterdir()), [])
        with self.assertRaises(SystemExit):
            self.release()

    def test_invalid_fragment_releases_nothing(self):
        good = self.fragment("a.md", "---\ntitle: ok\ntype: fix\n---\nbody\n")
        self.fragment("b.md", "---\ntitle: bad\ntype: feature\n---\nbody\n")
        with self.assertRaises(SystemExit):
            self.release()
        self.assertTrue(good.exists())
        self.assertFalse((self.changelog / "2026-11.md").exists())


RELATIVE_FIXTURE = ROOT / "tests" / "fixtures" / "relative.html"


class RelativeTest(unittest.TestCase):
    def setUp(self):
        self.articles = parse_html(RELATIVE_FIXTURE.read_text(encoding="utf-8"))
        self.law = Law("相對法", "Z0000009", False, {
            key: Article(key, "\n".join(line.text for line in lines), lines[0].text == "（刪除）")
            for key, lines in self.articles.items()
        })

    def test_structure(self):
        structure = structure_of(self.articles)
        self.assertEqual(structure[(1, 0)], [[0, 0]])
        self.assertEqual(structure[(2, 0)], [[], []])
        self.assertEqual(structure[(5, 0)], [[2], []])

    def test_items_numbered_with_a_space(self):
        lines = structure_lines([("左列事項，由中央立法並執行之：", False), ("一  省縣自治通則。", False), ("二\u3000行政區劃。", False), ("一年後施行。", False)])
        self.assertEqual([line.item for line in lines], [0, 1, 2, 2])

    def test_continuation_line_keeps_position(self):
        line = self.articles[(5, 0)][4]
        self.assertEqual((line.text, line.para, line.item, line.sub), ("續行段落。", 1, 1, 2))

    def test_same_item_after_previous_paragraph_item(self):
        line = self.articles[(2, 0)][1]
        target = resolve_relative("同款", "依前項第二款規定，並依", (2, 0), line, sorted(self.articles))
        self.assertEqual(target, ((2, 0), 1, 2))

    def test_subdivision_exists(self):
        structure = structure_of(self.articles)
        existing = set(self.articles)
        cases = {
            ((5, 0), 1, 1): True,
            ((5, 0), 1, 2): False,
            ((5, 0), 2, 0): True,
            ((5, 0), 3, 0): False,
            ((5, 0), 0, 9): True,  # several paragraphs: the item's paragraph is unknown
            ((1, 0), 0, 2): True,
            ((1, 0), 0, 3): False,
        }
        for target, expected in cases.items():
            self.assertEqual(target_exists(target, existing, structure), expected, target)
        self.assertTrue(target_exists(((5, 0), 3, 0), existing, {}))

    def test_explicit_subdivision_needs_target_html(self):
        other = Law("他法", "Z0000010", False, {})
        ref = Resolved((1, 0), "external", "相對法第五條第三項", "相對法", ((5, 0), 3, 0))
        index = {"相對法": self.law}
        structures = {"Z0000009": structure_of(self.articles)}
        self.assertEqual(status(ref, other, {}, index, structures), "target_missing")
        self.assertIsNone(status(ref, other, {}, index, {}))

    def test_relative_findings(self):
        _, extractor = load_fixture()
        resolved = resolve_relative_refs(self.law, self.articles, extractor)
        self.assertEqual(
            findings(self.law, resolved, {}, structure_of(self.articles)),
            sorted([
                ("第3條", "前項->none", "target_missing"),
                ("第3條", "次條->第4條", "target_deleted"),
                ("第5條", "前款->none", "target_missing"),
                ("第5條", "同款->第5條第1項第3款", "target_missing"),
                ("第5條", "次條->none", "target_missing"),
            ]),
        )


if __name__ == "__main__":
    unittest.main()
