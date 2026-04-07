# Logo 資料集 Schema v1

補充定義檔請見：
[`logo_schema_definitions_v1.md`](/mnt/disk8t/Logo/logo_schema_definitions_v1.md)

## 設計方向

這個資料集不應該只以 `logo 本身` 為中心。
更合理的核心單位應該是：

`品牌知識 + logo 版本 + 圖像實例 + 任務標註`

主要設計原則如下：

1. 把穩定的世界知識和影像層的標註分開。
2. 把 logo 歷史版本當成一等公民，而不是附屬欄位。
3. 讓同一張圖可以同時支援多個任務。
4. 為置信度、歧義性與人工審核狀態保留空間。
5. 同時支援真實世界資料與合成編輯資料。

## 建議的實體分層

建議採用正規化設計，拆成 6 個主要實體：

1. `brand_entity`
2. `logo_variant`
3. `image_asset`
4. `logo_instance`
5. `qa_item`
6. `edit_triplet`

另外，若是以「品牌核心知識包」的角度輸出單一公司資料，建議同步保留 2 個正式輔助結構：

7. `timeline_events`
8. `product_lines`

這比把所有資訊塞進單一 flat JSON 更好，原因是：

- 品牌歷史與知識本體可被多張圖片重用
- 同一品牌可能有多個 logo 版本
- 同一張圖可能有多個 logo instance
- 同一張圖或同一個 instance 可以對應多個 QA 與風險標籤
- editing 資料的結構本來就和 detection/recognition 不同

而在目前的品牌核心輸出中，`timeline_events` 與 `product_lines` 也應視為正式 schema 的一部分，因為：

- `timeline_events` 是歷史導覽、logo 演進、時間推理的直接資料來源
- `product_lines` 是品牌成長、產品演進與產品相關 QA 的直接資料來源
- 這兩層已經在現有 Apple / Samsung / Nike 輸出裡被實際使用

## 1. brand_entity

每個品牌或組織一筆記錄。

```json
{
  "brand_id": "apple",
  "canonical_name": "Apple Inc.",
  "display_name": "Apple",
  "aliases": ["Apple Computer", "Apple Computer, Inc."],
  "brand_status": "active",
  "entity_type": "company",
  "founding": {
    "year": 1976,
    "date": null,
    "location_text": "Cupertino, California, United States",
    "location_country": "United States",
    "founders": ["Steve Jobs", "Steve Wozniak", "Ronald Wayne"]
  },
  "headquarters": {
    "location_text": "Cupertino, California, United States",
    "country": "United States"
  },
  "ownership": {
    "parent_company": null,
    "subsidiaries": [],
    "sub_brands": ["Beats by Dre"]
  },
  "business_profile": {
    "industries": ["consumer electronics", "software", "digital services"],
    "product_categories": ["smartphones", "computers", "wearables"],
    "target_markets": ["consumer", "enterprise", "education"],
    "main_products_or_services": ["iPhone", "Mac", "iPad", "Apple Watch", "iCloud"]
  },
  "history": {
    "brand_summary": "Short paragraph about founding and growth.",
    "growth_story_summary": "Short paragraph about company growth and product development.",
    "key_milestones": [
      {
        "year": 1976,
        "event_type": "founding",
        "title": "Company founded",
        "description": "Founded by Steve Jobs, Steve Wozniak, and Ronald Wayne."
      }
    ]
  },
  "brand_identity": {
    "official_colors": ["black", "white"],
    "slogans": [],
    "official_websites": ["https://www.apple.com/"]
  },
  "commercial_relations": {
    "sponsorships": [],
    "collaborations": [],
    "sports_teams": [],
    "competitors": ["Samsung"]
  },
  "risk_profile": {
    "risk_tags": [],
    "sensitive_verticals": [],
    "brand_safety_notes": null
  },
  "source_trace": {
    "wikidata_id": "Q312",
    "wikipedia_title": "Apple Inc.",
    "sources": []
  },
  "review": {
    "status": "verified",
    "confidence": 0.96
  }
}
```

