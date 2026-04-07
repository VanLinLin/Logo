# Logo 專案說明

## 專案定位

`Logo_v1` 是目前依照學長回饋持續升級中的版本。

它的目標不是只做 logo 圖蒐集，而是建立一套以 `company / brand` 為基本單位的品牌知識資料 workflow，讓品牌歷史、logo 演進、產品線與來源追蹤都能被結構化整理，並逐步往多模態與 agent-based discovery 擴展。

## 專案目前重點

目前 `Logo_v1` 的主軸，已經不是單純的產品圖抓取，而是先把「品牌核心知識 schema」與「可執行的品牌資料 workflow」建立起來。

目前優先處理的是：

1. 定義品牌資料的 schema
2. 驗證品牌歷史與 logo 演進能否被結構化抽取
3. 用多家公司測試流程是否可重用
4. 用簡單 demo 驗證目前 schema 是否足以支撐視覺化品牌歷史導覽

目前已驗證的品牌包含：

- Apple
- Samsung
- Nike

## 目前已完成與尚未完成

### 目前已完成

- 已定義並實作 `brand-core schema`
- 已支援 `strict / discovery` 兩種抓取模式
- 已可輸出 `brand_entity`、`logo_variants`、`timeline_events`、`product_lines`、`source_trace`
- 已可下載 logo 參考圖並生成簡易 demo
- 已用 Apple、Samsung、Nike 驗證流程可重用
- 已補上 retry / backoff / cache fallback
- 已有二級頁面 discovery 基礎版與 `secondary_page_summaries`
- 已加入 `Firecrawl` 實驗入口與候選 pipeline 評估方向

### 目前尚未完成

- 目前 discovery 還不是完整的 schema-guided agent discovery
- 多模態來源仍未正式接入品牌資料流程
- 非白名單與多語言來源仍未完整展開
- `image_asset`、`logo_instance`、`qa_item`、`edit_triplet` 還沒有正式接上資料生產流程
- `Firecrawl self-host` 尚未完成本機端到端驗證
- 新舊 pipeline 還未做正式 A/B 測試

## 目前的 schema 範圍

目前 brand-core schema 已正式涵蓋以下結構：

- `brand_entity`
- `logo_variants`
- `timeline_events`
- `product_lines`
- `source_trace`

其中：

- `brand_entity`：品牌本體知識，例如成立資訊、創辦人、總部、產業、歷史摘要
- `logo_variants`：logo 歷史版本、期間、視覺描述、參考資產
- `timeline_events`：品牌歷史事件與 logo change 事件
- `product_lines`：主要產品線或服務線
- `source_trace`：來源、抓取模式、候選來源與本地路徑等追蹤資訊

完整 benchmark 的下一階段還會往這些結構擴展：

- `image_asset`
- `logo_instance`
- `qa_item`
- `edit_triplet`

## 目前採用的 workflow

這一段是目前專案的主要 workflow 細節。

### Workflow 總覽

目前流程可以簡化成：

`brand seed input`
-> `strict / discovery source selection`
-> `crawl4ai page fetch`
-> `heuristic extraction or local LLM extraction`
-> `normalize into schema`
-> `download logo reference assets`
-> `build brand demo`

### 目前輸入與輸出

| 階段 | 輸入 | 主要處理 | 輸出 |
|---|---|---|---|
| Seed | `brand`, `wikidata_id`, `wikipedia_title` | 指定品牌與主入口 | 品牌任務設定 |
| Source selection | `strict` 或 `discovery` | 選固定來源或做候選探索 | 來源 URL 集合 |
| Fetch | 候選 URL | `crawl4ai` 抓頁面與文字內容 | HTML / markdown / metadata |
| Extraction | 頁面內容 | heuristic 或 `ollama` fallback | 中介 facts / logo variants |
| Normalize | facts + assets | 回填固定 schema | `brand_schema_*.json` |
| Demo | brand schema | 產生互動式頁面 | `demo/index.html` |

### Step 1. 輸入品牌 seed

目前抓取流程以公司 / 品牌為單位開始，通常會提供：

- `brand`
- `wikidata_id`
- `wikipedia_title`

