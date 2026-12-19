import {
  KINDS,
  REF_STATUSES,
  REASONS,
  SITE_URL,
  STATUSES,
  latest,
  lawCodes,
  lawSummaries,
  lawUrl,
  refLabel,
  segmentText,
  statusOf,
  type Article,
  type Issue,
  type LawDoc,
  type Ref,
  type Target,
} from "./data";

export const markdownHref = (pcode: string) => `${SITE_URL}/law/${pcode}.md`;

const knownLaws = new Set(lawCodes);
const issueById = new Map(latest.issues.map((i) => [i.id, i]));
let lawNames: Map<string, string> | null = null;
const lawName = (pcode: string) => {
  lawNames ??= new Map(lawSummaries().map((s) => [s.pcode, s.name]));
  return lawNames.get(pcode);
};

const cell = (text: string) => text.replace(/\|/g, "\\|").replace(/\s*\n\s*/g, " ");
const indent = (text: string, prefix: string) => text.replace(/\n/g, `\n${prefix}`);

function articleName(key: string) {
  const [no, sub] = key.split("-");
  return sub && sub !== "0" ? `第${no}條之${sub}` : `第${no}條`;
}

function targetText(from: string, t: Target, showLaw: boolean) {
  const place = `${articleName(t.key)}${t.para ? `第${t.para}項` : ""}${t.item ? `第${t.item}款` : ""}`;
  if (t.pcode === from || !showLaw) return place;
  const name = lawName(t.pcode);
  const law = knownLaws.has(t.pcode) ? `[${name}](${markdownHref(t.pcode)})` : t.pcode;
  return `${law}${place}`;
}

function refLine(law: LawDoc, article: Article, ref: Ref) {
  const where = [
    article.paragraphs.length > 1 ? `第${ref.para}項` : "",
    ref.item ? `第${ref.item}款` : "",
    ref.subitem ? `第${ref.subitem}目` : "",
  ].join("");
  const quoted = `${where}「${segmentText(article, ref).slice(ref.start, ref.end)}」（${KINDS[ref.kind]}）`;
  const targets = ref.targets.length ? ref.targets.map((t, n) => targetText(law.pcode, t, n === 0 || t.pcode !== ref.targets[0].pcode)).join("～") : "（無目標）";
  const issue = ref.issue ? issueById.get(ref.issue) : undefined;
  const status =
    ref.status === "ok"
      ? ""
      : ref.status === "historical"
        ? `：${REF_STATUSES.historical}`
        : `：⚠ ${REF_STATUSES[ref.status]}（${ref.status}）${issue ? `，issue \`${issue.id}\`，審查：${STATUSES[statusOf(issue)]}` : ""}`;
  return `- ${quoted} → ${targets}${status}`;
}

function articleMarkdown(law: LawDoc, article: Article) {
  const flags = [article.deleted && "已刪除", article.pending && "尚未施行"].filter(Boolean);
  const lines = [`### ${article.label}${flags.length ? `（${flags.join("，")}）` : ""}`, ""];
  article.paragraphs.forEach((para, p) => {
    const label = article.paragraphs.length > 1 ? `第${p + 1}項：` : "";
    lines.push(`${label}${para.text}`);
    for (const item of para.items) {
      lines.push(`- ${indent(item.text, "  ")}`);
      for (const sub of item.subitems) lines.push(`  - ${indent(sub, "    ")}`);
    }
    lines.push("");
  });
  if (article.refs.length) {
    lines.push("引用：", "");
    const refs = [...article.refs].sort(
      (a, b) => a.para - b.para || a.item - b.item || a.subitem - b.subitem || a.start - b.start,
    );
    for (const ref of refs) lines.push(refLine(law, article, ref));
    lines.push("");
  }
  return lines.join("\n");
}

export function lawMarkdown(law: LawDoc, citations: { pcode: string; name: string }[][]) {
  const issues = latest.issues.filter((i) => i.pcode === law.pcode);
  const lines = [
    `# ${law.name}`,
    "",
    `- pcode：${law.pcode}`,
    `- 狀態：${law.repealed ? "已廢止" : "現行"}`,
    `- 類別：${law.category}`,
    `- 資料日期：${law.source_date}`,
    `- 原文：${lawUrl(law.pcode)}`,
    `- 網頁版：${SITE_URL}/law/${law.pcode}/`,
    `- 待審查引用：${issues.length}`,
  ];
  if (!law.has_html) lines.push("- 未取得項款結構，每行內文視為一項");
  lines.push(
    "",
    "每條後的「引用」列出條文中的引用與目標；未標註的引用目標存在，⚠ 表示目標不存在、已刪除或尚未施行。",
    "",
  );
  for (const entry of law.body) {
    lines.push(entry.type === "heading" ? `## ${entry.text.replace(/\s+/g, " ")}\n` : articleMarkdown(law, entry));
  }
  if (citations.length) {
    lines.push("## 被其他法規引用", "");
    for (const group of citations) {
      lines.push(`- [${group[0].name}](${markdownHref(group[0].pcode)})：${group.length} 處`);
    }
    lines.push("");
  }
  return lines.join("\n");
}

export function issuesMarkdown() {
  const rows = latest.issues.map(
    (i: Issue) =>
      `| [${cell(i.law)}](${markdownHref(i.pcode)}) | ${i.article} | ${KINDS[i.kind]} | ${cell(refLabel(i.ref_text))} | ${REASONS[i.reason]}（${i.reason}） | ${STATUSES[statusOf(i)]} | \`${i.id}\` |`,
  );
  return [
    "# 懸空引用清單",
    "",
    `- 快照：${latest.snapshot}`,
    `- 資料日期：${latest.source_date}`,
    `- 筆數：${latest.issues.length}`,
    `- 網頁版：${SITE_URL}/issues/`,
    "",
    "| 法規 | 條 | 種類 | 引用 | 原因 | 審查 | id |",
    "|---|---|---|---|---|---|---|",
    ...rows,
    "",
  ].join("\n");
}

export function lawsMarkdown() {
  const counts = new Map<string, number>();
  for (const i of latest.issues) counts.set(i.pcode, (counts.get(i.pcode) ?? 0) + 1);
  const laws = [...lawSummaries()].sort((a, b) => a.category.localeCompare(b.category) || a.name.localeCompare(b.name));
  const rows = laws.map(
    (l) =>
      `| [${cell(l.name)}](${markdownHref(l.pcode)}) | ${l.pcode} | ${cell(l.category)} | ${l.repealed ? "已廢止" : "現行"} | ${counts.get(l.pcode) ?? 0} |`,
  );
  return [
    "# 法規索引",
    "",
    `資料日期：${latest.source_date}，共 ${laws.length} 部。`,
    "",
    "| 名稱 | pcode | 類別 | 狀態 | 待審查引用 |",
    "|---|---|---|---|---|",
    ...rows,
    "",
  ].join("\n");
}
