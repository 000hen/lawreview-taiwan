import { execSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

export type Kind = "internal" | "relative" | "external" | "authority";
export type Reason = "target_missing" | "target_deleted" | "not_in_force" | "unparsed";
export type RefStatus = "ok" | "historical" | Reason;

export type Issue = {
  id: string;
  pcode: string;
  law: string;
  article: string;
  kind: Kind;
  ref_text: string;
  reason: Reason;
  target: string | null;
};

type KindStats = { checked: number } & Record<RefStatus, number>;
export type Stats = { laws: number; current: number; missing_html: string[]; by_kind: Record<Kind, KindStats> };
type Snapshot = { snapshot: string; source_date: string; stats: Stats; issues: Issue[] };
export type Diff = {
  added: string[];
  resolved: string[];
  moved: { old: string; new: string }[];
  skipped: string[];
  by_amendment: string[];
  counts: Record<"added" | "resolved" | "moved" | "skipped", number>;
};
export type ArticleChange = {
  key: string;
  label: string;
  change: "added" | "deleted" | "modified";
  old: string | null;
  new: string | null;
};
export type Changes = {
  snapshot: string;
  previous_source_date: string | null;
  baseline?: boolean;
  laws: { pcode: string; name: string; change: "added" | "repealed" | "modified"; articles: ArticleChange[] }[];
};

export type Target = { pcode: string; key: string; para: number; item: number };
export type Ref = {
  para: number;
  item: number;
  subitem: number;
  start: number;
  end: number;
  kind: Kind;
  targets: Target[];
  status: RefStatus;
  issue: string | null;
};
export type Paragraph = { text: string; items: { text: string; subitems: string[] }[] };
export type Article = {
  type: "article";
  key: string;
  label: string;
  deleted: boolean;
  pending: boolean;
  paragraphs: Paragraph[];
  refs: Ref[];
};
export type LawDoc = {
  pcode: string;
  name: string;
  repealed: boolean;
  category: string;
  source_date: string;
  has_html: boolean;
  body: ({ type: "heading"; text: string } | Article)[];
};
export type TriageStatus = "confirmed" | "false_positive" | "reported";

export const REASONS: Record<Reason, string> = {
  target_missing: "目標不存在",
  target_deleted: "目標已刪除",
  not_in_force: "目標尚未施行",
  unparsed: "無法解析",
};
export const REF_STATUSES: Record<RefStatus, string> = { ok: "存在", historical: "舊版本語境", ...REASONS };
export const KINDS: Record<Kind, string> = {
  internal: "本法",
  relative: "相對",
  external: "跨法",
  authority: "授權依據",
};
export const STATUSES: Record<TriageStatus | "unreviewed", string> = {
  unreviewed: "未審",
  confirmed: "確認",
  false_positive: "誤報",
  reported: "已通報",
};
export const REPO = "https://github.com/000hen/lawreview-taiwan";
export const SITE_URL = (process.env.SITE_URL ?? "").replace(/\/$/, "");
export const BUILD_SHA = process.env.WORKERS_CI_COMMIT_SHA ?? gitHead();

function gitHead() {
  try {
    return execSync("git rev-parse HEAD", { encoding: "utf-8", stdio: ["ignore", "pipe", "ignore"] }).trim();
  } catch {
    return undefined;
  }
}

const DATA = path.resolve(process.env.DATA_DIR ?? "../data");
const SNAPSHOTS = path.join(DATA, "snapshots");
const LAWS = path.join(DATA, "laws");
const readJson = <T>(file: string): T => JSON.parse(fs.readFileSync(file, "utf-8"));
const readOptional = <T>(file: string): T | null => (fs.existsSync(file) ? readJson<T>(file) : null);

export const months = fs
  .readdirSync(SNAPSHOTS)
  .filter((name) => /^\d{4}-\d{2}$/.test(name) && fs.existsSync(path.join(SNAPSHOTS, name, "issues.json")))
  .sort();
const snapshotFile = (month: string, file: string) => path.join(SNAPSHOTS, month, file);

export const snapshotOf = (month: string) => readJson<Snapshot>(snapshotFile(month, "issues.json"));
export const changesOf = (month: string) => readOptional<Changes>(snapshotFile(month, "changes.json"));
export const diffOf = (month: string) => readOptional<Diff>(snapshotFile(month, "diff.json"));
export const changeMonths = months.filter((month) => {
  const changes = changesOf(month);
  return changes && !changes.baseline;
});
export const previousMonth = (month: string) => months[months.indexOf(month) - 1] ?? null;

export const latest = snapshotOf(months.at(-1)!);
export const latestChanges = changesOf(latest.snapshot);
export const latestDiff = diffOf(latest.snapshot);

const triage: Record<string, { status: TriageStatus; note?: string }> =
  readOptional(path.join(DATA, "triage.json")) ?? {};
const movedFrom = new Map<string, string>();
for (const month of months) for (const m of diffOf(month)?.moved ?? []) movedFrom.set(m.new, m.old);

function triageOf(id: string, seen = new Set<string>()): { status: TriageStatus; note?: string } | undefined {
  if (triage[id]) return triage[id];
  const old = movedFrom.get(id);
  return old && !seen.has(old) ? triageOf(old, seen.add(id)) : undefined;
}

export const statusOf = (issue: Issue) => triageOf(issue.id)?.status ?? "unreviewed";
export const noteOf = (issue: Issue) => triageOf(issue.id)?.note;

export const lawCodes = fs
  .readdirSync(LAWS)
  .filter((file) => file.endsWith(".json"))
  .map((file) => file.replace(/\.json$/, ""));
export const lawDoc = (pcode: string) => readJson<LawDoc>(path.join(LAWS, `${pcode}.json`));

export const articleKey = (label: string) => {
  const m = label.match(/第(\d+)條(?:之(\d+))?/);
  return m ? `${m[1]}-${m[2] ?? 0}` : "";
};
export const articleHref = (pcode: string, key: string) => `/law/${pcode}/#a-${key}`;
export const issueHref = (issue: Issue) => articleHref(issue.pcode, articleKey(issue.article));
export const targetHref = (from: string, t: Target) => {
  if (!articleKeys) loadAll();
  if (!articleKeys!.get(t.pcode)?.has(t.key)) return undefined;
  return t.pcode === from ? `#a-${t.key}` : articleHref(t.pcode, t.key);
};
export const lawUrl = (pcode: string) => `https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=${pcode}`;
export const refLabel = (text: string) => text.replace("->none", " → （無）").replace("->", " → ");

export function segmentText(article: Article, ref: Pick<Ref, "para" | "item" | "subitem">) {
  const para = article.paragraphs[ref.para - 1];
  if (!ref.item) return para.text;
  const item = para.items[ref.item - 1];
  return ref.subitem ? item.subitems[ref.subitem - 1] : item.text;
}

export function reportUrl(issue: Issue) {
  const body = [
    `- id：${issue.id}`,
    `- 法規：${issue.law}（${issue.pcode}）`,
    `- 條號：${issue.article}`,
    `- 引用：${refLabel(issue.ref_text)}`,
    `- 原因：${REASONS[issue.reason]}（${issue.reason}）`,
    `- 條文頁：${SITE_URL}${issueHref(issue)}`,
    "",
    "## 判斷",
    "",
    "- [ ] 確認錯誤",
    "- [ ] 誤判",
    "",
    "## 理由",
    "",
    "",
  ].join("\n");
  const params = new URLSearchParams({
    labels: "review",
    title: `[審查] ${issue.law} ${issue.article}：${refLabel(issue.ref_text)}`,
    body,
  });
  return `${REPO}/issues/new?${params}`;
}

export type Citation = { pcode: string; name: string; key: string; label: string; text: string; status: RefStatus };

let citations: Map<string, Map<string, Citation[]>> | null = null;
let summaries: { pcode: string; name: string; repealed: boolean; category: string }[] | null = null;
let articleKeys: Map<string, Set<string>> | null = null;

function loadAll() {
  citations = new Map();
  summaries = [];
  articleKeys = new Map();
  for (const pcode of lawCodes) {
    const doc = lawDoc(pcode);
    summaries.push({ pcode, name: doc.name, repealed: doc.repealed, category: doc.category });
    articleKeys.set(pcode, new Set(doc.body.flatMap((e) => (e.type === "article" ? [e.key] : []))));
    for (const entry of doc.body) {
      if (entry.type !== "article") continue;
      for (const ref of entry.refs) {
        for (const target of new Set(ref.targets.map((t) => t.pcode))) {
          if (target === pcode) continue;
          const byLaw = citations.get(target) ?? new Map<string, Citation[]>();
          citations.set(target, byLaw);
          const list = byLaw.get(pcode) ?? [];
          byLaw.set(pcode, list);
          list.push({
            pcode,
            name: doc.name,
            key: entry.key,
            label: entry.label,
            text: segmentText(entry, ref).slice(ref.start, ref.end),
            status: ref.status,
          });
        }
      }
    }
  }
}

export function citationsOf(pcode: string) {
  if (!citations) loadAll();
  return [...(citations!.get(pcode)?.values() ?? [])];
}

export function lawSummaries() {
  if (!summaries) loadAll();
  return summaries!;
}