### 這一層為什麼重要

這一層正好對應學長提到的重點：

- 什麼時候成立
- 誰創立的
- 在哪裡成立
- 公司怎麼成長
- 產品如何發展

所以 schema 應該把 `品牌歷史` 視為核心知識，而不是可有可無的附註。

## 2. logo_variant

每個 logo 版本一筆記錄，不是每個品牌一筆。

```json
{
  "logo_variant_id": "apple_rainbow_1977",
  "brand_id": "apple",
  "variant_name": "Rainbow Apple",
  "variant_type": "official_primary",
  "period": {
    "start_year": 1977,
    "end_year": 1998,
    "is_current": false
  },
  "visual_definition": {
    "logo_text": null,
    "mark_type": "symbol",
    "has_text": false,
    "icon_only": true,
    "monochrome": false,
    "primary_colors": ["red", "orange", "yellow", "green", "blue", "purple"],
    "shape_keywords": ["bitten apple"]
  },
  "semantics": {
    "description": "Rainbow-colored bitten apple silhouette.",
    "usage_contexts": ["corporate identity", "product branding"],
    "notes": "Designed by Rob Janoff."
  },
  "assets": {
    "reference_logo_urls": [],
    "reference_logo_files": []
  },
  "relations": {
    "previous_variant_id": "apple_newton_1976",
    "next_variant_id": "apple_monochrome_1999"
  },
  "review": {
    "status": "verified",
    "confidence": 0.93
  }
}
```

### 關鍵建議

不要只把 `logo_versions` 存成 brand record 裡的一個巢狀 list。
做 export 可以這樣，但如果是資料集建構、QA 生成、版本辨識與 timeline 推理，`logo_variant` 最好獨立成表。

## 品牌核心輸出的正式輔助結構

以下兩個結構不一定要獨立成資料表，但在目前的品牌核心 schema 中，建議明確列為正式欄位，而不是臨時附帶輸出。

## A. timeline_events

描述品牌歷史與 logo 演進中的單一事件。

```json
{
  "event_id": "apple_rainbow_bitten_apple_1977_logo_change",
  "year": 1977,
  "event_type": "logo_change",
  "title": "Logo update: Rainbow bitten apple",
  "description": "The iconic bitten Apple logo was designed by Rob Janoff in 1977.",
  "related_logo_variant_id": "apple_rainbow_bitten_apple_1977",
  "source_refs": ["logo_history"]
}
```

### 這一層為什麼重要

- 它是「歷史導覽頁」最直接的資料來源
- 它把 `brand_entity.history` 和 `logo_variant` 串起來
- 它支援 timeline QA、logo change QA、品牌成長敘事

### 建議 `event_type` 詞彙

- `founding`
- `growth`
- `restructuring`
- `turnaround`
- `transition`
- `logo_change`
- `milestone`

## B. product_lines

描述品牌主要產品線或服務線。

```json
{
  "line_name": "iPhone",
  "category": "products",
  "line_start_year": 2007,
  "sub_brands": []
}
```

### 這一層為什麼重要

- 它讓品牌歷史不只停留在公司故事，也能連到產品發展
- 它能支援「這個品牌主要做什麼產品」這類 QA
- 它是品牌成長史與 business profile 之間的橋樑

### 建議 `category` 詞彙

- `products`
- `services`
- `platforms`
- `sub_brand_portfolio`

## 3. image_asset

每張來源圖片一筆記錄。

