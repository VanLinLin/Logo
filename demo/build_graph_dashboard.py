#!/usr/bin/env python3
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any, Dict


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(graph_root: Path) -> Dict[str, Any]:
    summary = load_json(graph_root / "graph_summary.json", {})
    knowledge = load_json(graph_root / "knowledge_base.json", {})
    entities = summary.get("entities") or load_json(graph_root / "graph_entities.json", [])
    edges = summary.get("edges") or load_json(graph_root / "graph_edges.json", [])
    claims = summary.get("claims") or load_json(graph_root / "graph_claims.json", [])
    knowledge_by_entity = {item.get("entity_id"): item for item in knowledge.get("entities", [])}
    children_by_parent: Dict[str, list] = {}
    entity_by_id = {item.get("entity_id"): item for item in entities}
    for edge in edges:
        source = edge.get("source_entity_id")
        target = edge.get("target_entity_id")
        if not source or target not in entity_by_id:
            continue
        children_by_parent.setdefault(source, []).append(
            {
                "edge": edge,
                "entity": entity_by_id[target],
            }
        )
    for children in children_by_parent.values():
        children.sort(
            key=lambda item: (
                item["entity"].get("start_year") if item["entity"].get("start_year") is not None else 999999,
                item["entity"].get("display_name", ""),
            )
        )
    return {
        "summary": summary,
        "entities": entities,
        "edges": edges,
        "claims": claims,
        "knowledge": knowledge,
        "knowledge_by_entity": knowledge_by_entity,
        "children_by_parent": children_by_parent,
    }