例如 Apple：

- `brand = Apple`
- `wikidata_id = Q312`
- `wikipedia_title = Apple_Inc.`

### Step 2. 選擇來源模式

目前支援兩種模式：

#### `strict`

只使用固定可信來源：

- Wikipedia
- Wikidata
- 已知 logo history 頁

適合：

- schema 討論
- 穩定重跑
- 可重現驗證

#### `discovery`

會先做候選來源探索，再選出品牌主頁與 logo history 頁。

適合：

- 測試流程泛化
- 當資料不一定完整存在於固定網站時做補充

### 目前的 discovery mode 實際做到什麼

這裡特別說明目前的 `discovery`，避免和理想中的 agent discovery 混淆。

目前實際做到的是：

- 由品牌 seed 產生少量候選來源
- 選出較可信的 Wikipedia / official site / logo history 頁
- 從 official site 擴展少量二級頁面
- 把選到的頁面抓下來，再依 schema 回填欄位

目前還沒做到的是：

- 依照「缺哪些 schema 欄位」動態生成搜尋策略
- 對每個欄位主動找不同來源補全
- 多輪 agent 式追查與跨來源驗證
- 對網路上分散資訊做 evidence-aware field filling

因此目前的 `discovery` 比較接近：

`候選來源探索 + 固定主來源抽取`

而不是完整的：

`schema-guided agent discovery`

### 理想中的 discovery mode

未來希望升級成的 discovery mode 會更接近：

`brand`
-> `schema gap planning`
-> `candidate query generation`
-> `multi-source retrieval`
-> `field-level evidence collection`
-> `schema-guided filling`

也就是：

- 先看 schema 哪些欄位還缺
- 再依欄位生成 query
- 從多來源找證據
- 最後再回填到固定 schema

### Step 3. 用 crawl4ai 抓頁面

`crawl4ai` 目前負責：

- 抓取 Wikipedia、logo history、official site 等頁面
- 產生可後續處理的內容
- 支援 discovery flow
- 支援目前的二級頁面基礎探索
- 提供本地可控的抓取層

它在目前專案中的角色是：

`來源探索與頁面抓取中介層`

### Step 4. 抽取品牌與 logo 結構

目前 logo history 抽取支援三種模式：

- `--logo-parser heuristic`
- `--logo-parser auto`
- `--logo-parser llm`

建議目前使用：

- `--logo-parser auto`

因為它會：

1. 先試 heuristic parser
2. 若頁型不穩，再 fallback 到本地 LLM

### Step 5. 用本地 ollama 做 fallback extraction

目前本地 LLM 是透過 `ollama` 使用，主要用在：

- logo history 頁面的 `logo_variants` 抽取 fallback
- 非固定版型頁面的結構化資訊整理

目前預設 provider 為：

- `ollama/qwen2.5:7b-instruct`

它在目前專案中的角色是：

`結構化抽取器`

不是直接自由生成最終答案，而是回到固定 schema。

### Step 6. 正規化成 brand schema

目前輸出會被整理成統一格式，主要包含：

- `brand_entity`
- `logo_variants`
- `timeline_events`
- `product_lines`
- `source_trace`

這一步的目的是：

- 不讓每個品牌輸出不同格式
- 保持 schema 穩定
- 方便後續 demo、擴展與人工 review

### Step 6.5. 保留來源追蹤與二級頁摘要

目前 `source_trace` 不只保留原始來源，也會逐步納入：

- `selected_secondary_urls`
- `secondary_candidate_results`
- `secondary_page_summaries`
- 後續預計新增：
  - `page_depth`
  - `parent_url`
  - `selection_reason`
  - `source_language`
  - `source_modality`

### Step 7. 下載 logo 參考資產

目前會把 logo history 頁中的參考圖下載到品牌目錄中，供：

- schema asset 欄位回填
- demo 顯示
- 後續人工檢查

### Step 8. 生成 demo

目前每個品牌可以生成一個簡單的互動式歷史導覽 demo，包含：

- 品牌總覽
- 歷史時間軸
- logo 演進帶
- 來源與產品線

## 為什麼這樣設計

目前 workflow 的核心理念是：

