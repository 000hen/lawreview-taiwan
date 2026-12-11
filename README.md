# lawreview-taiwan

台灣法規懸空引用的公開審查清單，設計參考 [jp-law-lean](https://github.com/eightman999/jp-law-lean)。

檢查範圍：

- 明示引用：「第X條」「第X條之一」「第X條至第Y條」（中文與阿拉伯數字）
- 相對引用：「前項」「同項」「前款」「同款」「前條」「次條」，解析成具體的條、項、款
- 跨法引用：「民法第X條」等，對照被引用法規的條文結構
- 授權依據：「本法依○○法第X條規定制定之」

## 執行

需要 Python 3.10 以上（只用標準函式庫）。

下載連結取自 data.gov.tw 資料集 18289 頁面，以環境變數傳入：

```powershell
$env:LAW_ZIP_URL = "<資料集 18289 的 ZIP 下載連結>"
$env:PYTHONPATH = "src"
```

```powershell
python -m lawreview.cli fetch-html
```

```powershell
python -m lawreview.cli check
```

```powershell
python -m lawreview.cli diff data/snapshots/2026-10 data/snapshots/2026-11
```

```powershell
python -m lawreview.cli release 2026-11
```

```powershell
python -m unittest discover -s tests
```

- `fetch-html`：下載 ZIP 到 `data/law.zip`（已存在就不重抓），對所有現行法規抓 `LawAll.aspx?pcode=` 頁面，每次間隔 1.5 秒，快取在 `data/html/`。非預期回應不重試，記錄在 `data/html/errors.tsv`。
- `check`：依序讀取上一次的 `data/laws/`、算出新結果、寫入 `changes.json`、覆寫 `data/laws/`、寫入 `issues.json`。快照在 `data/snapshots/<YYYY-MM>/`（月份取自資料的 `UpdateDate`）。有 `target_missing`、`target_deleted` 或 `not_in_force` 時 exit code 為 1。
  - `data/laws/<pcode>.json`：每部法規（含已廢止）一個檔案。`body` 依原順序排列編章節標題（`heading`）與條文（`article`）；條文分成項（`paragraphs`）、款（`items`）、目（`subitems`），`refs` 記錄每筆引用所在的項、款、目（從 1 起算，0 代表沒有這一層）、在該段文字中的字元位置 `start`、`end`、目標 `targets`、`status` 與對應的 issue id。範圍引用只有一筆 ref，`targets` 放兩端。沒有 HTML 時 `has_html` 為 `false`，每行內文視為一項。
  - `issues.json`：`snapshot`、`source_date`、`stats`、`issues[{id, pcode, law, article, kind, ref_text, reason, target}]`。`id` 是 `sha1(pcode|article|kind|ref_text)`，同樣的問題每月 id 相同；`target` 是 `<pcode>:<條>-<之幾>`，沒有目標時為 `null`。`stats` 有法規數、現行法規數、缺 HTML 的法規，以及各 `kind` 檢查的引用數與各狀態的數量。
  - `changes.json`：與上一次 `data/laws/` 相比，新增、廢止或有條文變動的法規，以條為單位列出 `added`、`deleted`、`modified` 與新舊全文（比較前先去掉空白）。第一次執行時為 `"laws": []`、`"baseline": true`；同一個月份重跑時不覆寫。
- `release <YYYY-MM>`：把 `changelog/unreleased/*.md` 依 `type` 分組，連同該月快照的統計（`issues.json` 的 `stats`、`diff.json` 的計數）寫成 `changelog/<YYYY-MM>.md`，再刪除這些片段。該月的 changelog 已存在、或有片段格式錯誤時不寫任何檔案。
- `diff`：比較兩份快照的 `issues.json`，輸出 `added`、`resolved`、`moved`（引用文字改了但法規、條、種類、目標相同，視為同一個問題換了 id）、`skipped`（因該法規本月沒有 HTML 而消失的相對引用，不算解決）、`by_amendment`（來源條或目標條出現在新快照 `changes.json` 中的問題）與計數；`--out` 寫成檔案。

`kind`：`internal`（本法）、`relative`（相對引用）、`external`（跨法）、`authority`（授權依據）。

`reason`：

| 原因 | 意義 |
| --- | --- |
| `target_missing` | 目標條、項或款不存在 |
| `target_deleted` | 目標條的內文是「（刪除）」 |
| `not_in_force` | 目標條依 `生效內容` 尚未施行，而引用它的條文已施行 |
| `unparsed` | 引用的法規名稱不在資料集內（簡稱、「同法」、法規命令等），未檢查 |

出現在修正、施行日期、行為時語境中的引用指舊版本條文，不列為問題。

人工審查結果記在 `data/triage.json`（`{"<id>": {"status": "confirmed" | "false_positive" | "reported", "note": "..."}}`），只影響網站顯示。新 id 沒有紀錄、但在 `diff.json` 的 `moved` 中對應到有紀錄的舊 id 時，網站沿用舊 id 的紀錄。

審查流程：網站上每筆問題都有「回報」按鈕，會開一個預先填好的 GitHub issue（範本在 `.github/ISSUE_TEMPLATE/review.md`）。維護者看過之後更新 `data/triage.json`，push 後自動重新部署。

## 修改紀錄

改了規則、修了錯、做了一批人工判定時，在同一個 PR 加一個 `changelog/unreleased/<任意名稱>.md`：

```markdown
---
title: 跨法引用須法名緊接條號才確定範圍
type: rule
scope: [external]
delta: 跨法懸空 79 → 67
---

為什麼改、怎麼驗證（抽查幾筆、分類結果）。內文標題從 `####` 開始。
```

- `type`（必填）：`rule`（規則調整）、`fix`（錯誤修正）、`data`（資料）、`site`（網站）、`triage`（人工判定）。
- `scope`（選填）：受影響的 `kind`。
- `delta`（選填）：這次修改造成的數字變化。只寫變化量，總數由 `release` 從快照產生。

每月 CI 寫完快照後執行 `release`，月報在 [`changelog/`](changelog/)。目前的資料格式與已知限制見 [LIMITATIONS.md](LIMITATIONS.md)。

## 網站

`site/` 是 Astro 靜態網站，建置時讀 `data/` 下的 JSON，沒有後端：首頁（總覽）、`/issues/`（篩選）、`/laws/`、`/law/<pcode>/`（逐條閱讀）、`/changes/<YYYY-MM>/`（條文修正對照）、`/about/`。回報按鈕中的條文頁網址以建置時的環境變數 `SITE_URL` 為前綴。

```powershell
npm --prefix site ci
```

```powershell
npm --prefix site run build
```

## CI

`validate.yml`：每月 1 日與手動觸發。下載資料、跑測試、寫快照、與前一份快照做 `diff`、該月還沒有 changelog 時執行 `release`、上傳 artifact，並把 `data/snapshots/`、`data/laws/` 與 `changelog/` commit 回 repo。需要 repo variable `LAW_ZIP_URL`。

## 部署

用 Cloudflare Dashboard 連 GitHub repo（Workers Builds），不需要在 GitHub 存 Cloudflare 憑證。網站以 Workers 靜態資源部署，設定在 `site/wrangler.jsonc`。

Workers & Pages → 建立 → 匯入存放庫，選這個 repo：

| 設定 | 值 |
| --- | --- |
| 專案名稱 | `lawreview-taiwan`（與 `wrangler.jsonc` 的 `name` 相同） |
| 組建命令 | `npm run build` |
| 部署命令 | `npx wrangler deploy` |
| 進階設定 → 根目錄（路徑） | `site` |

建立後可在專案的設定 → 組建中設定組建監看路徑：`site/*`、`data/snapshots/*`、`data/laws/*`、`data/triage.json`。另在組建的環境變數設定 `SITE_URL`（網站網址，例如 `https://lawreview-taiwan.<帳號>.workers.dev`）。Node 版本由 `site/.node-version` 指定。push 到 `main`（包含 CI commit 的新快照、手動修改 `triage.json`）都會觸發部署。

## 資料來源

法規資料來自**全國法規資料庫（法務部）**：

- 中文法規 XML：[data.gov.tw 資料集 18289](https://data.gov.tw/dataset/18289)「中文法規_法律資料檔下載」，依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)使用。
- 項、款、目結構：全國法規資料庫網站 `law.moj.gov.tw` 的 `LawAll.aspx` 頁面。

本工具的輸出不代表官方見解，條文內容以全國法規資料庫為準。

## 授權

程式碼採 [MIT](LICENSE) 授權。`data/` 中衍生自全國法規資料庫的資料依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)提供，使用時須標示來源。
