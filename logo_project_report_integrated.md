# Logo 資料集 Schema 與品牌抓取整合報告

## 1. 報告目的

這份報告整合目前 `Logo` 專案中與品牌 schema、品牌知識抓取流程、工具選型與 demo 驗證相關的內容，目的是提供一份可以直接討論的正式說明文件。

目前工作重點不是直接完成整個 benchmark，而是先回答三個核心問題：

1. 品牌與 logo 資料應該如何設計 schema。
2. 這份 schema 是否符合 proposal 與學長期待的方向。
3. 目前的抓取流程是否已經能用多家公司做初步泛化驗證。

## 2. 問題背景與設計方向

根據 reference 中的 proposal 與說明文件，這個資料集的核心不應該只是 `logo detection`。更重要的方向是把品牌知識、logo 歷史、產品發展、圖像實例與下游任務一起納入同一個資料框架。

因此目前的設計主張是：

`品牌知識 + logo 版本 + 圖像實例 + 任務標註`

這樣的拆法對應到學長提到的重點：

- 成立時間
- 創辦人
- 成立地
- 公司成長經歷
- 產品發展經歷
- logo 演進

也就是說，logo 只是品牌知識的一部分，而不是整份資料集的唯一中心。

## 3. 與 Proposal 的對應

目前 schema 設計已經對齊 proposal 的幾個核心方向：

- `Brand Ontology / Brand KG`
- `fine-grained logo variant recognition`
- `world knowledge QA`
- `presence reasoning / risk understanding`
- `editing / decomposition / composition`

如果更精確地描述目前狀態，可以分成兩層：

1. `schema 設計`
   目前已經具備完整骨架，方向正確。

2. `實際資料生產流程`
   目前先完成品牌核心知識層，尚未擴展到完整 image / instance / QA / editing 層。

## 4. 目前的 Schema 設計

### 4.1 六個核心實體

目前建議的正式 schema 骨架包含 6 個核心實體：

1. `brand_entity`
2. `logo_variant`
3. `image_asset`
4. `logo_instance`
5. `qa_item`
6. `edit_triplet`

這樣的正規化拆法比單一 flat JSON 更合理，因為：

- 品牌知識可以被多張圖片重用
- 同一品牌可能有多個 logo 版本
- 同一張圖可能有多個 logo instance
- QA 與 editing 任務的資料結構天然不同

### 4.2 目前品牌核心輸出的正式欄位

在目前的 brand fetcher 階段，已經正式輸出的 brand-core schema 為：

- `brand_entity`
- `logo_variants`
- `timeline_events`
- `product_lines`
- `source_trace`

其中：

- `brand_entity` 描述品牌本體知識
- `logo_variants` 描述不同 logo 歷史版本
- `timeline_events` 描述品牌歷史與 logo 演進事件
- `product_lines` 描述主要產品線與服務線
- `source_trace` 保留來源、模式與可追溯資訊

這代表目前的輸出已不只是「品牌基本資料」，而是已經能支撐品牌歷史導覽與 logo 演進敘事。

### 4.3 各層的角色

`brand_entity`

- 品牌正式名稱、別名、成立資訊、總部、產業、產品、歷史摘要
- 是整份資料集的知識核心

`logo_variant`

- 各 logo 版本的名稱、期間、色彩、形態、描述、參考圖
- 支援 logo timeline 與 variant recognition

`timeline_events`

- 品牌歷史事件與 logo change 事件
- 支援歷史導覽、timeline QA、事件推理

`product_lines`

- 品牌主要產品線或服務線
- 支援產品演進敘事與產品相關 QA

`image_asset` / `logo_instance` / `qa_item` / `edit_triplet`

- 目前已完成 schema 設計，但尚未在現階段 brand fetcher 中完整落地

## 5. 為什麼目前的 Schema 是合理的

目前這份 schema 可以說是合理的 v1 骨架，原因如下：

