# AGENTS.md

台灣法規懸空引用檢查器：Python 從全國法規資料庫的 XML／HTML 抽出條文引用，判斷目標是否存在，輸出 JSON 快照；Astro 靜態網站讀這些 JSON，提供公開審查。

## 從哪裡開始

| 想做的事 | 先讀 |
|---|---|
| 了解目前規則能做到哪裡、做不到什麼 | [LIMITATIONS.md](LIMITATIONS.md) |
| 了解規則為什麼長這樣（每一輪抽查的結果） | [changelog/](changelog/) 各月份，最早是 `2026-11.md` |
| 改引用抽取規則 | `src/lawreview/rules/`（一個規則一個檔案，各是一個 `Rule` 子類別，實作 `apply(scan, step) -> bool`；`__init__.py` 的 `RULES` 決定順序，新規則加在適當位置；共用的 `Scan`、`Step`、`Ref` 在 `scan.py`）、`lex.py`（一次切出法名、本法／同法、簡稱與第X條 token）、`extract.py`（逐句走過 token 並套用 `RULES`）、`src/lawreview/relative/`（前條、前二項、同款等相對引用，一種寫法一個檔案，各是一個 `RelativeRule` 子類別；`__init__.py` 的 `RELATIVE_RULES` 決定比對順序）、`src/lawreview/resolve.py`（對應目標與判定狀態）；真實條文案例在 `tests/test_regression.py`，其餘在 `tests/test_check.py` 的 `ExtractTest`、`RelativeTest` |
| 改 XML／HTML 解析、項款目結構 | `src/lawreview/parse.py` |
| 改每部法規的 JSON 內容或 `changes.json` | `src/lawreview/document.py` |
| 改指令、`issues.json`、`diff`、`release` | `src/lawreview/cli.py` |
| 改網站 | `site/src/`；JSON 型別在 `site/src/lib/data.ts` |
| 改人工判定 | `data/triage.json` |

## 目錄

```
src/lawreview/   cli.py（指令與輸出）、lex.py（切 token）、rules/（引用規則，一個規則一個檔案）、relative/（相對引用，一種寫法一個檔案）、extract.py（引用抽取）、resolve.py（目標與判定）、parse.py（XML/HTML）、document.py（法規 JSON）
tests/           test_check.py、test_regression.py（抽查過的真實條文），fixtures/ 是小型 XML/HTML
data/laws/       每部法規一個 JSON（CI 產生，不要手改）
data/snapshots/  <YYYY-MM>/issues.json、changes.json、diff.json（CI 產生，不要手改）
data/triage.json 人工判定（手改）
changelog/       每月月報；unreleased/ 放尚未發布的片段
site/            Astro 網站，建置時讀 data/ 下的 JSON
```

`data/law.zip`（法律）、`data/order.zip`（命令，只當引用目標）與 `data/html/` 是下載快取，不進 git。

## 指令

Python 3.10 以上，只用標準函式庫。在 repo 根目錄執行，先設定 `PYTHONPATH=src`。

```
python -m unittest discover -s tests              # 測試，不需要網路或資料
python -m lawreview.cli fetch-html                # 下載法律 ZIP 與所有現行法規的 HTML
python -m lawreview.cli check                     # 寫 data/laws/ 與 data/snapshots/<YYYY-MM>/（沒有 data/order.zip 時先下載）
python -m lawreview.cli diff <舊快照> <新快照> [--out 檔案]
python -m lawreview.cli release <YYYY-MM>         # 合併 changelog 片段成月報
npm --prefix site ci && npm --prefix site run build
```

`check` 有 `target_missing`、`target_deleted`、`not_in_force` 時 exit code 為 1，這是正常結果。`fetch-html` 每次請求間隔 1.5 秒，不要調低或平行化。

## 每次修改都要做的事

