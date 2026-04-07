#!/usr/bin/env python3
"""
Experimental Firecrawl Agent client for brand research.

This script is intentionally separate from brand_data_fetcher.py so the main
baseline workflow stays stable while we evaluate a newer agent-style pipeline.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests


DEFAULT_FIRECRAWL_BASE_URL = "https://api.firecrawl.dev/v2"


def load_schema(schema_path: Optional[str]) -> Optional[Dict[str, Any]]:
    if not schema_path:
        return None
    path = Path(schema_path)
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(args: argparse.Namespace) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "prompt": args.prompt,
    }
    if args.urls:
        payload["urls"] = args.urls
    if args.schema:
        payload["schema"] = load_schema(args.schema)
    if args.model:
        payload["model"] = args.model
    if args.max_credits is not None:
        payload["maxCredits"] = args.max_credits
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run an experimental Firecrawl Agent job.")
    parser.add_argument("--prompt", required=True, help="What the agent should find/extract")
    parser.add_argument("--url", dest="urls", action="append", help="Optional focus URL; repeatable")
    parser.add_argument("--schema", help="Optional JSON schema file path")
    parser.add_argument("--model", default="spark-1-mini", help="Firecrawl agent model name")
    parser.add_argument("--max-credits", type=int, default=100, help="maxCredits for the agent job")
    parser.add_argument("--base-url", default=os.environ.get("FIRECRAWL_BASE_URL", DEFAULT_FIRECRAWL_BASE_URL))
    parser.add_argument("--api-key", default=os.environ.get("FIRECRAWL_API_KEY"))
    parser.add_argument("--output", required=True, help="Output JSON path")
    args = parser.parse_args()

    if not args.api_key:
        print(
            "[error] FIRECRAWL_API_KEY not configured. "
            "Set env var FIRECRAWL_API_KEY or pass --api-key.",
            file=sys.stderr,
        )
        return 1

    payload = build_payload(args)
    headers = {
        "Authorization": f"Bearer {args.api_key}",
        "Content-Type": "application/json",
    }
    response = requests.post(
        f"{args.base_url.rstrip('/')}/agent",
        headers=headers,
        json=payload,
        timeout=300,
    )
    response.raise_for_status()
    data = response.json()

    output_path = Path(args.output)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(output_path), "status": data.get("status")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
