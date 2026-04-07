# Brand Data Fetcher 進度報告

## 目的

目前這一版的目標不是做完整的大規模資料引擎，而是先把「品牌 schema 規範」落地成可執行的抓取流程。

本次重點是：

1. 讓 [`brand_data_fetcher.py`](/mnt/disk8t/Logo/brand_data_fetcher.py) 能輸出接近 [`logo_schema_v1.md`](/mnt/disk8t/Logo/logo_schema_v1.md) 的品牌核心資料。
2. 先用 Apple 做驗證。
3. 同時保留兩種抓取模式：
   - `strict`
   - `discovery`

## 目前輸出對應的 schema 範圍

目前腳本輸出的重點欄位為：

- `brand_entity`
- `logo_variants`
- `timeline_events`
- `product_lines`
- `brand_entity.source_trace`

這代表目前的 brand fetcher 已不只是輸出「品牌基本欄位」，而是已經正式覆蓋：

- 品牌本體知識
- logo 版本知識
- 歷史時間線
- 產品線結構
- 來源可追溯資訊

這一版比較偏向 `logo_schema_v1` 裡的「品牌核心知識層」，尚未擴展到：

- `image_asset`
- `logo_instance`
- `qa_item`
- `edit_triplet`

也就是說，這版適合拿來討論「品牌知識 schema 是否合理」，還不是整個 benchmark 的最終資料生產器。

對應文件也已同步更新：

- [`logo_schema_v1.md`](/mnt/disk8t/Logo/logo_schema_v1.md)
- [`logo_schema_definitions_v1.md`](/mnt/disk8t/Logo/logo_schema_definitions_v1.md)

其中 `timeline_events` 與 `product_lines` 現在已被明確列為品牌核心輸出的正式結構，而不是臨時附帶欄位。

## 目前實作方式

### strict mode

`strict` 模式使用固定可信來源：

- Wikipedia 品牌主頁
- 既定的 logo history 頁面
- Wikidata 結構化資訊

優點：

- 穩定
- 可重現
- 適合 schema 討論

缺點：

- 若資料不在固定來源上，補全能力有限

### discovery mode

`discovery` 模式加入了來源探索流程：

1. 先建立搜尋 query
2. 嘗試找候選來源
3. 做簡單 ranking
4. 選出品牌主頁來源與 logo history 來源
5. 再進入既有 schema 建構流程

目前 discovery 的設計是「保守版 agent」：

- agent 式行為主要用在 `找來源`
- 最後輸出仍然是固定 schema
- 不讓模型自由改 schema

這樣做的原因是：現階段學長更在意 schema 規範，而不是完全自由探索的爬蟲能力。

### 近期升級

根據後續討論，目前已先做第一波 workflow 升級，重點有兩個：

1. `retry / backoff`
   針對 Wikidata 與主要 HTTP 請求補上 retry 與 backoff，降低 `429`、timeout 等暫時性失敗對整體流程的影響。

2. `二級頁面 discovery`
   目前 discovery mode 已開始從官方 seed page 抽取站內高相關連結，選出部分二級頁面加入 crawl 流程，並把結果寫回 `source_trace`。

目前這一版的二級頁面探索還是基礎版，但已經能做到：

- 從官方首頁抽內部連結
- 對連結做基本 relevance ranking
- 把選中的二級頁面記錄成 `selected_secondary_urls`
- 把候選結果記錄成 `secondary_candidate_results`
- 把選中頁面的摘要、標題與 page type 記錄成 `secondary_page_summaries`

Apple 的測試結果中，目前已能看到像：

- `https://apple.com/supply-chain/`
- `https://apple.com/newsroom/`

這類官方二級頁面被納入 `source_trace`。

另外，目前也已補上一個獨立的 `Firecrawl Agent` 實驗入口：

- [`firecrawl_agent_experiment.py`](/mnt/disk8t/Logo_v1/firecrawl_agent_experiment.py)

這個腳本的定位是：

- 不改動目前 `crawl4ai + ollama` 的 baseline
- 讓後續可以用 Firecrawl Agent 做 A/B test
- 驗證新的 agent-style pipeline 是否更適合 source discovery 與 schema extraction