1. 它不再只做 logo detection，而是把品牌歷史知識放回核心。
2. `logo_variant` 被獨立成正式結構，這對 timeline reasoning 非常重要。
3. `timeline_events` 與 `product_lines` 已經被納入正式 schema，而不是暫時輸出。
4. schema 已經用多家公司做了初步驗證，不是只為 Apple 特製。

但也要誠實說明：

- 這是合理的 v1，不是最終定版
- `image_asset`、`logo_instance`、`qa_item`、`edit_triplet` 還需要下一階段再完整接上
- `timeline_events` 與 `product_lines` 的細緻度未來還可以再收斂

## 6. 目前抓取流程的設計

### 6.1 流程總覽

目前 `brand_data_fetcher.py` 的工作目標，是把 schema 規範落地成可執行的品牌核心抓取流程，而不是直接建完整 benchmark。

現階段的流程大致為：

`source selection / discovery`
-> `page fetch`
-> `structured extraction`
-> `normalize into brand schema`

### 6.2 strict mode

`strict` 模式使用固定可信來源：

- Wikipedia
- Wikidata
- 已知 logo history 頁

優點：

- 穩定
- 可重現
- 適合 schema 討論

缺點：

- 若資料不在固定來源，補全能力有限

### 6.3 discovery mode

`discovery` 模式會先做來源探索：

1. 建立搜尋 query
2. 找候選來源
3. 做基本 ranking
4. 選出品牌主頁來源與 logo history 來源
5. 回到固定 schema 輸出

目前 discovery 的定位不是完全自由研究 agent，而是保守版 agent：

- agent 行為主要用在 `找來源`
- 最終輸出仍然受固定 schema 約束

這是刻意的設計，因為目前階段學長更在意 schema 規範，而不是完全自由的 crawler。

## 7. 為什麼使用 crawl4ai 與 ollama

### 7.1 crawl4ai 的角色與動機

`crawl4ai` 在目前流程中的角色是：

- 抓取 Wikipedia、logo history、official site 等頁面
- 把頁面轉成較乾淨、可後續處理的內容
- 支援多來源 discovery flow
- 作為後續結構化抽取的中介層

選擇 `crawl4ai` 的主要動機有三個：

1. 我們需要的不只是抓 HTML，而是能支援 `來源探索 -> 頁面抓取 -> 後處理抽取` 的流程。
2. 資料不會固定存在單一網站，所以工具必須支援 discovery mode。
3. 後續若要往更強的 agentic crawling 演進，`crawl4ai` 本身保留了 LLM extraction 與 adaptive crawling 的延伸空間。

### 7.2 ollama 的角色與動機

`ollama` 在目前流程中的角色是本地 LLM 推論層，目前主要用於：

- logo history 頁面的 `logo_variants` 抽取 fallback
- 非固定版型頁面的結構化資訊整理

目前使用的 provider 為：

- `ollama/qwen2.5:7b-instruct`

選擇 `ollama` 的主要動機有三個：

1. 純 heuristic parser 難以跨品牌泛化。
2. logo history 頁面通常是半結構化文章，不同網站版型差異大，適合做 schema-constrained extraction。
3. 使用本地 LLM 比遠端 API 更方便在 lab 環境中反覆測試與調 prompt。

### 7.3 為什麼不是全寫死，也不是全交給 LLM

目前的設計不是：

- 全手寫 parser
- 也不是把整份 schema 都交給 LLM 自由生成

而是三層分工：

1. `schema`
   決定最後輸出的固定欄位與欄位關係

2. `crawl4ai`
   負責找來源、抓頁面、整理內容

3. `ollama / LLM extraction`
   對 heuristic 難以泛化的部分做結構化抽取，並回到固定 schema

這樣的好處是：

- 保留 schema 穩定性
- 提升跨品牌泛化能力
- 避免讓模型自由發揮到輸出格式失控

## 8. 目前腳本介面與執行方式

目前 logo 抽取支援：

- `--logo-parser heuristic`
- `--logo-parser auto`
- `--logo-parser llm`

目前最建議的模式是：

- `--logo-parser auto`

因為它能先使用 heuristic parser，若遇到頁型泛化問題，再 fallback 到本地 LLM。

範例：