1. **跑測試**。改規則前先把觸發修改的真實條文節錄與預期結果加進 `tests/test_regression.py`，確認它在修改前失敗；人造的邊界案例放在 `tests/test_check.py`。
2. **改規則就要抽查**：有完整資料時重跑 `check`，把懸空結果的變化逐筆看過，分成「真的錯誤／引用舊版本／尚未施行／解析誤判」。
3. **在同一個 PR 加一個 changelog 片段** `changelog/unreleased/<任意名稱>.md`：

   ```markdown
   ---
   title: 跨法引用須法名緊接條號才確定範圍
   type: rule
   scope: [external]
   delta: 跨法懸空 79 → 67
   ---

   為什麼改、抽查幾筆、分類結果。內文標題從 `####` 開始。
   ```

   - `type`（必填）：`rule` 規則調整、`fix` 錯誤修正、`data` 資料、`site` 網站、`triage` 人工判定。
   - `scope`（選填）：受影響的 `kind`。
   - `delta`（選填）：只寫變化量。總數由 `release` 從快照產生，不要手寫。
   - 不要手改 `changelog/<YYYY-MM>.md`，也不要自己跑 `release`；每月 CI 會做。
4. **限制有變就改 [LIMITATIONS.md](LIMITATIONS.md)**：新增、修正或移除一項限制時直接改它，它只描述現況。
5. **改 JSON 格式時同步改 `site/src/lib/data.ts`** 的型別，並建置網站確認。

## 輸出格式

### `kind` 與 `reason`

- `kind`：`internal`（本法）、`relative`（前項、同款、前條…）、`external`（跨法）、`authority`（「本法依○○法第X條制定之」）。
- `reason`：

| 原因 | 意義 |
|---|---|
| `target_missing` | 目標條、項或款不存在 |
| `target_deleted` | 目標條的內文是「（刪除）」 |
| `not_in_force` | 目標條依 `LawEffectiveNote`（生效內容）尚未施行，而引用它的條文已施行 |
| `unparsed` | 引用的法規名稱不在法律或命令資料集內（條約、未收錄的舊法規、錯字等），未檢查 |

- 每筆 ref 另有 `status`：上面四種加上 `ok`、`historical`（修正、施行日期、行為時語境中的引用，指舊版本條文，不算問題）。

### `data/snapshots/<YYYY-MM>/`（月份取自資料的 `UpdateDate`）

- `issues.json`：`snapshot`、`source_date`、`stats`、`issues[{id, pcode, law, article, kind, ref_text, reason, target}]`。
  - `id` = `sha1(pcode|article|kind|ref_text)`，同樣的問題每月 id 相同。**改抽取規則若改變 `ref_text`，id 會變，`triage.json` 的紀錄會對不上**；`diff` 的 `moved` 只能接回部分。
  - `target` 是 `<pcode>:<條>-<之幾>`，沒有目標時為 `null`。
  - `stats`：法規數、現行法規數、缺 HTML 的法規、各 `kind` 的檢查數與各 `status` 數量。
- `changes.json`：與上一次 `data/laws/` 相比，新增、廢止或有條文變動的法規，以條為單位列出 `added`、`deleted`、`modified` 與新舊全文（去掉空白後比較）。第一次為 `"laws": []`、`"baseline": true`；同月重跑不覆寫。
- `diff.json`：`added`、`resolved`、`moved`（引用文字改了但法規、條、種類、目標相同）、`skipped`（該法規本月沒有 HTML 而消失的相對引用，不算解決）、`by_amendment`（來源或目標條出現在 `changes.json` 的問題）、`counts`。

### `data/laws/<pcode>.json`

每部法規（含已廢止）一個檔案。`body` 依原順序排列編章節標題（`heading`）與條文（`article`）；條文分成 `paragraphs`、`items`、`subitems`。`refs` 記錄每筆引用所在的項、款、目（從 1 起算，0 代表沒有這一層）、在該段文字中的 `start`、`end`、`targets`、`status` 與 issue id。範圍引用只有一筆 ref，`targets` 放兩端。沒有 HTML 時 `has_html` 為 `false`，每行內文視為一項。

### `data/triage.json`

`{"<id>": {"status": "confirmed" | "false_positive" | "reported", "note": "..."}}`，只影響網站顯示。新 id 沒有紀錄、但在 `diff.json` 的 `moved` 中對應到有紀錄的舊 id 時，網站沿用舊紀錄。審查回報來自 GitHub issue（範本 `.github/ISSUE_TEMPLATE/review.md`）。

## CI 與部署

- `.github/workflows/validate.yml`：每月 1 日與手動觸發。測試 → `fetch-html` → `check` → `diff` → 該月還沒有 changelog 時 `release` → 把 `data/snapshots/`、`data/laws/`、`changelog/` 推到 `snapshot/<YYYY-MM>` 分支並開 PR 到 main（main 的 ruleset `protect-main` 要求經 PR 合併且需 1 個 approval，合併後網站才會更新）。ZIP 與 HTML 都取自 `law.moj.gov.tw`（網址在 `cli.py`）；`sendlaw.moj.gov.tw` 從 GitHub runner 連不上，不要改回去。需要在 Settings → Actions → General 開啟「Allow GitHub Actions to create and approve pull requests」。
- 網站由 Cloudflare Workers Builds 在 push 到 main 時建置部署（包含 CI commit 的新快照、手動修改 `triage.json`），不需要在 GitHub 存 Cloudflare 憑證。設定在 `site/wrangler.jsonc`，Node 版本由 `site/.node-version` 指定。

第一次設定（Cloudflare Dashboard → Workers & Pages → 建立 → 匯入存放庫）：

| 設定 | 值 |
|---|---|
| 專案名稱 | `lawreview-taiwan`（與 `wrangler.jsonc` 的 `name` 相同） |
| 組建命令 | `npm run build` |
| 部署命令 | `npx wrangler deploy` |
| 進階設定 → 根目錄（路徑） | `site` |
| 組建監看路徑 | `site/*`、`data/snapshots/*`、`data/laws/*`、`data/triage.json` |
| 組建環境變數 `SITE_URL` | 網站網址，例如 `https://lawreview-taiwan.<帳號>.workers.dev`；回報按鈕中條文頁網址、canonical 與 `sitemap.xml` 的前綴 |

## 慣例

- 文件用繁體中文，程式識別字與註解用英文。
- 不加依賴：Python 只用標準函式庫，網站只有 Astro。
- 條文內容一律取自 XML；HTML 只提供項、款、目切分（細節見 LIMITATIONS.md）。