`Schema first`
`Source traceable`
`LLM only where needed`

原因如下：

1. 先定 schema，才能穩定評估資料是否真的對齊學長要的方向。
2. 資料來源分散，所以一定需要 discovery 與多來源抓取。
3. 純 heuristic parser 不容易泛化，但也不想把輸出完全交給 LLM 自由決定。
4. 因此目前採用的是：

`schema`
-> `crawl4ai`
-> `heuristic / ollama fallback`

這樣能同時兼顧：

- 穩定性
- 泛化能力
- 可追溯性
- 後續擴充性

## 目前 workflow 與學長期待的對應關係

| 學長提出的方向 | `Logo_v1` 目前狀態 | 下一步 |
|---|---|---|
| 多模態爬蟲 | 尚未正式接入 | 先做 PDF / 文件型來源，再擴到圖片與影片 |
| 從二級頁面找更多資訊 | 已有基礎版 discovery 與 secondary summaries | 進一步做欄位補全與遞迴探索 |
| 評估更好的 pipeline / agent | 已保留 `crawl4ai + ollama` baseline，並加入 Firecrawl 實驗入口 | 做正式 A/B test |
| 白名單外與多語言來源 | 尚未完整展開 | 擴 query、加 source trust 與 language 標記 |

## 其他可行方案與目前取捨

這裡整理目前有考慮過的其他 workflow 方案，以及為什麼暫時不作為主方案。

### 方案 A：全 heuristic parser

做法：

- 全部靠手寫規則解析 Wikipedia、logo history 與品牌頁面

優點：

- 可控
- 可重現
- 成本低

缺點：

- 很難跨網站、跨品牌泛化
- 頁面版型一變就容易失效

目前不作為主方案的原因：

- Samsung 這類案例已經顯示單靠 heuristic 不夠穩

### 方案 B：全 LLM extraction

做法：

- 頁面抓下來後，所有欄位都直接交給 LLM 抽取

優點：

- 泛化能力通常較好
- 對半結構化頁面較有彈性

缺點：

- 較不穩定
- 較難控制欄位一致性
- 成本與除錯難度較高

目前不作為主方案的原因：

- 現階段重點是 schema 討論，不希望把格式控制權交給模型

### 方案 C：固定網站知識庫版

做法：

- 只依賴 Wikidata / Wikipedia / official site

優點：

- 來源可信度高
- 流程簡單

缺點：

- 不保證所有品牌與所有欄位都有資料
- logo 歷史資訊常常不足

目前不作為唯一方案的原因：

- 資料分散是既有事實，未來一定需要 discovery 補全

### 方案 D：完整 agentic research crawler

做法：

- 讓 agent 多輪探索、動態追查缺欄位、跨來源驗證

優點：

- 最有潛力補齊缺資料
- 長期來看最強

缺點：

- 系統複雜度高
- 驗證與除錯成本高
- 目前還太早，容易在 schema 未穩前過度擴張

目前不作為主方案的原因：

- 目前階段需要先把 brand-core schema 骨架站穩

### 方案 E：Firecrawl 作為 discovery / crawl layer

做法：

- 用 `Firecrawl` 做 `search / crawl / scrape / agent`
- 抓回來的內容仍然交由目前的 schema pipeline 正規化

優點：

- 對 JS-heavy 網站更友善
- 更適合做多層頁面探索
- 比較容易擴到白名單外來源
- 也能支援文件型來源解析

缺點：

- self-host 與本地模型整合仍需額外驗證
- 若直接使用其 extract/agent 生成最終 schema，可控性會下降
- 目前仍是候選方案，不是穩定主線

目前不直接取代主方案的原因：

- 目前 `crawl4ai + ollama` 已經是可用 baseline
- 更合理的做法是先把 `Firecrawl` 當 discovery 對照組，而不是全面替換

## `crawl4ai + ollama` 與 Firecrawl 的分工判斷