```json
{
  "image_id": "img_nike_000001",
  "split": "train",
  "source_type": "real",
  "source_domain": "www.nike.com",
  "source_platform": "ecommerce",
  "page_url": "https://www.nike.com/...",
  "image_url": "https://static.nike.com/...",
  "local_path": "downloaded_images/nike_xxx.png",
  "width": 1600,
  "height": 1600,
  "scene_bucket": "product_photo",
  "scene_tags": ["shoe", "studio", "single-object"],
  "quality": {
    "blur_score": null,
    "resolution_ok": true,
    "compression_ok": true
  },
  "dataset_flags": {
    "contains_logo": true,
    "contains_multiple_brands": false,
    "is_hard_case": false,
    "is_counterfeit_suspected": false
  },
  "review": {
    "status": "silver",
    "annotator": "auto_pipeline"
  }
}
```

## 4. logo_instance

每張圖中每一個可見 logo 出現位置一筆記錄。

```json
{
  "instance_id": "inst_nike_000001_01",
  "image_id": "img_nike_000001",
  "brand_id": "nike",
  "logo_variant_id": "nike_swoosh_modern",
  "annotation": {
    "bbox_xywh": [412, 288, 190, 96],
    "rotated_box": null,
    "polygon": [],
    "mask_path": null,
    "alpha_path": null,
    "visible_ratio": 0.92,
    "occlusion_level": "low",
    "truncation_level": "none"
  },
  "visual_attributes": {
    "logo_text": null,
    "text_detected": false,
    "monochrome": true,
    "color_estimate": ["white"],
    "material_interaction": "printed_on_fabric",
    "surface_type": "curved",
    "lighting_condition": "studio",
    "deformation": "slight_curve",
    "small_object": false
  },
  "semantic_role": {
    "role": "brand_owned",
    "role_confidence": 0.94,
    "reasoning_notes": "Logo is on the product itself."
  },
  "recognition": {
    "brand_confidence": 0.98,
    "variant_confidence": 0.78,
    "ambiguity_note": "Could also be generic swoosh crop in rare cases."
  },
  "risk": {
    "risk_labels": [],
    "commercial_use_decision": "allow",
    "needs_manual_review": false
  },
  "review": {
    "status": "gold",
    "annotator": "human_verified"
  }
}
```

### semantic role 建議詞彙

建議 `semantic_role.role` 使用固定值：

- `brand_owned`
- `sponsorship`
- `advertisement`
- `product_packaging`
- `user_wearing`
- `background_decoration`
- `co_branding`
- `counterfeit_suspected`
- `parody`
- `unknown`

## 5. qa_item

每組 QA 一筆記錄。
它可以掛在 `image_id`、`instance_id`、`brand_id` 或 `logo_variant_id` 上。

```json
{
  "qa_id": "qa_000001",
  "task_type": "world_knowledge_qa",
  "image_id": "img_nike_000001",
  "instance_id": "inst_nike_000001_01",
  "brand_id": "nike",
  "logo_variant_id": "nike_swoosh_modern",
  "question": "This logo belongs to which company and what is it best known for?",
  "answer": "It belongs to Nike, a sportswear company best known for athletic shoes and apparel.",
  "answer_type": "open_text",
  "evidence": {
    "visual_evidence": ["bbox"],
    "knowledge_evidence": ["brand_entity.business_profile"],
    "reasoning_type": ["recognition", "world_knowledge"]
  },
  "difficulty": "medium",
  "review": {
    "status": "gold"
  }
}
```

### QA 類型建議

建議 `task_type` 使用：

- `logo_grounding`
- `recognition_attribution`
- `world_knowledge_qa`
- `presence_reasoning`
- `risk_understanding`

建議 `reasoning_type` 使用：

- `visual_recognition`
- `variant_timeline`
- `brand_history`
- `product_knowledge`
- `scene_relation`
- `commercial_risk`
- `commonsense`

## 6. edit_triplet

每一筆 editing 樣本一筆記錄。

