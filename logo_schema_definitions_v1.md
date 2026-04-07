# Logo Schema Definitions v1

## 這份文件的用途

這份文件是 [`logo_schema_v1.md`](/mnt/disk8t/Logo/logo_schema_v1.md) 的補充版，目的不是再提一次整體設計理念，而是把：

- 每個 schema 實體在資料集中的角色
- 每個實體的核心欄位定義
- 與 proposal 任務的對應關係
- 目前已實作到哪裡、還缺哪裡

整理成一份可以直接討論的定義文件。

## 先講結論

如果你現在要回答學長：

「我們目前設計的 schema 是不是你想要的東西？」

我會給的判斷是：

**方向是對的，而且已經抓到核心。**

原因是目前 schema 已經明確把：

- `品牌知識`
- `logo 版本`
- `影像資產`
- `logo instance`
- `QA`
- `editing`

拆成不同層次，而不是只做單純的 logo detection dataset。

這和 proposal 裡強調的方向一致：

- `Brand Ontology / Brand KG`
- `fine-grained logo variant recognition`
- `world knowledge QA`
- `presence reasoning / risk understanding`
- `editing / decomposition / composition`

但如果要更精確地說：

**現在的 schema 設計已經是學長想要的「骨架」；目前已實作的抓取流程，則只完成了骨架中的第一部分。**

也就是：

- schema 設計本身：大方向正確
- 現有品牌抓取輸出：已覆蓋 `brand_entity + logo_variant + timeline_events + product_lines + source_trace`
- 完整 benchmark schema：還需要後續擴充 `image / instance / QA / edit` 層

## 與 proposal 的對應判斷

### 已經明確對上的部分

1. `品牌歷史` 被放到核心層  
   這正對應學長提到的：
   - 成立時間
   - 創辦人
   - 成立地
   - 公司成長經歷
   - 產品發展經歷

2. `logo_variant` 獨立成表  
   這正對應 proposal 裡的：
   - 舊版 / 新版 / 黑白版 / icon-only 版
   - fine-grained recognition
   - variant timeline reasoning

3. `qa_item` 與 `edit_triplet` 被預留成獨立實體  
   這正對應 proposal 的：
   - Logo World Knowledge QA
   - Logo Presence Reasoning / Risk Understanding
   - Logo Editing / Decomposition / Composition

4. `semantic_role`、`risk labels`、`review status` 有 controlled vocabulary  
   這正對應 proposal 的：
   - sponsorship / advertisement / counterfeit / parody
   - 商用風險 / 侵權風險 / 合規風險

### 目前仍屬於「概念完整，但尚未完全落地」的部分

1. `image_asset`
   目前 schema 草案裡有，但現有 Apple pipeline 還沒有開始真正大量生成這層。

2. `logo_instance`
   Proposal 很重視 grounding、polygon、mask、multi-instance，這一層目前在 schema 裡有，但現有 Apple demo 還沒接上。

3. `qa_item`
   已經有結構草案，但還沒有對應的 question generation / evidence generation pipeline。

4. `edit_triplet`
   已經有 schema 位置，但還沒有真正的合成資料生產流程。

## Schema 實體定義

## 1. `brand_entity`

### 角色

描述品牌或組織本身的穩定知識，是整份資料集的知識核心。

### 用途

- 回答品牌是誰
- 回答品牌何時成立、在哪成立、由誰創立
- 回答品牌屬於什麼產業、主要產品是什麼
- 作為 QA 與推理任務的知識來源

### 核心欄位

- `brand_id`
  內部唯一識別碼，所有其他實體都用它連回品牌。

- `canonical_name`
  品牌正式名稱，例如 `Apple Inc.`。

- `display_name`
  對外展示名稱，例如 `Apple`。

- `aliases`
  歷史名稱、常見別名、不同語言名稱。

- `founding`
  品牌成立資訊，至少應包含：
  - `year`
  - `location_text`
  - `founders`