| 項目 | `crawl4ai + ollama` | `Firecrawl` |
|---|---|---|
| 定位 | 本地可控 baseline | 候選 discovery / crawling layer |
| 強項 | schema 可控、本地模型整合較直接 | search、deep crawl、JS-heavy 網站、document parsing |
| 弱項 | 跨網站 discovery 能力還在補 | 若直接接最終 extraction，可控性較低 |
| 最適合負責 | schema extraction / normalization | source discovery / multi-page crawl |

目前判斷：

- `crawl4ai + ollama` 繼續作為 v1 baseline
- `Firecrawl` 優先拿來補 discovery、二級頁面與文件來源探索

## 目前資料夾與輸出

### 主要文件

- [`logo_schema_v1.md`](/mnt/disk8t/Logo_v1/logo_schema_v1.md)
- [`logo_schema_definitions_v1.md`](/mnt/disk8t/Logo_v1/logo_schema_definitions_v1.md)
- [`brand_data_fetcher_report.md`](/mnt/disk8t/Logo_v1/brand_data_fetcher_report.md)
- [`logo_project_report_integrated.md`](/mnt/disk8t/Logo_v1/logo_project_report_integrated.md)

### 核心程式

- [`brand_data_fetcher.py`](/mnt/disk8t/Logo_v1/brand_data_fetcher.py)
- [`demo/build_brand_demo.py`](/mnt/disk8t/Logo_v1/demo/build_brand_demo.py)
- [`firecrawl_agent_experiment.py`](/mnt/disk8t/Logo_v1/firecrawl_agent_experiment.py)

### 參考文件

- [`reference/logo_acvlab_recruit.pdf`](/mnt/disk8t/Logo_v1/reference/logo_acvlab_recruit.pdf)
- [`reference/logo数据集建设方案.docx`](/mnt/disk8t/Logo_v1/reference/logo数据集建设方案.docx)

### 品牌輸出

- Apple
  - [`apple/schema/brand_schema_strict.json`](/mnt/disk8t/Logo_v1/data/brands/apple/schema/brand_schema_strict.json)
  - [`apple/schema/brand_schema_discovery.json`](/mnt/disk8t/Logo_v1/data/brands/apple/schema/brand_schema_discovery.json)
  - [`apple/demo/index.html`](/mnt/disk8t/Logo_v1/data/brands/apple/demo/index.html)
- Samsung
  - [`samsung/schema/brand_schema_discovery.json`](/mnt/disk8t/Logo_v1/data/brands/samsung/schema/brand_schema_discovery.json)
  - [`samsung/demo/index.html`](/mnt/disk8t/Logo_v1/data/brands/samsung/demo/index.html)
- Nike
  - [`nike/schema/brand_schema_discovery.json`](/mnt/disk8t/Logo_v1/data/brands/nike/schema/brand_schema_discovery.json)
  - [`nike/demo/index.html`](/mnt/disk8t/Logo_v1/data/brands/nike/demo/index.html)

### 品牌 demo 入口

- [`data/brands/index.html`](/mnt/disk8t/Logo_v1/data/brands/index.html)

## 常用指令

### 0. 語法檢查

```bash
python -m py_compile /mnt/disk8t/Logo_v1/brand_data_fetcher.py \
  /mnt/disk8t/Logo_v1/demo/build_brand_demo.py \
  /mnt/disk8t/Logo_v1/firecrawl_agent_experiment.py
```

### 1. 跑 Apple strict

```bash
/mnt/disk8t/conda-envs/logo/bin/python /mnt/disk8t/Logo_v1/brand_data_fetcher.py \
  --brand Apple \
  --wikidata-id Q312 \
  --wikipedia-title Apple_Inc. \
  --mode strict \
  --logo-parser auto \
  --data-root /mnt/disk8t/Logo_v1/data/brands \
  --output /mnt/disk8t/Logo_v1/apple_brand_schema_strict.json
```

### 2. 跑 Apple discovery

```bash
/mnt/disk8t/conda-envs/logo/bin/python /mnt/disk8t/Logo_v1/brand_data_fetcher.py \
  --brand Apple \
  --wikidata-id Q312 \
  --wikipedia-title Apple_Inc. \
  --mode discovery \
  --logo-parser auto \
  --data-root /mnt/disk8t/Logo_v1/data/brands \
  --output /mnt/disk8t/Logo_v1/apple_brand_schema_discovery.json
```

