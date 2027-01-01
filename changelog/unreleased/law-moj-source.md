---
title: 法規 ZIP 改從 law.moj.gov.tw 的 API 下載
type: fix
---

每月檢查從 GitHub runner 連不上 `sendlaw.moj.gov.tw`，下載 ZIP 時逾時失敗。改用全國法規資料庫 API（`law.moj.gov.tw/api/Ch/Law/XML`、`Order/XML`），與 HTML 同一個主機，也不再需要 `LAW_ZIP_URL`、`ORDER_ZIP_URL`。

API 的 XML 欄位是英文名稱，解析器改讀新格式。舊的 `data/law.zip`、`data/order.zip` 快取要刪除後重新下載。