- `headquarters`
  總部位置。

- `ownership`
  母公司、子品牌、子公司等結構。

- `business_profile`
  品牌屬於哪些產業、主要產品服務、目標市場。

- `history`
  品牌歷史摘要與重要里程碑，是歷史導覽最重要的內容來源。

- `brand_identity`
  官方網站、官方色、標語等品牌識別資訊。

- `commercial_relations`
  贊助、聯名、競品等商業關係。

- `risk_profile`
  品牌安全、敏感領域、商用風險等資訊。

- `source_trace`
  所有知識來源與抓取痕跡，支援可追溯性。

- `review`
  資料品質與人工審核狀態。

### 對應 proposal 任務

- T2 Recognition & Attribution
- T3 World Knowledge QA
- T4 Presence Reasoning / Risk Understanding

### 目前落地狀態

已在 [`apple_brand_schema_strict.json`](/mnt/disk8t/Logo/apple_brand_schema_strict.json) 中實際輸出，並且會與 `timeline_events`、`product_lines` 一起形成品牌核心知識包。

## 2. `logo_variant`

### 角色

描述同一品牌在不同時期、不同樣式、不同用途下的 logo 版本。

### 用途

- 區分舊版 / 新版 / 黑白版 / icon-only
- 支援 logo timeline
- 支援 variant recognition
- 支援「這個 logo 大概屬於哪個時期」這類 QA

### 核心欄位

- `logo_variant_id`
  版本唯一識別碼。

- `brand_id`
  所屬品牌。

- `variant_name`
  人類可讀版本名稱。

- `variant_type`
  例如 `official_primary`、`holiday_variant`、`monochrome_variant`。

- `period`
  版本起訖時間與是否現行版本。

- `visual_definition`
  定義視覺形態，例如：
  - `mark_type`
  - `has_text`
  - `icon_only`
  - `monochrome`
  - `primary_colors`
  - `shape_keywords`

- `semantics`
  該版本的敘述、使用情境、設計備註。

- `assets`
  參考圖 URL 與本地圖檔位置。

- `relations`
  前一版與下一版關係，便於建 logo 演進鏈。

- `review`
  版本資料的審核狀態。

### 對應 proposal 任務

- T2 Recognition & Attribution
- T3 World Knowledge QA

### 目前落地狀態

已在 Apple、Samsung、Nike 的 brand schema 中實際輸出，並已下載部分參考圖到本地。

## 3. `image_asset`

### 角色

描述一張原始圖片或輸入影像，是所有 grounding / detection / recognition 任務的影像根節點。

### 用途

- 保存來源網址、平台、場景類型、影像品質
- 對接 train / val / test split
- 讓多個 `logo_instance` 掛在同一張圖上

### 核心欄位

- `image_id`
  影像唯一識別碼。

- `source_type`
  真實、合成或混合。

- `page_url`
  圖片所屬頁面。

- `image_url`
  原始圖片網址。

- `local_path`
  本地快取路徑。

- `width` / `height`
  圖片尺寸。

- `scene_bucket`
  場景粗分類，例如：
  - `product_photo`
  - `sports_broadcast`
  - `street_photo`
  - `ui_screenshot`

- `scene_tags`
  更細的場景標籤。

- `quality`
  清晰度、壓縮、可用性等品質資訊。

- `dataset_flags`
  是否多品牌、是否 hard case、是否疑似仿冒等。

- `review`
  影像審核狀態。

### 對應 proposal 任務

- T1 Grounding
- T2 Recognition
- T4 Presence Reasoning
- T5 Editing

### 目前落地狀態

目前是 schema 草案的一部分，尚未在 Apple brand fetcher 裡真正生成。

## 4. `logo_instance`

### 角色

描述某一張圖片中某一個實際出現的 logo 區域。

### 用途

- 支援 bbox / polygon / mask
- 支援同圖多 logo、多品牌
- 支援 semantic role 與 risk reasoning
- 是 detection 與 recognition 任務的核心標註單位

