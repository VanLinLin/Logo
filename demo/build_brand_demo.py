#!/usr/bin/env python3
from __future__ import annotations

import argparse
import html
import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional


def clean_text(text: Optional[str]) -> str:
    if not text:
        return ""
    return " ".join(str(text).split())


def short_text(text: Optional[str], limit: int = 220) -> str:
    value = clean_text(text)
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def relative_path(target: str, output_dir: Path) -> str:
    try:
        return Path(target).resolve().relative_to(output_dir.resolve()).as_posix()
    except Exception:
        try:
            return Path(
                os.path.relpath(
                    Path(target).resolve().as_posix(),
                    output_dir.resolve().as_posix(),
                )
            ).as_posix()
        except Exception:
            return Path(target).as_posix()


def package_asset(target: str, output_dir: Path) -> Optional[str]:
    source = Path(target)
    if not source.exists():
        return relative_path(target, output_dir)

    source_resolved = source.resolve()
    asset_parts = list(source_resolved.parts)
    if "assets" in asset_parts:
        asset_index = asset_parts.index("assets")
        relative_asset = Path(*asset_parts[asset_index + 1 :])
    else:
        relative_asset = Path(source_resolved.name)

    destination = output_dir / "assets" / relative_asset
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        shutil.copy2(source_resolved, destination)
    return destination.relative_to(output_dir).as_posix()


def best_variant_image(variant: Dict[str, Any], output_dir: Path) -> Optional[str]:
    files = variant.get("assets", {}).get("reference_logo_files") or []
    if not files:
        return None
    return package_asset(files[0], output_dir)


def build_demo_payload(record: Dict[str, Any], output_dir: Path) -> Dict[str, Any]:
    brand = record["brand_entity"]
    variants: List[Dict[str, Any]] = []
    for variant in record.get("logo_variants", []):
        variants.append(
            {
                "id": variant["logo_variant_id"],
                "name": variant.get("variant_name"),
                "start": variant.get("period", {}).get("start_year"),
                "end": variant.get("period", {}).get("end_year"),
                "is_current": variant.get("period", {}).get("is_current"),
                "description": clean_text(variant.get("semantics", {}).get("description")),
                "notes": clean_text(variant.get("semantics", {}).get("notes")),
                "colors": variant.get("visual_definition", {}).get("primary_colors") or [],
                "mark_type": variant.get("visual_definition", {}).get("mark_type"),
                "image": best_variant_image(variant, output_dir),
                "files": [
                    package_asset(path, output_dir)
                    for path in (variant.get("assets", {}).get("reference_logo_files") or [])
                ],
            }
        )

    events: List[Dict[str, Any]] = []
    for index, event in enumerate(record.get("timeline_events", [])):
        related = event.get("related_logo_variant_id")
        events.append(
            {
                "id": event["event_id"],
                "index": index,
                "year": event.get("year"),
                "type": event.get("event_type"),
                "title": event.get("title"),
                "description": clean_text(event.get("description")),
                "card_text": short_text(event.get("description")),
                "related_variant_id": related,
            }
        )

    source_trace = brand.get("source_trace", {})
    payload = {
        "brand": {
            "name": brand.get("canonical_name") or record.get("query"),
            "display_name": brand.get("display_name") or record.get("query"),
            "founded": brand.get("founding", {}).get("year"),
            "founders": brand.get("founding", {}).get("founders") or [],
            "headquarters": clean_text(brand.get("headquarters", {}).get("location_text")),
            "country": clean_text(brand.get("headquarters", {}).get("country")),
            "summary": clean_text(brand.get("history", {}).get("brand_summary")),
            "growth_story": clean_text(brand.get("history", {}).get("growth_story_summary")),
            "industries": brand.get("business_profile", {}).get("industries") or [],
            "products": record.get("product_lines") or [],
            "official_sites": brand.get("brand_identity", {}).get("official_websites") or [],
            "source_urls": source_trace.get("source_urls") or [],
        },
        "variants": variants,
        "events": events,
    }
    return payload


