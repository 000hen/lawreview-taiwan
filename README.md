# tw-law-lean

檢查台灣法律中的條文交叉引用是否指向存在的條文，並把結果產生成 Lean 4 檔案，用 `native_decide` 證明所有引用都存在。設計參考 [jp-law-lean](https://github.com/eightman999/jp-law-lean)。

檢查範圍：

- 明示引用：「第X條」「第X條之一」「第X條至第Y條」（中文與阿拉伯數字）
- 相對引用：「前項」「同項」「前款」「同款」「前條」「次條」，解析成具體的條、項、款
- 跨法引用：「民法第X條」等，對照被引用法規的條文結構
- 授權依據：「本法依○○法第X條規定制定之」

## 執行

需要 Python 3.10 以上（只用標準函式庫）。Lean 驗證需要 [elan](https://github.com/leanprover/elan)，版本由 `lean-toolchain` 指定。

下載連結取自 data.gov.tw 資料集 18289 頁面，以環境變數傳入：

```powershell
$env:LAW_ZIP_URL = "<資料集 18289 的 ZIP 下載連結>"
$env:PYTHONPATH = "src"
```

```powershell
python -m tw_law_lean.cli fetch-html
```

```powershell
python -m tw_law_lean.cli check
```

```powershell
python -m tw_law_lean.cli diff data/snapshots/2026-10 data/snapshots/2026-11
```

```powershell
python -m tw_law_lean.cli lean --verify
```

```powershell
python -m unittest discover -s tests
```

- `fetch-html`：下載 ZIP 到 `data/law.zip`（已存在就不重抓），只對含相對引用的現行法規抓 `LawAll.aspx?pcode=` 頁面，每次間隔 1.5 秒，快取在 `data/html/`。非預期回應不重試，記錄在 `data/html/errors.tsv`。
- `check`：寫入快照 `data/snapshots/<YYYY-MM>/`（月份取自資料的 `UpdateDate`）。有 `target_missing`、`target_deleted` 或 `not_in_force` 時 exit code 為 1。
  - `issues.json`：`snapshot`、`source_date`、`issues[{id, pcode, law, article, kind, ref_text, reason}]`。`id` 是 `sha1(pcode|article|kind|ref_text)`，同樣的問題每月 id 相同。
  - `laws/<pcode>.json`：該法規引用的其他法規（`outgoing`）與引用它的法規（`incoming`），依對方法規分組。
- `diff`：比較兩份快照的 `issues.json`，輸出 `added`、`resolved` 兩個 id 清單與計數；`--out` 寫成檔案。
- `lean`：先寫各法規的條文結構檔 `data/structure/<pcode>.json`，再為每部法規產生 `lean/<pcode>.lean`；`--verify` 平行執行 `lean` 檢查。

`kind`：`internal`（本法）、`relative`（相對引用）、`external`（跨法）、`authority`（授權依據）。

`reason`：

| 原因 | 意義 |
| --- | --- |
| `target_missing` | 目標條、項或款不存在 |
| `target_deleted` | 目標條的內文是「（刪除）」 |
| `not_in_force` | 目標條依 `生效內容` 尚未施行，而引用它的條文已施行 |
| `unparsed` | 引用的法規名稱不在資料集內（簡稱、「同法」、法規命令等），未檢查 |

出現在修正、施行日期、行為時語境中的引用指舊版本條文，不列為問題。

人工抽查結果記在 `data/triage.json`（`{"<id>": {"status": "confirmed" | "false_positive" | "reported", "note": "..."}}`），只影響網站顯示。

抽查結果與已知限制見 [RESULT.md](RESULT.md)。

## 網站

`site/` 是 Astro 靜態網站，建置時讀 `data/` 下的 JSON，沒有後端：首頁（本月差異）、`/issues/`（篩選）、`/law/<pcode>/`、`/about/`。

```powershell
npm --prefix site ci
```

```powershell
npm --prefix site run build
```

## CI

`validate.yml`：每月 1 日與手動觸發。下載資料、跑測試、寫快照、與前一份快照做 `diff`、驗證 Lean、上傳 artifact，並把 `data/snapshots/` commit 回 repo。需要 repo variable `LAW_ZIP_URL`。

## 部署

用 Cloudflare Dashboard 連 GitHub repo（Workers Builds），不需要在 GitHub 存 Cloudflare 憑證。網站以 Workers 靜態資源部署，設定在 `site/wrangler.jsonc`。

Workers & Pages → 建立 → 匯入存放庫，選這個 repo：

| 設定 | 值 |
| --- | --- |
| 專案名稱 | `tw-law-lean`（與 `wrangler.jsonc` 的 `name` 相同） |
| 組建命令 | `npm run build` |
| 部署命令 | `npx wrangler deploy` |
| 進階設定 → 根目錄（路徑） | `site` |

建立後可在專案的設定 → 組建中設定組建監看路徑：`site/*`、`data/snapshots/*`、`data/triage.json`。Node 版本由 `site/.node-version` 指定。push 到 `main`（包含 CI commit 的新快照、手動修改 `triage.json`）都會觸發部署。

## 資料來源

法規資料來自**全國法規資料庫（法務部）**：

- 中文法規 XML：[data.gov.tw 資料集 18289](https://data.gov.tw/dataset/18289)「中文法規_法律資料檔下載」，依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)使用。
- 項、款、目結構：全國法規資料庫網站 `law.moj.gov.tw` 的 `LawAll.aspx` 頁面。

本工具的輸出不代表官方見解，條文內容以全國法規資料庫為準。

## 授權

程式碼採 [MIT](LICENSE) 授權。`data/` 中衍生自全國法規資料庫的資料依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)提供，使用時須標示來源。