目前本機尚未配置 `FIRECRAWL_API_KEY`，因此這一段已完成接入與文件化，但還沒有正式跑出實驗結果。

## 工具選型與動機

目前這版抓取流程主要用了兩個工具層：

- `crawl4ai`
- `ollama`

它們不是做同一件事，而是分工合作。

### 為什麼使用 crawl4ai

`crawl4ai` 在這個專案裡主要負責：

- 抓取 Wikipedia、logo history、official site 等網頁內容
- 把頁面轉成較乾淨、可後續處理的 markdown / 結構化結果
- 支援多來源 discovery flow
- 作為後續 schema extraction 的中層工具

選它的動機是：

1. 我們需要的不只是下載 HTML，而是能穩定做「來源探索 -> 頁面抓取 -> 後續抽取」的流程。
2. 資料不一定只在固定網站上，所以 crawler 需要能支援 discovery mode，而不是只適合單頁 scraping。
3. 後面若要再往更強的 agentic crawling 演進，`crawl4ai` 本身就保留了延伸空間，例如 LLM extraction 與 adaptive crawling。

換句話說，`crawl4ai` 比較像這個 pipeline 的「抓取與頁面處理中介層」。

### 為什麼使用 ollama

`ollama` 在這個專案裡主要負責本地 LLM 推論，目前用在：

- logo history 頁面的 `logo_variants` 抽取 fallback
- 非固定版型頁面的結構化資訊整理

目前設定的 provider 是：

- `ollama/qwen2.5:7b-instruct`

選它的動機是：

1. 純 heuristic parser 很難跨品牌泛化，Apple 能跑不代表 Samsung、Nike 也能穩定跑。
2. logo history 頁常常是半結構化文章，不同網站的段落與圖片配置差很多，這種情況用 LLM 做 schema-constrained extraction 比較合理。
3. 用本地 `ollama` 而不是遠端 API，可以降低反覆測試與 prompt 調整的成本，也比較方便在 lab 環境裡快速迭代。

換句話說，`ollama` 在目前流程裡不是拿來自由生成答案，而是作為「結構化抽取器」。

### 為什麼不是全寫死，也不是全丟給 LLM

目前的設計不是：

- 全手寫 parser
- 也不是每個欄位都直接交給 LLM 自由生成

而是三層分工：

1. `schema`
   決定最後輸出的固定欄位與欄位關係。

2. `crawl4ai`
   負責找來源、抓頁面、整理可供抽取的內容。

3. `ollama / LLM extraction`
   對 heuristic 難以泛化的部分做結構化抽取，並回到固定 schema。

這樣做的動機是：

- 保留 schema 穩定性
- 提升跨品牌泛化能力
- 避免把整個輸出格式交給模型自由發揮

### 目前在 brand_data_fetcher.py 裡的實際用法

目前腳本中：

- `crawl4ai` 用來抓 Wikipedia、logo history 與 discovery candidate 頁面
- logo history extraction 支援 `--logo-parser heuristic|auto|llm`
- `auto` 模式會先試 heuristic parser
- 若 heuristic 對該品牌頁型不穩，則 fallback 到 `ollama` 的 LLM extraction

因此目前的實際流程可以概括成：

`Discovery / fixed source selection`
-> `crawl4ai page fetch`
-> `heuristic extraction or ollama LLM extraction`
-> `normalize into brand schema`

在第一波升級之後，更精確的描述可以改成：

`Discovery / seed selection`
-> `crawl4ai page fetch`
-> `secondary-page expansion`
-> `heuristic extraction or ollama LLM extraction`
-> `normalize into brand schema`

### 目前這樣做的好處

就目前 Apple、Samsung、Nike 的測試來看，這種分工已經帶來幾個好處：

- Apple 這種版型較穩的案例，可以保留 heuristic 的高可控性
- Samsung 這種 heuristic 不易泛化的案例，可以靠本地 LLM fallback 補上 `logo_variants`
- 不同品牌最後仍回到同一份 schema，而不是每家輸出不同格式

## 目前腳本介面

### strict

