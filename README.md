# lawreview-taiwan

找出台灣法規中「引用到不存在條文」的地方，整理成公開審查清單。設計參考 [jp-law-lean](https://github.com/eightman999/jp-law-lean)。

例如社會秩序維護法 §91-1 引用刑法 §285，但刑法 §285 已經刪除。這類問題通常出在被引用的法規修正後，引用它的條文沒有跟著改。

檢查的引用：

- 本法條文：「第X條」「第X條至第Y條」
- 相對引用：「前項」「同款」「前條」等
- 其他法規：「民法第X條」
- 授權依據：「本法依○○法第X條規定制定之」

每月自動重新檢查一次，結果放在網站上，任何人都可以回報某筆是真的錯誤還是誤判。

## 使用

需要 Python 3.10 以上，不需要安裝其他套件。下載連結取自 [data.gov.tw 資料集 18289](https://data.gov.tw/dataset/18289)。

```powershell
$env:LAW_ZIP_URL = "<資料集 18289 的 ZIP 下載連結>"
$env:ORDER_ZIP_URL = "https://sendlaw.moj.gov.tw/PublicData/GetFile.ashx?DType=XML&AuData=CM"
$env:PYTHONPATH = "src"
```

下載法規資料（第一次約需 30 分鐘）：

```powershell
python -m lawreview.cli fetch-html
```

檢查並寫出結果到 `data/snapshots/<年-月>/`：

```powershell
python -m lawreview.cli check
```

比較兩個月份：

```powershell
python -m lawreview.cli diff data/snapshots/2026-10 data/snapshots/2026-11
```

執行測試：

```powershell
python -m unittest discover -s tests
```

## 網站

`site/` 是 Astro 靜態網站，可以瀏覽問題清單、逐條閱讀法規、查看每月條文修正。

```powershell
npm --prefix site ci
```

```powershell
npm --prefix site run dev
```

## 文件

- [changelog/](changelog/)：每月的檢查結果與規則修改紀錄
- [LIMITATIONS.md](LIMITATIONS.md)：資料格式與已知限制
- [AGENTS.md](AGENTS.md)：給開發者與 AI agent 的專案說明（目錄、輸出格式、修改流程、CI 與部署）

## 資料來源

法規資料來自**全國法規資料庫（法務部）**：

- 中文法規 XML：[data.gov.tw 資料集 18289](https://data.gov.tw/dataset/18289)，依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)使用。
- 項、款、目結構：`law.moj.gov.tw` 的 `LawAll.aspx` 頁面。

本工具的輸出不代表官方見解，條文內容以全國法規資料庫為準。

## 授權

程式碼採 [MIT](LICENSE) 授權。`data/` 中衍生自全國法規資料庫的資料依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)提供，使用時須標示來源。