```json
{
  "edit_id": "edit_000001",
  "source_type": "synthetic",
  "edit_type": "remove",
  "input_image_id": "img_edit_input_001",
  "target_image_id": "img_edit_target_001",
  "logo_instance_id": "inst_edit_001",
  "instruction": "Remove the visible Nike logo and restore the original shirt texture.",
  "artifacts": {
    "input_image_path": "edits/input/001.png",
    "target_image_path": "edits/target/001.png",
    "logo_mask_path": "edits/mask/001.png",
    "alpha_path": null,
    "clean_object_path": "edits/clean/001.png",
    "logo_asset_path": "edits/logo/001.png"
  },
  "render_controls": {
    "surface_type": "fabric",
    "material": "cotton",
    "lighting": "soft",
    "perspective_level": "medium",
    "curvature_level": "medium",
    "occlusion_level": "none"
  },
  "evaluation_targets": {
    "preserve_background": true,
    "preserve_material_consistency": true,
    "preserve_geometry": true
  },
  "review": {
    "status": "silver"
  }
}
```

建議 `edit_type` 使用：

- `remove`
- `isolate`
- `replace`
- `insert`
- `rebrand`
- `decompose`
- `compose`

## 跨任務匯出視圖

為了訓練方便，最後仍然可以匯出成 flat sample view：

```json
{
  "image_id": "img_nike_000001",
  "instances": ["..."],
  "brand_knowledge_refs": ["nike"],
  "qa_refs": ["qa_000001", "qa_000002"],
  "edit_refs": []
}
```

但建議 source-of-truth 還是維持正規化設計。

## Controlled Vocabulary 建議

### risk labels

- `tobacco`
- `alcohol`
- `gambling`
- `adult_content`
- `political`
- `religious`
- `weapons`
- `pharmaceutical`
- `competitor_exposure`
- `copyright_risk`
- `counterfeit_risk`
- `child_safety_risk`

### source_type

- `real`
- `synthetic`
- `hybrid`

### review.status

- `draft`
- `bronze`
- `silver`
- `gold`
- `verified`
- `rejected`

## 建議先做的 MVP

如果第一期想先務實落地，可以先只要求以下欄位：

### `brand_entity` 必要欄位

- `brand_id`
- `canonical_name`
- `aliases`
- `founding.year`
- `founding.location_text`
- `founding.founders`
- `headquarters.location_text`
- `ownership.parent_company`
- `business_profile.industries`
- `business_profile.main_products_or_services`
- `history.brand_summary`
- `history.key_milestones`

### `logo_variant` 必要欄位

- `logo_variant_id`
- `brand_id`
- `variant_name`
- `period.start_year`
- `period.end_year`
- `visual_definition.mark_type`
- `visual_definition.primary_colors`
- `semantics.description`

### `timeline_events` 必要欄位

- `event_id`
- `year`
- `event_type`
- `title`
- `description`
- `related_logo_variant_id`

### `product_lines` 必要欄位

- `line_name`
- `category`
- `line_start_year`
- `sub_brands`

### `image_asset` 必要欄位

- `image_id`
- `source_type`
- `image_url` 或 `local_path`
- `scene_bucket`

### `logo_instance` 必要欄位

- `instance_id`
- `image_id`
- `brand_id`
- `bbox_xywh` 或 `polygon`
- `semantic_role.role`

## 對你們目前 codebase 的建議

你們現有程式其實已經有幾個對應雛形：

- 商品 / 圖片層級記錄
- 品牌層級記錄
- logo mask 輸出

所以最好的下一步不是繼續把 `brand_records.json` 往下堆成更大的 flat schema。
比較好的做法是：

1. 讓 `brand_data_fetcher.py` 專注產出 `brand_entity`、`logo_variant`、`timeline_events`、`product_lines`
2. 讓商品爬蟲專注產出 `image_asset`
3. 讓 logo segmentation pipeline 產出 `logo_instance`
4. 把 `qa_item` 和 `edit_triplet` 當成獨立資料集生成

這樣會比現在的 flat 設計更貼近 proposal，也更適合後面做 benchmark、評測與資料擴張。