### 3. 跑 Samsung discovery

```bash
/mnt/disk8t/conda-envs/logo/bin/python /mnt/disk8t/Logo_v1/brand_data_fetcher.py \
  --brand Samsung \
  --wikidata-id Q20716 \
  --wikipedia-title Samsung \
  --mode discovery \
  --logo-parser auto \
  --data-root /mnt/disk8t/Logo_v1/data/brands \
  --output /mnt/disk8t/Logo_v1/samsung_brand_schema_discovery.json
```

### 4. 跑 Nike discovery

```bash
/mnt/disk8t/conda-envs/logo/bin/python /mnt/disk8t/Logo_v1/brand_data_fetcher.py \
  --brand Nike \
  --wikidata-id Q483915 \
  --wikipedia-title Nike,_Inc. \
  --mode discovery \
  --logo-parser auto \
  --data-root /mnt/disk8t/Logo_v1/data/brands \
  --output /mnt/disk8t/Logo_v1/nike_brand_schema_discovery.json
```

### 5. 開品牌 demo 入口

```bash
cd /mnt/disk8t/Logo_v1/data/brands
python -m http.server 8000
```

然後打開：

```text
http://127.0.0.1:8000/index.html
```

### 6. 試跑 Firecrawl Agent 實驗

這個腳本是用來評估新的 agent-style pipeline，不會直接取代目前的 `crawl4ai + ollama` baseline。

前提：

- 需要設定 `FIRECRAWL_API_KEY`

```bash
export FIRECRAWL_API_KEY=fc-xxxx
python /mnt/disk8t/Logo_v1/firecrawl_agent_experiment.py \
  --prompt "Find the official historical logo variants, founding details, and major milestones for Apple Inc." \
  --url "https://www.apple.com/" \
  --url "https://en.wikipedia.org/wiki/Apple_Inc." \
  --output /tmp/firecrawl_apple_agent.json
```

這份腳本的用途是：

- 驗證 Firecrawl Agent 是否比目前 baseline 更適合 discovery
- 測試 agent 在多來源搜尋與 schema extraction 上的能力
- 作為後續 A/B test 的實驗入口

## 目前限制

目前還有幾個明確限制：

1. 這一版完成的是 brand-core 層，還不是完整 benchmark。
2. `timeline_events` 的粒度仍可再收斂。
3. `product_lines` 目前還比較接近品牌摘要層，不是完整產品 ontology。
4. `image_asset`、`logo_instance`、`qa_item`、`edit_triplet` 尚未接入正式資料流程。
5. 目前 workflow 仍以 HTML / 單頁文字內容為主，尚未正式支援圖片、影片、PDF、PPTX 等多模態來源。
6. 目前 discovery 主要還是以一級頁面為主，尚未形成穩定的二級頁面遞迴探索策略。
7. 目前 pipeline 仍以 `crawl4ai + ollama` 作為 v1 baseline，尚未和 2026 年更新的 agent pipeline 做正式比較。
8. 目前來源仍偏向白名單與英文主頁，尚未完整擴展到多語言與非白名單來源。
9. `Firecrawl Agent` 已加入實驗入口，但目前尚未在本機完成正式測試，因為還沒有配置 `FIRECRAWL_API_KEY`。
10. `Firecrawl self-host` 與本地 `ollama` 的整合仍待環境與流程驗證。

## 根據討論的升級規劃

以下規劃是根據目前 workflow 的限制，以及學長回饋的四個方向整理出的 v1 升級 roadmap。

### 升級方向 1：多模態品牌知識抓取

目標：

- 不只從 HTML 網頁抓品牌知識
- 也能從圖片、影片、PDF、PPTX 等來源抽取品牌相關資訊

目前規劃：

1. `圖片`
   導入 OCR / VLM，抽圖中的品牌名稱、logo、品牌故事圖卡、圖說資訊。
2. `影片`
   先做字幕 / ASR，再配合 keyframe 抽品牌出現、口播知識與視覺線索。
3. `文件`
   先支援 PDF，後續擴到 PPTX；抽取文字、頁面結構、圖片與圖表中的品牌知識。