```bash
/mnt/disk8t/conda-envs/logo/bin/python /mnt/disk8t/Logo/brand_data_fetcher.py \
  --brand Apple \
  --wikidata-id Q312 \
  --wikipedia-title Apple_Inc. \
  --mode strict \
  --logo-parser auto \
  --data-root /mnt/disk8t/Logo/data/brands \
  --output /mnt/disk8t/Logo/apple_brand_schema_strict.json
```

### discovery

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

### logo parser mode

目前 logo 抽取另外支援：

- `--logo-parser heuristic`
- `--logo-parser auto`
- `--logo-parser llm`

建議目前討論與驗證時使用：

- `auto`

因為它最能反映目前的設計理念：

- 能先保留規則式抽取的穩定性
- 又能在需要時 fallback 到本地 LLM

## 採用的資料夾格式

目前品牌資料的本地落地格式採用：

```text
Logo/
  data/
    brands/
      apple/
        schema/
        assets/
          logo_variants/
            apple_newton_illustration_1976/
            apple_rainbow_bitten_apple_1977/
            apple_monochrome_bitten_apple_1998/
          support/
```

各層用途如下：

- `data/brands/{brand_id}/`
  每個品牌一個根目錄

- `schema/`
  放該品牌最終輸出的 schema JSON

- `assets/logo_variants/{logo_variant_id}/`
  放每個 logo 版本對應的參考圖

- `assets/support/`
  放整體歷史拼圖、總覽圖等輔助資產

這樣設計的原因是：

1. `schema` 與 `資產檔` 分開，之後比較好版本化
2. `logo_variant` 是一等公民，所以每個版本各自有目錄
3. 之後若要補 `image_asset`、`logo_instance`、`qa_item`，也能自然擴充在同一品牌根目錄下

## Apple 驗證結果

### strict mode 輸出檔

[`apple_brand_schema_strict.json`](/mnt/disk8t/Logo/apple_brand_schema_strict.json)

目前 Apple 的 strict mode 已成功輸出：

- `canonical_name = Apple Inc.`
- `founding.year = 1976`
- `founders = Steve Jobs / Steve Wozniak / Ronald Wayne`
- `headquarters = Cupertino`
- `product_categories = Mac / iPhone / iPad / Other products / Services`
- `logo_variants = 3`
- `timeline_events = 11`

其中 logo 版本目前抓到：

1. `Newton illustration`
2. `Rainbow bitten apple`
3. `Monochrome bitten apple`

### discovery mode 輸出檔

[`apple_brand_schema_discovery.json`](/mnt/disk8t/Logo/apple_brand_schema_discovery.json)

目前 discovery mode 已成功輸出與 strict 相同的品牌 schema，並額外在 `source_trace` 記錄：

- `mode = discovery`
- `search_queries`
- `candidate_results`
- `selected_wikipedia_url`
- `selected_logo_history_url`
- `source_urls`

目前 Apple 的 discovery `source_trace` 大意如下：

- 選中的 Wikipedia 來源：
  `https://en.wikipedia.org/wiki/Apple_Inc.`
- 選中的 logo history 來源：
  `https://1000logos.net/apple-logo/`
- 搜尋 query：
  - `Apple company history founding headquarters`
  - `Apple official company history about`
  - `Apple logo history evolution branding`
  - `Apple old new logo history`

## 目前確認可行的設計判斷

### 1. schema-first 是對的

目前這版證明了一件事：先把 schema 定清楚，再去做抓取，比先做自由 agent 再回頭整理資料更穩。

因為最後真正要交付的是：

- 欄位定義
- 欄位邏輯
- 欄位之間的關係

而不是單次 Apple 抓得多漂亮。

### 2. discovery 應該存在，但不應完全主導輸出

目前資料確實分散在不同網站，所以之後一定需要某種 agent / discovery 機制。

但目前最合理的做法不是：

- 讓 agent 自由決定 schema

而是：

- 讓 agent 幫忙找來源
- 最後還是回到固定 schema 輸出

也就是：

`Agent for source discovery`  
`Schema for final output`

### 3. crawl4ai 很適合當資料探索與抓取中層

目前已經證明 `crawl4ai` 很適合負責：

- 爬取指定頁面
- 保留 clean markdown
- 支援後續多頁擴張
- 後續可進一步接 `AdaptiveCrawler` / `LLMExtractionStrategy`