### 核心欄位

- `instance_id`
  單一 logo 出現位置的唯一識別碼。

- `image_id`
  所屬圖片。

- `brand_id`
  該 logo 對應品牌。

- `logo_variant_id`
  該 instance 對應的 logo 版本。

- `annotation`
  幾何標註，例如：
  - `bbox_xywh`
  - `rotated_box`
  - `polygon`
  - `mask_path`
  - `visible_ratio`
  - `occlusion_level`

- `visual_attributes`
  單次出現的視覺狀態，例如：
  - 顏色估計
  - 是否單色
  - 表面材質
  - 曲面/變形
  - 光照條件

- `semantic_role`
  這個 logo 在當前場景扮演什麼角色，例如：
  - `brand_owned`
  - `sponsorship`
  - `advertisement`
  - `background_decoration`
  - `counterfeit_suspected`

- `recognition`
  自動辨識置信度與歧義備註。

- `risk`
  商用風險、侵權風險、是否需要人工審核。

- `review`
  instance 級別的標註品質。

### 對應 proposal 任務

- T1 Grounding
- T2 Recognition & Attribution
- T4 Presence Reasoning / Risk Understanding

### 目前落地狀態

目前是 schema 草案的一部分，未在 Apple demo 中落地。

## 5. `qa_item`

### 角色

描述一組問答樣本，可掛在品牌、logo 版本、圖片或 instance 上。

### 用途

- 建立 Logo World Knowledge QA
- 建立 Recognition QA
- 建立 Presence Reasoning QA
- 支援證據對齊與 reasoning type 分析

### 核心欄位

- `qa_id`
  QA 樣本唯一 ID。

- `task_type`
  QA 屬於哪一類任務，例如：
  - `logo_grounding`
  - `recognition_attribution`
  - `world_knowledge_qa`
  - `presence_reasoning`
  - `risk_understanding`

- `image_id` / `instance_id` / `brand_id` / `logo_variant_id`
  QA 掛載對象，可依任務選擇使用。

- `question`
  問題文字。

- `answer`
  標準答案。

- `answer_type`
  回答型態，例如 `open_text`、`multiple_choice`。

- `evidence`
  回答依據，包括：
  - 視覺證據
  - 知識證據
  - 推理類型

- `difficulty`
  題目難度。

- `review`
  QA 標註品質。

### 對應 proposal 任務

- T2 Recognition & Attribution
- T3 World Knowledge QA
- T4 Presence Reasoning / Risk Understanding

### 目前落地狀態

目前是 schema 草案的一部分，尚未生成實際資料。

## 6. `edit_triplet`

### 角色

描述一筆 logo 編輯任務樣本，通常包括輸入圖、目標圖與遮罩等資訊。

### 用途

- remove
- isolate
- replace
- insert
- rebrand
- decompose / compose

### 核心欄位

- `edit_id`
  編輯樣本唯一識別碼。

- `source_type`
  真實或合成。

- `edit_type`
  編輯任務種類。

- `input_image_id`
  編輯前影像。

- `target_image_id`
  編輯後影像。

- `logo_instance_id`
  被編輯的 logo instance。

- `instruction`
  自然語言指令。

- `artifacts`
  各類輸入輸出檔案，例如：
  - input
  - target
  - mask
  - alpha
  - clean object
  - logo asset

- `render_controls`
  若為合成資料，記錄材質、曲率、光照等控制變數。

- `evaluation_targets`
  定義評估時要維持哪些視覺一致性。

- `review`
  編輯資料品質。

### 對應 proposal 任務

- T5 Editing / Decomposition / Composition

### 目前落地狀態

目前是 schema 草案的一部分，尚未在現有 pipeline 落地。

## 補充結構定義

除了 6 個主實體外，現有實作與展示流程還會用到幾個重要結構。其中 `timeline_event` 與 `product_line` 已經是目前品牌核心輸出的正式欄位；它們不一定要獨立成資料表，但需要明確定義。