```bash
/mnt/disk8t/conda-envs/logo/bin/python /mnt/disk8t/Logo/brand_data_fetcher.py \
  --brand Apple \
  --wikidata-id Q312 \
  --wikipedia-title Apple_Inc. \
  --mode discovery \
  --logo-parser auto \
  --data-root /mnt/disk8t/Logo/data/brands \
  --output /mnt/disk8t/Logo/apple_brand_schema_discovery.json
```

## 9. 資料夾格式

目前的品牌本地落地格式為：

```text
Logo/
  data/
    brands/
      apple/
        schema/
        assets/
          logo_variants/
          support/
        demo/
```

其中：

- `schema/`
  放該品牌的 schema JSON

- `assets/logo_variants/`
  放各 logo 版本對應的參考圖

- `assets/support/`
  放整體 logo 歷史拼圖與輔助圖

- `demo/`
  放對應品牌的互動式導覽頁

這樣設計的好處是：

- schema 與資產分離
- `logo_variant` 作為一等公民有自己的目錄
- 未來補 `image_asset`、`logo_instance`、`qa_item`、`edit_triplet` 也容易擴充

## 10. 目前的驗證結果

### 10.1 Apple

Apple 是目前最穩定的驗證案例。

目前已能輸出：

- `brand_entity`
- `logo_variants = 3`
- `timeline_events = 11`
- `product_lines`

logo variants 目前包含：

1. `Newton illustration`
2. `Rainbow bitten apple`
3. `Monochrome bitten apple`

Apple 也已經完成本地參考圖下載，以及互動式 demo 生成。

### 10.2 Samsung

Samsung 的測試主要用來確認 discovery mode 與 LLM fallback 是否具備泛化能力。

目前結果顯示：

- source discovery 可以泛化
- heuristic parser 對 Samsung 頁型不夠穩
- 啟用本地 LLM fallback 後，已能抽出多個 `logo_variants`

這說明 `heuristic + LLM fallback` 的方向是有效的。

### 10.3 Nike

Nike 作為第三家公司，主要用來驗證目前 brand-core schema 是否能被重用到不同產業與不同品牌類型。

目前結果顯示：

- schema 結構可被重用
- 但 logo timeline 的細緻度仍可再提升

這代表目前的 schema 已經不是只對 Apple 有效，而是具備初步跨品牌可重用性。

## 11. 目前可做的 Demo

目前已做出品牌歷史導覽型 demo，包含：

- 品牌總覽
- 歷史時間線
- logo 演進帶
- 來源與產品線

目前已有三家公司 demo：

- Apple
- Samsung
- Nike

並已有總入口頁可切換瀏覽不同品牌。

這表示目前的 brand-core schema 已經足以支撐一個「可視化品牌歷史導覽」的研究型 demo。

## 12. 目前結論

目前可以給出的整體判斷是：

1. schema 方向是對的，而且已經抓到 proposal 與學長想要的核心。
2. `timeline_events` 與 `product_lines` 已經應正式視為 schema 的一部分。
3. `crawl4ai + ollama` 的工具分工是合理的，不是隨意拼裝。
4. Apple、Samsung、Nike 的驗證顯示，這份 brand-core schema 已具備初步泛化能力。

但同時也需要誠實說明：

- 目前完成的是 brand-core 層，不是整份 benchmark
- image / instance / QA / editing 層還需要下一階段擴展
- logo timeline 與 product ontology 未來仍可再收斂

## 13. 下一步建議

下一階段最值得做的事情是：

1. 把 `timeline_events` 與 `product_lines` 的粒度再收斂
2. 繼續優化 `logo_variant` 在不同品牌頁型上的抽取品質
3. 往 `image_asset` 與 `logo_instance` 正式擴展
4. 讓 `qa_item` 與 `edit_triplet` 開始接到實際資料流程

## 14. 目前對應文件

這份整合報告主要整理自以下文件：

- `logo_schema_v1.md`
- `logo_schema_definitions_v1.md`
- `brand_data_fetcher_report.md`

若需要更細的欄位定義與實作細節，可回到上述文件查閱。