所以它適合作為：

- `來源探索 -> 頁面抓取 -> 後處理抽取`

這個流程中的核心工具層。

## 已知限制

### 1. discovery 還是保守版

現在的 discovery 不是完整自主研究 agent。

目前它能做的是：

- 搜尋 query 構造
- 候選來源 seed + ranking
- 選擇品牌主頁與 logo history 頁

但還沒有做到：

- 多輪探索
- 自動補齊缺欄位再追查新來源
- 欄位層級的 cross-source 驗證

### 2. 部分欄位仍然偏粗

例如：

- `founding.location_text` 目前可能仍為 `null`
- `product_lines` 還是 Wikipedia 章節層級，不是完整產品 ontology
- `headquarters.location_text` 目前只到 `Cupertino`

這些都可以後續逐步補。

### 3. 候選來源排名規則還很簡單

目前 scoring 是 heuristic-based，還不是完整的 relevance 模型。

也就是說目前 discovery 比較像：

- `seed candidate + domain bias + keyword scoring`

而不是：

- `真正理解欄位缺口後動態補資料`

## 已做的穩定性修正

本次已經處理過幾個實際卡點：

- DuckDuckGo 跳轉 URL 正規化
- crawl timeout
- 避免官方網站直接拖慢整體 crawl
- strict / discovery 分流
- source trace 回寫輸出 JSON
- Wikipedia 結構調整後的章節抽取修正
- Apple logo 1998 後版本名稱修正為 monochrome

## 建議下一步

如果目標仍然是「先把 schema 給學長看」，我建議接下來按這個順序走：

1. 先確認 [`logo_schema_v1.md`](/mnt/disk8t/Logo/logo_schema_v1.md) 裡 `brand_entity / logo_variant / timeline_events` 的欄位是否要再收斂。
2. 再決定 `brand_data_fetcher.py` 的輸出要不要直接完全對齊 `logo_schema_v1`。
3. 等 schema 定穩後，再擴充 discovery mode：
   - 缺欄位驅動的來源補查
   - 多來源交叉驗證
   - 官方站 / Wikipedia / logo history site 的來源權重

## 建議評估重點

你現在最值得仔細看的地方，我建議是這 4 件事：

1. `brand_entity` 的歷史欄位是否夠回答學長提到的成立、創辦人、成長與產品演進。
2. `logo_variants` 是否已經足夠支援 logo timeline。
3. `timeline_events` 的粒度是否適合之後做視覺化歷史導覽。
4. `source_trace` 的設計是否足夠支援之後的可追溯性與人工審核。

## 相關檔案

- Schema 草案：
  [`logo_schema_v1.md`](/mnt/disk8t/Logo/logo_schema_v1.md)
- 抓取腳本：
  [`brand_data_fetcher.py`](/mnt/disk8t/Logo/brand_data_fetcher.py)
- Apple strict 結果：
  [`apple_brand_schema_strict.json`](/mnt/disk8t/Logo/apple_brand_schema_strict.json)
- Apple discovery 結果：
  [`apple_brand_schema_discovery.json`](/mnt/disk8t/Logo/apple_brand_schema_discovery.json)

## 小型 Demo

目前已經用 Apple strict schema 做出一個本地可打開的互動式 demo：

- Demo 入口：
  [`index.html`](/mnt/disk8t/Logo/data/brands/apple/demo/index.html)
- Demo 產生器：
  [`build_brand_demo.py`](/mnt/disk8t/Logo/demo/build_brand_demo.py)

這個 demo 目前會呈現：

- 品牌總覽卡
- 歷史時間軸
- Logo 演進帶
- 來源與產品線

它讀取的資料來源仍然是：

- [`brand_schema_strict.json`](/mnt/disk8t/Logo/data/brands/apple/schema/brand_schema_strict.json)

目前用途比較適合：

- 評估 schema 是否足夠支撐視覺化
- 快速展示品牌歷史導覽的雛形

還不算正式產品版，因為：

- 文案仍然偏資料抽取結果，還沒做展示文案精修
- logo 圖與 variant 的對應目前仍是 heuristic mapping