預期輸出：

- `source_trace` 會新增 media type 與 extraction route
- 後續可接到 `image_asset`、`qa_item` 與多模態 brand knowledge

### 升級方向 2：從二級頁面找到更多資訊

目標：

- 不再只停留在給定的一級頁面
- 能從品牌 about / history / heritage / newsroom / support / subpage 中補齊欄位

目前規劃：

1. 由 seed page 出發，抽取站內連結
2. 針對二級頁面做 relevance ranking
3. 對高分頁面做遞迴抓取與欄位補全
4. 在 `source_trace` 中保留 page depth、parent page、selection reason

優先要補的欄位：

- `founding.location_text`
- `history.key_milestones`
- `product_lines`
- `ownership`
- `logo_variants` 的補充敘述

### 升級方向 3：評估更好的 pipeline / agent

目標：

- 不把 `crawl4ai + ollama` 當成唯一方案
- 把它視為 v1 baseline，並與新的 pipeline / agent 做比較

目前規劃：

1. 保留 `crawl4ai + ollama` 當 baseline
2. 補做 2026 年較新的 agent / extraction pipeline 調研
3. 至少選 1 到 2 個候選方案做 A/B 測試

比較維度：

- 欄位補全率
- schema 一致性
- 二級頁面探索能力
- 多語言來源支援
- 成本、速度與可重現性

目前會優先關注：

- 是否有比現有 `crawl4ai + ollama` 更適合 discovery 與 schema extraction 的 agent framework
- 是否需要改成更強的 browser agent 或 retrieval agent

### 升級方向 4：白名單以外與多語言來源

目標：

- 來源不只限於固定白名單網站
- 逐步納入英文以外的來源

目前規劃：

1. query 擴展成多語言版本
2. 納入品牌母語與地區語言來源
3. 加入來源可信度與語言標記
4. 對不同語言頁面統一回到同一份 schema

預期效益：

- 補齊小品牌或區域品牌的資料缺口
- 提高 logo history 與品牌成長資訊的完整性

## 分階段 roadmap

### Phase 1：穩定目前 v1 baseline

重點：

- 補強 retry / backoff / cache fallback
- 穩定 `logo_variants` 抽取
- 明確記錄 `crawl4ai + ollama` 的欄位覆蓋情況

### Phase 2：二級頁面 discovery

重點：

- 從單頁擴到站內多頁
- 建立 page ranking 與 page-depth trace
- 驗證二級頁面是否能有效補齊 brand schema

### Phase 3：多模態來源

重點：

- 先做 PDF
- 再做圖片 OCR / VLM
- 最後做影片字幕與 keyframe

### Phase 4：新 agent / pipeline 比較

重點：

- 把 `crawl4ai + ollama` 當 baseline
- 選新的 pipeline 或 agent 做對照
- 以 schema completeness 與可控性作為主要評估基準

### Phase 5：多語言與非白名單來源

重點：

- 擴到英文以外的來源
- 建立 multilingual discovery 與 source trust ranking
- 驗證是否能顯著提升欄位補全率

## 下一步

下一步最自然的事情是：

1. 先把 `crawl4ai + ollama` 的 v1 baseline 稳定下來
2. 補上二級頁面 discovery 的 workflow
3. 先做 PDF / 文件型來源的多模態試驗
4. 整理 2026 年可比較的 agent / pipeline 候選
5. 開始設計多語言來源策略與評估方式

## 建議閱讀順序

如果是第一次看這個專案，建議依序閱讀：

1. 先看本 README，理解 workflow 與升級規劃
2. 再看 [`logo_schema_v1.md`](/mnt/disk8t/Logo_v1/logo_schema_v1.md)
3. 接著看 [`logo_schema_definitions_v1.md`](/mnt/disk8t/Logo_v1/logo_schema_definitions_v1.md)
4. 想看目前驗證結果時，再看 [`brand_data_fetcher_report.md`](/mnt/disk8t/Logo_v1/brand_data_fetcher_report.md)
5. 想直接看輸出效果時，再打開 [`data/brands/index.html`](/mnt/disk8t/Logo_v1/data/brands/index.html)
