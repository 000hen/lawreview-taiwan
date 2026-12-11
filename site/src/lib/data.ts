import fs from "node:fs";
import path from "node:path";

export type Issue = {
  id: string;
  pcode: string;
  law: string;
  article: string;
  kind: "internal" | "relative" | "external" | "authority";
  ref_text: string;
  reason: "target_missing" | "target_deleted" | "not_in_force" | "unparsed";
};

type Snapshot = { snapshot: string; source_date: string; issues: Issue[] };
type Diff = { added: string[]; resolved: string[]; counts: { added: number; resolved: number } };
type Link = { article: string; kind: Issue["kind"]; ref_text: string; target: string };
type LawGroup = { pcode: string; name: string; refs: Link[] };
export type LawPage = {
  pcode: string;
  name: string;
  repealed: boolean;
  articles: number;
  outgoing: LawGroup[];
  incoming: LawGroup[];
};
export type TriageStatus = "confirmed" | "false_positive" | "reported";

export const REASONS: Record<Issue["reason"], string> = {
  target_missing: "目標不存在",
  target_deleted: "目標已刪除",
  not_in_force: "目標尚未施行",
  unparsed: "無法解析",
};
export const KINDS: Record<Issue["kind"], string> = {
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

const DATA = path.resolve(process.env.DATA_DIR ?? "../data");
const SNAPSHOTS = path.join(DATA, "snapshots");
const readJson = <T>(file: string): T => JSON.parse(fs.readFileSync(file, "utf-8"));

const months = fs
  .readdirSync(SNAPSHOTS)
  .filter((name) => /^\d{4}-\d{2}$/.test(name))
  .sort();
const latestDir = path.join(SNAPSHOTS, months.at(-1)!);

export const latest = readJson<Snapshot>(path.join(latestDir, "issues.json"));
export const previous =
  months.length > 1 ? readJson<Snapshot>(path.join(SNAPSHOTS, months.at(-2)!, "issues.json")) : null;
export const diff = fs.existsSync(path.join(latestDir, "diff.json"))
  ? readJson<Diff>(path.join(latestDir, "diff.json"))
  : null;

const triageFile = path.join(DATA, "triage.json");
const triage: Record<string, { status: TriageStatus; note?: string }> = fs.existsSync(triageFile)
  ? readJson(triageFile)
  : {};

export const statusOf = (issue: Issue) => triage[issue.id]?.status ?? "unreviewed";
export const noteOf = (issue: Issue) => triage[issue.id]?.note;

export const lawCodes = fs
  .readdirSync(path.join(latestDir, "laws"))
  .map((file) => file.replace(/\.json$/, ""));
export const lawPage = (pcode: string) => readJson<LawPage>(path.join(latestDir, "laws", `${pcode}.json`));

export const lawUrl = (pcode: string) => `https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=${pcode}`;
export const refLabel = (text: string) => text.replace("->none", " → （無）").replace("->", " → ");