def render_html(payload: Dict[str, Any]) -> str:
    data_json = json.dumps(payload, ensure_ascii=False)
    title = html.escape(f"{payload['brand']['display_name']} Brand Story Demo")
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=Fraunces:opsz,wght@9..144,500;9..144,700&display=swap" rel="stylesheet">
  <style>
    :root {{
      --ink: #121418;
      --muted: #5f6774;
      --line: rgba(18, 20, 24, 0.12);
      --panel: rgba(255, 255, 255, 0.78);
      --warm: #ffe7b5;
      --gold: #f7c96f;
      --ember: #d77b49;
      --fog: #f5f2eb;
      --shadow: 0 20px 50px rgba(18, 20, 24, 0.12);
      --radius: 24px;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "IBM Plex Sans", "Noto Sans TC", sans-serif;
      color: var(--ink);
      background:
        radial-gradient(circle at top left, rgba(247, 201, 111, 0.45), transparent 28%),
        radial-gradient(circle at top right, rgba(215, 123, 73, 0.18), transparent 32%),
        linear-gradient(180deg, #fbf8f1 0%, #f1ece5 100%);
      min-height: 100vh;
    }}
    .shell {{
      max-width: 1400px;
      margin: 0 auto;
      padding: 32px 20px 48px;
    }}
    .hero {{
      position: relative;
      overflow: hidden;
      border-radius: 36px;
      padding: 34px;
      background:
        linear-gradient(135deg, rgba(255,255,255,0.82), rgba(255,247,230,0.88)),
        linear-gradient(120deg, rgba(247, 201, 111, 0.18), rgba(215, 123, 73, 0.10));
      box-shadow: var(--shadow);
      border: 1px solid rgba(255,255,255,0.65);
    }}
    .hero::after {{
      content: "";
      position: absolute;
      inset: auto -120px -120px auto;
      width: 340px;
      height: 340px;
      border-radius: 50%;
      background: radial-gradient(circle, rgba(247, 201, 111, 0.55), transparent 60%);
      filter: blur(6px);
      pointer-events: none;
    }}
    .eyebrow {{
      margin: 0 0 12px;
      font-size: 12px;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      color: var(--muted);
    }}
    h1 {{
      margin: 0;
      max-width: 10ch;
      font-family: "Fraunces", serif;
      font-size: clamp(2.6rem, 6vw, 5.1rem);
      line-height: 0.95;
      letter-spacing: -0.05em;
    }}
    .hero-grid {{
      display: grid;
      gap: 26px;
      grid-template-columns: 1.3fr 0.9fr;
      align-items: start;
      margin-top: 22px;
    }}
    .hero-copy {{
      max-width: 72ch;
      font-size: 1rem;
      line-height: 1.8;
      color: #2a3038;
    }}
    .metric-grid {{
      display: grid;
      gap: 14px;
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }}
    .metric {{
      padding: 18px;
      border-radius: 18px;
      background: rgba(255,255,255,0.64);
      border: 1px solid rgba(18,20,24,0.08);
      backdrop-filter: blur(8px);
    }}
    .metric-label {{
      display: block;
      margin-bottom: 8px;
      font-size: 12px;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--muted);
    }}
    .metric-value {{
      font-size: 1.1rem;
      font-weight: 700;
      line-height: 1.35;
    }}
    .meta-chips {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 22px;
    }}
    .chip {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 9px 14px;
      border-radius: 999px;
      background: rgba(18,20,24,0.06);
      color: #24303b;
      font-size: 0.92rem;
    }}
    .demo-layout {{
      display: grid;
      gap: 24px;
      grid-template-columns: minmax(0, 0.94fr) minmax(0, 1.06fr);
      margin-top: 28px;
    }}
    .panel {{
      border-radius: var(--radius);
      background: var(--panel);
      box-shadow: var(--shadow);
      border: 1px solid rgba(255,255,255,0.72);
      backdrop-filter: blur(10px);
      overflow: hidden;
    }}
    .panel-head {{
      padding: 22px 24px 12px;
    }}
    .panel-title {{
      margin: 0;
      font-size: 1.2rem;
      font-weight: 700;
    }}
    .panel-subtitle {{
      margin: 8px 0 0;
      color: var(--muted);
      line-height: 1.6;
    }}
    .timeline-list {{
      display: grid;
      gap: 14px;
      padding: 10px 18px 20px;
      max-height: 980px;
      overflow: auto;
    }}
    .timeline-card {{
      position: relative;
      width: 100%;
      text-align: left;
      padding: 18px 18px 18px 52px;
      border-radius: 22px;
      border: 1px solid rgba(18,20,24,0.08);
      background: rgba(255,255,255,0.7);
      cursor: pointer;
      transition: transform 180ms ease, border-color 180ms ease, box-shadow 180ms ease, background 180ms ease;
    }}
    .timeline-card:hover {{
      transform: translateY(-2px);
      border-color: rgba(215, 123, 73, 0.34);
      box-shadow: 0 16px 32px rgba(18,20,24,0.08);
    }}
    .timeline-card.active {{
      background: linear-gradient(135deg, rgba(255, 241, 217, 0.95), rgba(255,255,255,0.95));
      border-color: rgba(215, 123, 73, 0.42);
      box-shadow: 0 20px 34px rgba(215, 123, 73, 0.12);
    }}
    .timeline-card::before {{
      content: "";
      position: absolute;
      left: 22px;
      top: 24px;
      width: 14px;
      height: 14px;
      border-radius: 50%;
      background: linear-gradient(135deg, var(--gold), var(--ember));
      box-shadow: 0 0 0 7px rgba(247, 201, 111, 0.2);
    }}
    .timeline-year {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      padding: 5px 10px;
      border-radius: 999px;
      background: rgba(18,20,24,0.06);
      font-size: 0.84rem;
      color: var(--muted);
    }}
    .timeline-card h3 {{
      margin: 12px 0 8px;
      font-size: 1.06rem;
      line-height: 1.35;
    }}
    .timeline-card p {{
      margin: 0;
      color: var(--muted);
      line-height: 1.62;
      font-size: 0.95rem;
    }}
    .story-pane {{
      display: grid;
      gap: 18px;
      padding: 18px;
    }}
    .spotlight {{
      border-radius: 24px;
      padding: 24px;
      background:
        linear-gradient(135deg, rgba(255,255,255,0.95), rgba(253, 243, 226, 0.92));
      border: 1px solid rgba(18,20,24,0.08);
      min-height: 260px;
    }}
    .spotlight .kicker {{
      margin: 0 0 10px;
      color: var(--muted);
      text-transform: uppercase;
      letter-spacing: 0.12em;
      font-size: 0.75rem;
    }}
    .spotlight h2 {{
      margin: 0;
      font-family: "Fraunces", serif;
      font-size: clamp(1.8rem, 2vw, 2.5rem);
      line-height: 1.1;
    }}
    .spotlight p {{
      margin: 16px 0 0;
      color: #28313b;
      line-height: 1.78;
      font-size: 1rem;
    }}
    .spotlight-meta {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 20px;
    }}
    .variant-grid {{
      display: grid;
      gap: 16px;
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }}
    .variant-card {{
      display: grid;
      gap: 12px;
      padding: 18px;
      border-radius: 22px;
      background: rgba(255,255,255,0.76);
      border: 1px solid rgba(18,20,24,0.08);
      transition: transform 180ms ease, border-color 180ms ease, box-shadow 180ms ease;
      cursor: pointer;
    }}
    .variant-card:hover {{
      transform: translateY(-2px);
      box-shadow: 0 18px 30px rgba(18,20,24,0.08);
      border-color: rgba(215, 123, 73, 0.35);
    }}
    .variant-card.active {{
      border-color: rgba(215, 123, 73, 0.48);
      box-shadow: 0 20px 36px rgba(215, 123, 73, 0.12);
      background: linear-gradient(135deg, rgba(255, 243, 220, 0.92), rgba(255,255,255,0.95));
    }}
    .variant-frame {{
      display: grid;
      place-items: center;
      min-height: 180px;
      border-radius: 18px;
      background:
        linear-gradient(180deg, rgba(255,255,255,0.95), rgba(246, 240, 232, 0.95));
      border: 1px solid rgba(18,20,24,0.06);
      overflow: hidden;
    }}
    .variant-frame img {{
      width: 100%;
      height: 100%;
      max-height: 180px;
      object-fit: contain;
      display: block;
      transition: transform 320ms ease;
    }}
    .variant-card:hover .variant-frame img {{
      transform: scale(1.03);
    }}
    .variant-card h3 {{
      margin: 0;
      font-size: 1.06rem;
      line-height: 1.3;
    }}
    .variant-period {{
      color: var(--muted);
      font-size: 0.92rem;
    }}
    .variant-card p {{
      margin: 0;
      color: var(--muted);
      line-height: 1.65;
      font-size: 0.93rem;
    }}
    .color-dots {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .dot {{
      width: 14px;
      height: 14px;
      border-radius: 50%;
      border: 1px solid rgba(18,20,24,0.18);
      box-shadow: inset 0 0 0 1px rgba(255,255,255,0.25);
    }}
    .sources {{
      padding: 0 18px 18px;
    }}
    .source-list {{
      display: grid;
      gap: 12px;
    }}
    .source-link {{
      display: block;
      padding: 16px 18px;
      border-radius: 18px;
      background: rgba(255,255,255,0.74);
      border: 1px solid rgba(18,20,24,0.08);
      color: inherit;
      text-decoration: none;
      transition: transform 180ms ease, border-color 180ms ease;
    }}
    .source-link:hover {{
      transform: translateX(4px);
      border-color: rgba(215, 123, 73, 0.38);
    }}
    .source-link span {{
      display: block;
      font-size: 0.82rem;
      color: var(--muted);
      margin-bottom: 6px;
    }}
    .fade-in {{
      animation: fadeRise 620ms ease both;
    }}
    @keyframes fadeRise {{
      from {{
        opacity: 0;
        transform: translateY(16px);
      }}
      to {{
        opacity: 1;
        transform: translateY(0);
      }}
    }}
    @media (max-width: 1080px) {{
      .hero-grid,
      .demo-layout {{
        grid-template-columns: 1fr;
      }}
      .variant-grid {{
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }}
    }}
    @media (max-width: 720px) {{
      .shell {{
        padding: 18px 14px 34px;
      }}
      .hero {{
        padding: 24px;
      }}
      .metric-grid,
      .variant-grid {{
        grid-template-columns: 1fr;
      }}
      .timeline-card {{
        padding-left: 46px;
      }}
      .timeline-card::before {{
        left: 18px;
      }}
    }}
  </style>
</head>
<body>
  <div class="shell fade-in">
    <section class="hero">
      <p class="eyebrow">Brand Story Demo</p>
      <h1 id="brand-title"></h1>
      <div class="hero-grid">
        <div>
          <p class="hero-copy" id="brand-summary"></p>
          <div class="meta-chips" id="industry-chips"></div>
        </div>
        <div class="metric-grid" id="metrics"></div>
      </div>
    </section>

    <section class="demo-layout">
      <div class="panel">
        <div class="panel-head">
          <h2 class="panel-title">歷史時間軸</h2>
          <p class="panel-subtitle">點選事件卡，右側會同步顯示該年份的品牌敘事與對應的 logo 版本。</p>
        </div>
        <div class="timeline-list" id="timeline-list"></div>
      </div>

      <div class="story-pane">
        <div class="panel spotlight" id="spotlight"></div>
        <div class="panel">
          <div class="panel-head">
            <h2 class="panel-title">Logo 演進帶</h2>
            <p class="panel-subtitle">每個版本卡片都對應到 schema 中的 `logo_variant`，點擊後會高亮相關事件。</p>
          </div>
          <div class="story-pane">
            <div class="variant-grid" id="variant-grid"></div>
          </div>
        </div>
        <div class="panel">
          <div class="panel-head">
            <h2 class="panel-title">來源與產品線</h2>
            <p class="panel-subtitle">保留可追溯來源，並把產品線與官方來源直接併在 demo 裡。</p>
          </div>
          <div class="story-pane">
            <div class="meta-chips" id="product-chips"></div>
          </div>
          <div class="sources">
            <div class="source-list" id="source-list"></div>
          </div>
        </div>
      </div>
    </section>
  </div>

  <script>
    const DATA = {data_json};

    const colorMap = {{
      black: "#111111",
      white: "#f2f2f2",
      silver: "#bbc3cd",
      red: "#d14836",
      orange: "#f2994a",
      yellow: "#f2c94c",
      green: "#27ae60",
      blue: "#2f80ed",
      purple: "#8e63ce"
    }};

    const state = {{
      selectedEventIndex: 0,
      selectedVariantId: DATA.variants[0]?.id || null
    }};

    const el = {{
      title: document.getElementById("brand-title"),
      summary: document.getElementById("brand-summary"),
      industries: document.getElementById("industry-chips"),
      metrics: document.getElementById("metrics"),
      timeline: document.getElementById("timeline-list"),
      spotlight: document.getElementById("spotlight"),
      variants: document.getElementById("variant-grid"),
      sources: document.getElementById("source-list"),
      products: document.getElementById("product-chips")
    }};

    function metricCard(label, value) {{
      return `<div class="metric"><span class="metric-label">${{label}}</span><div class="metric-value">${{value}}</div></div>`;
    }}

    function renderHeader() {{
      const brand = DATA.brand;
      el.title.textContent = brand.name;
      el.summary.textContent = brand.summary;
      el.metrics.innerHTML = [
        metricCard("Founded", brand.founded || "Unknown"),
        metricCard("Founders", brand.founders.join(", ") || "Unknown"),
        metricCard("Headquarters", [brand.headquarters, brand.country].filter(Boolean).join(", ") || "Unknown"),
        metricCard("Tracked Logos", String(DATA.variants.length))
      ].join("");
      el.industries.innerHTML = brand.industries.map((item) => `<span class="chip">${{item}}</span>`).join("");
      el.products.innerHTML = DATA.brand.products.map((item) => `<span class="chip">${{item.line_name}}</span>`).join("");
      el.sources.innerHTML = brand.source_urls.map((url) => `
        <a class="source-link" href="${{url}}" target="_blank" rel="noreferrer">
          <span>Source URL</span>
          ${{url}}
        </a>
      `).join("");
    }}

    function renderTimeline() {{
      el.timeline.innerHTML = DATA.events.map((event, index) => `
        <button class="timeline-card ${{index === state.selectedEventIndex ? "active" : ""}}" data-index="${{index}}">
          <span class="timeline-year">${{event.year ?? "Unknown"}} · ${{event.type.replaceAll("_", " ")}}</span>
          <h3>${{event.title}}</h3>
          <p>${{event.card_text}}</p>
        </button>
      `).join("");

      el.timeline.querySelectorAll(".timeline-card").forEach((button) => {{
        button.addEventListener("click", () => {{
          state.selectedEventIndex = Number(button.dataset.index);
          const related = DATA.events[state.selectedEventIndex].related_variant_id;
          if (related) {{
            state.selectedVariantId = related;
          }}
          renderTimeline();
          renderSpotlight();
          renderVariants();
        }});
      }});
    }}

    function variantPeriod(variant) {{
      if (variant.end) {{
        return `${{variant.start}} - ${{variant.end}}`;
      }}
      if (variant.is_current) {{
        return `${{variant.start}} - Current`;
      }}
      return String(variant.start ?? "Unknown");
    }}

    function renderSpotlight() {{
      const event = DATA.events[state.selectedEventIndex];
      const variant = DATA.variants.find((item) => item.id === (event.related_variant_id || state.selectedVariantId));
      const chips = [
        `<span class="chip">${{event.year ?? "Unknown"}}</span>`,
        `<span class="chip">${{event.type.replaceAll("_", " ")}}</span>`
      ];
      if (variant) {{
        chips.push(`<span class="chip">Linked logo: ${{variant.name}}</span>`);
      }}
      el.spotlight.innerHTML = `
        <p class="kicker">Selected Timeline Event</p>
        <h2>${{event.title}}</h2>
        <p>${{event.description}}</p>
        <div class="spotlight-meta">${{chips.join("")}}</div>
      `;
    }}

    function renderVariants() {{
      el.variants.innerHTML = DATA.variants.map((variant) => {{
        const colors = (variant.colors || []).map((color) => `<span class="dot" title="${{color}}" style="background:${{colorMap[color] || color}}"></span>`).join("");
        const active = variant.id === state.selectedVariantId;
        const img = variant.image ? `<img src="${{variant.image}}" alt="${{variant.name}}">` : `<div>No image</div>`;
        return `
          <article class="variant-card ${{active ? "active" : ""}}" data-variant-id="${{variant.id}}">
            <div class="variant-frame">${{img}}</div>
            <div class="variant-period">${{variantPeriod(variant)}}</div>
            <h3>${{variant.name}}</h3>
            <p>${{variant.notes || variant.description}}</p>
            <div class="color-dots">${{colors}}</div>
          </article>
        `;
      }}).join("");

      el.variants.querySelectorAll(".variant-card").forEach((card) => {{
        card.addEventListener("click", () => {{
          state.selectedVariantId = card.dataset.variantId;
          const linkedIndex = DATA.events.findIndex((event) => event.related_variant_id === state.selectedVariantId);
          if (linkedIndex >= 0) {{
            state.selectedEventIndex = linkedIndex;
          }}
          renderTimeline();
          renderSpotlight();
          renderVariants();
        }});
      }});
    }}

    renderHeader();
    renderTimeline();
    renderSpotlight();
    renderVariants();
  </script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a standalone brand story demo HTML from schema JSON.")
    parser.add_argument("--input", required=True, help="Path to brand schema JSON")
    parser.add_argument("--output", required=True, help="Output HTML path")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    records = json.loads(input_path.read_text(encoding="utf-8"))
    if not records:
      raise SystemExit("Input JSON is empty.")

    payload = build_demo_payload(records[0], output_path.parent)
    html_text = render_html(payload)
    output_path.write_text(html_text, encoding="utf-8")
    print(json.dumps({"output": str(output_path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