## A. `timeline_event`

### 角色

描述品牌歷史或 logo 演進中的單一事件。

### 用途

- 支援歷史導覽
- 支援時間線 QA
- 連接 `brand_entity.history` 與 `logo_variant`

### 核心欄位

- `event_id`
  事件唯一 ID。

- `year`
  事件年份。

- `event_type`
  事件類型，例如：
  - `founding`
  - `growth`
  - `restructuring`
  - `turnaround`
  - `logo_change`
  - `milestone`

- `title`
  事件標題。

- `description`
  事件敘述。

- `related_logo_variant_id`
  若此事件與特定 logo 版本相關，則連到該版本。

- `source_refs`
  事件對應來源。

### 對應 proposal 任務

- T3 World Knowledge QA
- 品牌歷史導覽
- logo timeline reasoning

### 目前落地狀態

已在 Apple、Samsung、Nike schema 中作為頂層 `timeline_events` 實際輸出，屬於目前 brand-core export 的正式組成部分。

## B. `product_line`

### 角色

描述品牌的主要產品線或服務線。

### 用途

- 補充 `brand_entity.business_profile`
- 支援產品相關 QA
- 支援品牌成長與產品演進敘事

### 核心欄位

- `line_name`
  產品線名稱。

- `category`
  例如 `products` 或 `services`。

- `line_start_year`
  該產品線開始年份，可為空。

- `sub_brands`
  該產品線下的子品牌或系列。

### 對應 proposal 任務

- T3 World Knowledge QA
- 品牌成長與產品演進敘事

### 目前落地狀態

已在 Apple、Samsung、Nike schema 中作為頂層 `product_lines` 輸出，屬於目前 brand-core export 的正式組成部分。

## C. `source_trace`

### 角色

記錄資料是從哪些來源、用哪種模式、經過哪些步驟取得的。

### 用途

- 可追溯性
- 人工審核
- discovery mode 分析
- 後續資料清洗與重跑

### 核心欄位

- `wikidata_id`
- `wikipedia_title`
- `mode`
- `source_urls`
- `search_queries`
- `candidate_results`
- `brand_root`
- `schema_dir`
- `logo_variants_dir`
- `support_dir`

### 目前落地狀態

已在 `brand_entity.source_trace` 中實際使用。

## D. `review`

### 角色

所有主實體共用的品質控制結構。

### 用途

- 區分自動產生與人工驗證資料
- 作為 benchmark quality tier 的基礎欄位

### 核心欄位

- `status`
  建議值：
  - `draft`
  - `bronze`
  - `silver`
  - `gold`
  - `verified`
  - `rejected`

- `confidence`
  自動流程或人工評估對該筆資料的信心分數。

### 目前落地狀態

已在 `brand_entity` 與 `logo_variant` 中使用，未來也應延伸到其他實體。

## 建議你跟學長溝通時可以怎麼講

你可以把目前 schema 的狀態描述成：

1. 我們已經先把整份 benchmark 的結構拆成 6 個核心實體，這和 proposal 的五大任務是對齊的。
2. 目前已先用 Apple、Samsung、Nike 落地 `brand_entity + logo_variant + timeline_events + product_lines + source_trace`，用來驗證品牌知識層的 schema。
3. 下一步才會往 `image_asset + logo_instance + qa_item + edit_triplet` 擴展，完成完整 benchmark。

這樣講的好處是：

- 不會讓人誤以為你現在只是在做 Apple 品牌爬蟲
- 也不會假裝整份 benchmark 都已經完成
- 能清楚表達「schema 先行、逐步落地」的策略

## 目前最推薦拿去討論的兩份文件

- 整體 schema 草案：
  [`logo_schema_v1.md`](/mnt/disk8t/Logo/logo_schema_v1.md)
- schema 定義檔：
  [`logo_schema_definitions_v1.md`](/mnt/disk8t/Logo/logo_schema_definitions_v1.md)