def render_html(payload: Dict[str, Any]) -> str:
    data_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    title = html.escape(f"{payload.get('summary', {}).get('graph_id', 'Brand Graph')} Dashboard")
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    :root {{
      --ink: #17130f;
      --muted: #6d665d;
      --paper: #f6efe3;
      --panel: rgba(255, 252, 245, .86);
      --line: rgba(23, 19, 15, .12);
      --black: #161616;
      --red: #c24d2c;
      --blue: #285a6d;
      --green: #596d4f;
      --gold: #d9a640;
      --shadow: 0 24px 70px rgba(28, 22, 14, .15);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      color: var(--ink);
      font-family: "Avenir Next", "Noto Sans TC", ui-sans-serif, sans-serif;
      background:
        radial-gradient(circle at 7% 5%, rgba(217,166,64,.32), transparent 26%),
        radial-gradient(circle at 86% 8%, rgba(40,90,109,.23), transparent 28%),
        linear-gradient(135deg, #f7ead7, #f3f0e8 48%, #dfcdb8);
      min-height: 100vh;
    }}
    .shell {{ max-width: 1440px; margin: 0 auto; padding: 26px 18px 56px; }}
    .hero, .panel {{
      background: var(--panel);
      border: 1px solid rgba(255,255,255,.72);
      box-shadow: var(--shadow);
      backdrop-filter: blur(12px);
    }}
    .hero {{
      border-radius: 34px;
      padding: 34px;
      display: grid;
      grid-template-columns: minmax(0, 1fr) 440px;
      gap: 24px;
      overflow: hidden;
      position: relative;
    }}
    .hero:after {{
      content: "";
      position: absolute;
      right: -140px;
      top: -120px;
      width: 360px;
      height: 360px;
      border-radius: 999px;
      background: radial-gradient(circle, rgba(194,77,44,.26), transparent 65%);
    }}
    .eyebrow {{ margin: 0 0 10px; letter-spacing: .18em; text-transform: uppercase; color: var(--muted); font-size: 12px; }}
    h1 {{ margin: 0; font-family: Georgia, "Noto Serif TC", serif; font-size: clamp(3rem, 6vw, 6rem); line-height: .9; letter-spacing: -.06em; }}
    .metrics {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }}
    .metric {{ border: 1px solid var(--line); border-radius: 20px; padding: 16px; background: rgba(255,255,255,.5); }}
    .metric span {{ display: block; color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: .12em; }}
    .metric strong {{ display: block; margin-top: 8px; font-size: 1.45rem; }}
    .grid {{ display: grid; grid-template-columns: minmax(0, 1fr) 380px; gap: 18px; margin-top: 18px; }}
    .knowledge-grid {{ display: grid; grid-template-columns: minmax(0, .95fr) minmax(320px, 1.05fr); gap: 18px; margin-top: 18px; }}
    .panel {{ border-radius: 26px; padding: 20px; }}
    .panel h2 {{ margin: 0 0 14px; font-family: Georgia, "Noto Serif TC", serif; }}
    .tree-panel {{ margin-top: 18px; overflow: hidden; }}
    .tree-toolbar {{ display: flex; align-items: end; justify-content: space-between; gap: 16px; margin-bottom: 12px; }}
    .tree-toolbar p {{ margin: 0; color: var(--muted); max-width: 760px; line-height: 1.55; }}
    .tree-wrap {{
      overflow: auto;
      padding: 10px 4px 18px;
      min-height: 360px;
      background:
        linear-gradient(90deg, rgba(23,19,15,.055) 1px, transparent 1px),
        linear-gradient(180deg, rgba(23,19,15,.045) 1px, transparent 1px);
      background-size: 36px 36px;
      border: 1px solid var(--line);
      border-radius: 22px;
    }}
    .tree {{ display: inline-block; min-width: 100%; padding: 18px; }}
    .branch-timeline-canvas {{
      position: relative;
      min-width: 1180px;
      min-height: 620px;
    }}
    .time-axis {{
      position: absolute;
      inset: 0 auto auto 0;
      height: 100%;
      pointer-events: none;
    }}
    .axis-tick {{
      position: absolute;
      top: 0;
      height: 100%;
      border-left: 1px solid rgba(23,19,15,.12);
      color: var(--muted);
      font-size: 12px;
      padding-left: 6px;
    }}
    .lane-label {{
      position: absolute;
      left: 0;
      width: 150px;
      color: var(--muted);
      font-size: 12px;
      text-align: right;
      padding-right: 12px;
      transform: translateY(-50%);
    }}
    .tree-svg {{
      position: absolute;
      inset: 0;
      pointer-events: none;
      overflow: visible;
    }}
    .tree-svg path, .tree-svg line {{
      fill: none;
      stroke: rgba(23,19,15,.28);
      stroke-width: 2;
    }}
    .tree-svg .life-line {{ stroke-width: 5; stroke-linecap: round; }}
    .tree-svg .life-line.current {{ stroke: rgba(89,109,79,.62); }}
    .tree-svg .life-line.former, .tree-svg .life-line.uncertain_or_inactive {{ stroke: rgba(194,77,44,.52); }}
    .tree-svg .life-line.seeded, .tree-svg .life-line.candidate {{ stroke: rgba(40,90,109,.48); }}
    .tree-svg .connector {{ stroke: rgba(23,19,15,.22); stroke-width: 2; }}
    .tree-svg .end-marker {{ fill: rgba(194,77,44,.72); stroke: white; stroke-width: 2; }}
    .tree-svg .start-marker {{ fill: rgba(23,19,15,.72); stroke: white; stroke-width: 2; }}
    .branch-node {{
      position: absolute;
      width: 224px;
      transform: translateY(-50%);
    }}
    .tree-node {{
      position: relative;
      z-index: 1;
      width: 100%;
      border: 1px solid var(--line);
      background: rgba(255,255,255,.78);
      border-radius: 18px;
      padding: 11px;
      cursor: pointer;
      transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease, background .18s ease;
      box-shadow: 0 12px 28px rgba(28, 22, 14, .08);
    }}
    .tree-node:hover {{ transform: translateY(-3px); border-color: rgba(23,19,15,.35); box-shadow: 0 18px 38px rgba(28,22,14,.14); }}
    .tree-node.active {{ background: var(--black); color: white; border-color: var(--black); }}
    .tree-node.active .meta {{ color: rgba(255,255,255,.68); }}
    .tree-node.company {{ background: linear-gradient(135deg, #17130f, #3b332c); color: white; }}
    .tree-node.parent_brand {{ border-color: rgba(194,77,44,.38); }}
    .tree-node.product_franchise, .tree-node.product_line, .tree-node.model_family, .tree-node.sub_brand {{ border-color: rgba(40,90,109,.35); }}
    .tree-node.former_owned_brand {{ border-color: rgba(194,77,44,.32); background: rgba(255,246,241,.84); }}
    .graph {{ display: grid; gap: 16px; }}
    .node-row {{ display: grid; grid-template-columns: 220px minmax(0, 1fr); gap: 12px; align-items: start; }}
    .parent, .child {{
      border: 1px solid var(--line);
      background: rgba(255,255,255,.56);
      border-radius: 18px;
      padding: 12px;
    }}
    .parent {{ background: var(--black); color: white; }}
    .children {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    .child {{ min-width: 180px; max-width: 270px; }}
    .child, .entity {{ cursor: pointer; transition: transform .18s ease, border-color .18s ease, background .18s ease; }}
    .child:hover, .entity:hover {{ transform: translateY(-2px); border-color: rgba(23,19,15,.32); }}
    .child.active, .entity.active {{ background: rgba(22,22,22,.92); color: white; }}
    .child.active .meta, .entity.active .meta {{ color: rgba(255,255,255,.68); }}
    .child strong, .parent strong {{ display: block; }}
    .meta {{ margin-top: 5px; color: var(--muted); font-size: .84rem; }}
    .parent .meta {{ color: rgba(255,255,255,.68); }}
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      margin: 3px 4px 0 0;
      padding: 5px 8px;
      border-radius: 999px;
      background: rgba(23,19,15,.075);
      color: #332c25;
      font-size: .78rem;
    }}
    .pill.current, .pill.seeded {{ background: rgba(89,109,79,.16); color: #34412d; }}
    .pill.former, .pill.uncertain_or_inactive {{ background: rgba(194,77,44,.16); color: #78361f; }}
    .pill.licensed, .pill.candidate {{ background: rgba(217,166,64,.18); color: #6f4f12; }}
    .list {{ display: grid; gap: 8px; max-height: 720px; overflow: auto; padding-right: 4px; }}
    .entity {{ border: 1px solid var(--line); border-radius: 16px; padding: 12px; background: rgba(255,255,255,.5); }}
    .detail-title {{ display: flex; gap: 14px; align-items: center; margin-bottom: 14px; }}
    .detail-title h2 {{ margin: 0; }}
    .section {{ border-top: 1px solid var(--line); padding-top: 14px; margin-top: 14px; }}
    .section h3 {{ margin: 0 0 8px; font-family: Georgia, "Noto Serif TC", serif; }}
    .summary-text {{ color: #312b24; line-height: 1.65; }}
    .timeline {{ display: grid; gap: 10px; max-height: 430px; overflow: auto; padding-right: 4px; }}
    .event {{ display: grid; grid-template-columns: 72px minmax(0, 1fr); gap: 10px; border: 1px solid var(--line); border-radius: 15px; padding: 10px; background: rgba(255,255,255,.48); }}
    .year {{ font-weight: 800; color: var(--red); }}
    .event-title {{ font-weight: 750; }}
    .event-desc {{ color: var(--muted); font-size: .9rem; margin-top: 4px; line-height: 1.45; }}
    .sources {{ display: grid; gap: 7px; max-height: 220px; overflow: auto; }}
    .source {{ display: block; color: var(--blue); word-break: break-word; font-size: .88rem; }}
    .relation-list {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    .relation {{ border: 1px solid var(--line); border-radius: 999px; padding: 7px 10px; background: rgba(255,255,255,.52); font-size: .86rem; }}
    .logo {{
      width: 42px;
      height: 42px;
      border-radius: 13px;
      display: inline-grid;
      place-items: center;
      background: rgba(255,255,255,.8);
      border: 1px solid var(--line);
      margin-right: 10px;
      vertical-align: middle;
      overflow: hidden;
    }}
    .logo img {{ max-width: 82%; max-height: 72%; object-fit: contain; }}
    .title-line {{ display: flex; align-items: center; gap: 10px; }}
    @media (max-width: 980px) {{
      .hero, .grid, .knowledge-grid, .node-row {{ grid-template-columns: 1fr; }}
      .tree-toolbar {{ display: block; }}
    }}
  </style>
</head>
<body>
  <div class="shell">
    <section class="hero">
      <div>
        <p class="eyebrow">Logo_v3 Brand Entity Graph</p>
        <h1 id="graphTitle"></h1>
        <p id="graphIntro"></p>
      </div>
      <div class="metrics" id="metrics"></div>
    </section>
    <section class="panel tree-panel">
      <div class="tree-toolbar">
        <div>
          <h2>完整品牌知識樹</h2>
          <p>所有 graph 節點都會出現在這張橫向時間軸上。越左越早、越右越晚；每條支線從所屬父節點的年份分岔，結束年份會斷線，仍存在的節點會延伸到現在。</p>
        </div>
        <div class="meta" id="treeCoverage"></div>
      </div>
      <div class="tree-wrap">
        <div class="tree" id="tree"></div>
      </div>
    </section>
    <section class="grid">
      <main class="panel">
        <h2>品牌/系列圖譜</h2>
        <div class="graph" id="graph"></div>
      </main>
      <aside class="panel">
        <h2>節點清單</h2>
        <div class="list" id="entityList"></div>
      </aside>
    </section>
    <section class="knowledge-grid">
      <main class="panel">
        <div id="detail"></div>
      </main>
      <aside class="panel">
        <h2>全域時間線</h2>
        <div class="timeline" id="globalTimeline"></div>
      </aside>
    </section>
  </div>
  <script id="payload" type="application/json">{data_json}</script>
  <script>
    const data = JSON.parse(document.getElementById('payload').textContent);
    const entities = Object.fromEntries(data.entities.map(item => [item.entity_id, item]));
    const knowledge = data.knowledge_by_entity || {{}};
    let selectedEntityId = data.summary.root_entity_id || data.entities[0]?.entity_id;
    const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[ch]));
    const logo = entity => {{
      const url = entity.logo_asset?.url;
      const initial = String(entity.display_name || '?').slice(0, 1).toUpperCase();
      if (!url) return `<span class="logo">${{esc(initial)}}</span>`;
      return `<span class="logo"><img src="${{esc(url)}}" alt="${{esc(entity.display_name)}} logo" loading="lazy" referrerpolicy="no-referrer" onerror="this.closest('.logo').textContent='${{esc(initial)}}'"></span>`;
    }};
    const pill = value => `<span class="pill ${{esc(value)}}">${{esc(value)}}</span>`;
    const metric = (label, value) => `<div class="metric"><span>${{esc(label)}}</span><strong>${{esc(value)}}</strong></div>`;
    const entityClass = entity => String(entity.entity_type || 'node').replace(/[^a-z0-9_-]+/gi, '_') + ' ' + String(entity.status || '').replace(/[^a-z0-9_-]+/gi, '_');
    function nodeCard(entity, edge = null, cls = 'child') {{
      const active = entity.entity_id === selectedEntityId ? ' active' : '';
      return `<div class="${{cls}}${{active}}" data-entity-id="${{esc(entity.entity_id)}}">
        <div class="title-line">${{logo(entity)}}<strong>${{esc(entity.display_name)}}</strong></div>
        <div class="meta">${{esc(entity.entity_type)}}${{edge ? ' · ' + esc(edge.relationship_type) : ''}}</div>
        <div>${{pill(entity.status)}}${{entity.confidence ? pill('conf ' + entity.confidence) : ''}}</div>
      </div>`;
    }}
    function treeNode(entity, year = null) {{
      const active = entity.entity_id === selectedEntityId ? ' active' : '';
      return `<div class="tree-node ${{esc(entityClass(entity))}}${{active}}" data-entity-id="${{esc(entity.entity_id)}}">
        <div class="title-line">${{logo(entity)}}<strong>${{esc(entity.display_name)}}</strong></div>
        <div class="meta">${{esc(entity.entity_type)}} · ${{esc(year ?? entity.start_year ?? '?')}} → ${{esc(entity.end_year ?? 'now')}}</div>
        <div>${{pill(entity.status)}}</div>
      </div>`;
    }}
    function yearFromKnowledge(entity) {{
      const direct = Number(entity.start_year);
      if (Number.isFinite(direct)) return direct;
      const k = knowledge[entity.entity_id] || {{}};
      const years = (k.timeline || [])
        .map(event => Number(event.year))
        .filter(year => Number.isFinite(year) && year >= 1800 && year <= 2100);
      return years.length ? Math.min(...years) : null;
    }}
    function sortedChildIds(entityId) {{
      return (data.children_by_parent[entityId] || [])
        .map(item => item.entity.entity_id)
        .filter(id => entities[id])
        .sort((a, b) => {{
          const ya = yearFromKnowledge(entities[a]);
          const yb = yearFromKnowledge(entities[b]);
          return (ya ?? 99999) - (yb ?? 99999) || String(entities[a].display_name).localeCompare(String(entities[b].display_name));
        }});
    }}
    function collectTreeNodes(entityId, depth = 0, visited = new Set(), parentId = null, rows = []) {{
      const entity = entities[entityId];
      if (!entity || visited.has(entityId)) return rows;
      visited.add(entityId);
      rows.push({{ entityId, parentId, depth, year: yearFromKnowledge(entity) }});
      for (const childId of sortedChildIds(entityId)) {{
        collectTreeNodes(childId, depth + 1, visited, entityId, rows);
      }}
      return rows;
    }}
    function collectTimelineRows(rootId) {{
      const rows = [];
      const visited = new Set();
      let level = [{{ entityId: rootId, parentId: null, depth: 0 }}];
      while (level.length) {{
        level.sort((a, b) => {{
          const ya = yearFromKnowledge(entities[a.entityId]);
          const yb = yearFromKnowledge(entities[b.entityId]);
          return (ya ?? 999999) - (yb ?? 999999) || String(entities[a.entityId]?.display_name || a.entityId).localeCompare(String(entities[b.entityId]?.display_name || b.entityId));
        }});
        const next = [];
        for (const item of level) {{
          if (!entities[item.entityId] || visited.has(item.entityId)) continue;
          visited.add(item.entityId);
          rows.push({{
            entityId: item.entityId,
            parentId: item.parentId,
            depth: item.depth,
            year: yearFromKnowledge(entities[item.entityId]),
          }});
          for (const childId of sortedChildIds(item.entityId)) {{
            if (!visited.has(childId)) next.push({{ entityId: childId, parentId: item.entityId, depth: item.depth + 1 }});
          }}
        }}
        level = next;
      }}
      return {{ rows, visited }};
    }}
    function renderTree() {{
      const rootId = data.summary.root_entity_id || data.entities[0]?.entity_id;
      const timeline = collectTimelineRows(rootId);
      const rows = timeline.rows;
      const visited = timeline.visited;
      const orphanIds = data.entities.map(item => item.entity_id).filter(id => !visited.has(id));
      if (orphanIds.length) {{
        for (const orphanId of orphanIds) {{
          collectTreeNodes(orphanId, 1, visited, rootId, rows);
        }}
      }}
      const currentYear = new Date().getFullYear();
      const knownYears = rows
        .flatMap(item => [item.year, Number(entities[item.entityId]?.end_year)])
        .filter(year => Number.isFinite(year) && year >= 1800 && year <= 2100);
      const minYear = Math.min(...knownYears);
      const maxYear = Math.max(...knownYears, currentYear);
      const leftPad = 180;
      const rightPad = 320;
      const topPad = 72;
      const laneGap = 96;
      const yearScale = 38;
      const nodeWidth = 224;
      const width = Math.max(1320, leftPad + rightPad + (maxYear - minYear + 1) * yearScale);
      const height = topPad + rows.length * laneGap + 80;
      const positions = {{}};
      rows.forEach((item, index) => {{
        const parentYear = item.parentId && positions[item.parentId] ? positions[item.parentId].startYear : minYear;
        const fallbackYear = Math.min(maxYear, parentYear + 2 + index);
        const startYear = Number.isFinite(item.year) ? item.year : fallbackYear;
        const rawEndYear = Number(entities[item.entityId]?.end_year);
        const endYear = Number.isFinite(rawEndYear) ? rawEndYear : currentYear;
        const xStart = leftPad + (startYear - minYear) * yearScale;
        const xEnd = leftPad + (Math.max(endYear, startYear) - minYear) * yearScale;
        const y = topPad + index * laneGap;
        positions[item.entityId] = {{ xStart, xEnd, y, startYear, endYear, inferred: !Number.isFinite(item.year) }};
      }});
      const ticks = [];
      const tickStart = Math.floor(minYear / 10) * 10;
      for (let year = tickStart; year <= maxYear + 1; year += 10) {{
        const x = leftPad + (year - minYear) * yearScale;
        if (x >= 0 && x <= width) ticks.push(`<div class="axis-tick" style="left:${{x}}px">${{year}}</div>`);
      }}
      const laneLabels = rows.map(item => {{
        const pos = positions[item.entityId];
        return `<div class="lane-label" style="top:${{pos.y}}px">${{esc(entities[item.entityId]?.display_name || item.entityId)}}</div>`;
      }}).join('');
      const connectors = rows
        .filter(item => item.parentId && positions[item.parentId])
        .map(item => {{
          const a = positions[item.parentId];
          const b = positions[item.entityId];
          const branchX = b.xStart;
          return `<path class="connector" d="M ${{branchX}} ${{a.y}} C ${{branchX}} ${{(a.y + b.y) / 2}}, ${{branchX}} ${{(a.y + b.y) / 2}}, ${{branchX}} ${{b.y}}" />`;
        }})
        .join('');
      const lifeLines = rows.map(item => {{
        const entity = entities[item.entityId];
        const pos = positions[item.entityId];
        const cls = esc(String(entity.status || 'candidate'));
        const marker = entity.end_year ? `<circle class="end-marker" cx="${{pos.xEnd}}" cy="${{pos.y}}" r="6" />` : '';
        return `<line class="life-line ${{cls}}" x1="${{pos.xStart}}" y1="${{pos.y}}" x2="${{Math.max(pos.xEnd, pos.xStart + 42)}}" y2="${{pos.y}}" />
          <circle class="start-marker" cx="${{pos.xStart}}" cy="${{pos.y}}" r="5" />
          ${{marker}}`;
      }}).join('');
      const nodes = rows.map(item => {{
        const pos = positions[item.entityId];
        return `<div class="branch-node" style="left:${{Math.min(pos.xStart + 10, width - nodeWidth - 24)}}px; top:${{pos.y}}px">${{treeNode(entities[item.entityId], pos.inferred ? null : pos.startYear)}}</div>`;
      }}).join('');
      document.getElementById('tree').innerHTML = `<div class="branch-timeline-canvas" style="width:${{width}}px;height:${{height}}px">
        <div class="time-axis" style="width:${{width}}px">${{ticks.join('')}}</div>
        ${{laneLabels}}
        <svg class="tree-svg" width="${{width}}" height="${{height}}" viewBox="0 0 ${{width}} ${{height}}" aria-hidden="true">${{connectors}}${{lifeLines}}</svg>
        ${{nodes}}
      </div>`;
      document.getElementById('treeCoverage').textContent = `${{rows.length}} / ${{data.entities.length}} nodes shown · ${{minYear}}–${{maxYear}}`;
    }}
    function summaryText(k) {{
      const n = k?.narrative || {{}};
      return n.origin_story_summary || n.history_context_summary || n.founding_purpose_summary || '目前這個節點還沒有足夠的 narrative；已有的候選來源和驗證資料仍保留在 retrieval artifacts。';
    }}
    function renderTimeline(events, limit = 12) {{
      const list = (events || []).slice(0, limit);
      if (!list.length) return '<p class="meta">目前沒有 timeline event。</p>';
      return list.map(event => `<div class="event">
        <div class="year">${{esc(event.year ?? 'n/a')}}</div>
        <div>
          <div class="event-title">${{esc(event.title || event.event_type)}}</div>
          <div class="event-desc">${{esc(event.description || '')}}</div>
        </div>
      </div>`).join('');
    }}
    function renderSources(k) {{
      const sources = (k?.source_evidence || []).filter(item => item.url).slice(0, 10);
      if (!sources.length) return '<p class="meta">目前沒有來源連結。</p>';
      return sources.map(source => `<a class="source" href="${{esc(source.url)}}" target="_blank" rel="noreferrer">${{esc(source.role || source.source_type || 'source')}} · ${{esc(source.url)}}</a>`).join('');
    }}
    function renderRelations(k) {{
      const rel = k?.relationships || {{}};
      const parents = (rel.parents || []).map(item => `<span class="relation">parent: ${{esc(item.display_name)}}</span>`);
      const children = (rel.children || []).map(item => `<span class="relation">child: ${{esc(item.display_name)}}</span>`);
      const items = [...parents, ...children];
      return items.length ? items.join('') : '<p class="meta">目前沒有關聯節點。</p>';
    }}
    function renderDetail(entityId) {{
      const entity = entities[entityId] || data.entities[0];
      const k = knowledge[entity.entity_id] || {{}};
      document.getElementById('detail').innerHTML = `<div class="detail-title">
        ${{logo(entity)}}
        <div>
          <h2>${{esc(entity.display_name)}}</h2>
          <div class="meta">${{esc(entity.entity_type)}} · ${{esc(entity.status)}} · ${{esc(entity.start_year ?? '?')}} → ${{esc(entity.end_year ?? 'now')}}</div>
        </div>
      </div>
      <div class="summary-text">${{esc(summaryText(k))}}</div>
      <div class="section">
        <h3>關係鏈</h3>
        <div class="relation-list">${{renderRelations(k)}}</div>
      </div>
      <div class="section">
        <h3>節點時間線</h3>
        <div class="timeline">${{renderTimeline(k.timeline || [], 10)}}</div>
      </div>
      <div class="section">
        <h3>來源證據</h3>
        <div class="sources">${{renderSources(k)}}</div>
      </div>`;
    }}
    function bindSelection() {{
      document.querySelectorAll('[data-entity-id]').forEach(node => {{
        node.addEventListener('click', () => {{
          selectedEntityId = node.dataset.entityId;
          render();
        }});
      }});
    }}
    function render() {{
      const s = data.summary;
      document.getElementById('graphTitle').textContent = s.graph_id || 'Brand Graph';
      document.getElementById('graphIntro').textContent = '公司、品牌、子品牌、產品線、鞋款家族與 ownership lifecycle 的第一版 v3 圖譜。';
      document.getElementById('metrics').innerHTML = [
        metric('Entities', s.entity_count),
        metric('Edges', s.edge_count),
        metric('Claims', s.claim_count),
        metric('Types', Object.keys(s.entity_type_counts || {{}}).length),
      ].join('');
      const parentIds = Object.keys(data.children_by_parent)
        .sort((a, b) => (yearFromKnowledge(entities[a]) ?? 999999) - (yearFromKnowledge(entities[b]) ?? 999999) || String(entities[a]?.display_name || a).localeCompare(String(entities[b]?.display_name || b)));
      document.getElementById('graph').innerHTML = parentIds.map(parentId => {{
        const parent = entities[parentId];
        const children = data.children_by_parent[parentId] || [];
        return `<div class="node-row">
          ${{nodeCard(parent, null, 'parent')}}
          <div class="children">${{children.map(item => nodeCard(item.entity, item.edge)).join('')}}</div>
        </div>`;
      }}).join('');
      document.getElementById('entityList').innerHTML = data.entities
        .slice()
        .sort((a, b) => (a.entity_type + a.display_name).localeCompare(b.entity_type + b.display_name))
        .map(entity => nodeCard(entity, null, 'entity'))
        .join('');
      renderTree();
      document.getElementById('globalTimeline').innerHTML = renderTimeline(data.knowledge?.global_timeline || [], 28);
      renderDetail(selectedEntityId);
      bindSelection();
    }}
    render();
  </script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a Logo_v3 graph dashboard.")
    parser.add_argument("--graph-root", required=True, help="Path to data/graphs/<graph_id>")
    parser.add_argument("--output-dir", help="Output directory; defaults to <graph-root>/dashboard")
    args = parser.parse_args()

    graph_root = Path(args.graph_root)
    output_dir = Path(args.output_dir) if args.output_dir else graph_root / "dashboard"
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = build_payload(graph_root)
    (output_dir / "index.html").write_text(render_html(payload), encoding="utf-8")
    (output_dir / "payload.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(output_dir / "index.html"), "entities": len(payload["entities"])}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
