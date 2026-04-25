from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any, Dict


async def crawl_page(url: str, timeout: int) -> Dict[str, Any]:
    try:
        from crawl4ai import AsyncWebCrawler  # type: ignore
    except Exception as exc:
        return {"ok": False, "error": f"import_failed:{type(exc).__name__}:{exc}"}

    try:
        async with AsyncWebCrawler() as crawler:
            result = await asyncio.wait_for(crawler.arun(url=url), timeout=timeout)
    except asyncio.TimeoutError:
        return {"ok": False, "error": f"timeout:{timeout}s"}
    except Exception as exc:
        return {"ok": False, "error": f"crawl_failed:{type(exc).__name__}:{exc}"}

    return {
        "ok": True,
        "url": url,
        "title": getattr(result, "title", None),
        "html": getattr(result, "html", None) or getattr(result, "cleaned_html", None),
        "markdown": str(getattr(result, "markdown", "") or ""),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch one page with crawl4ai and write JSON output.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--timeout", type=int, default=18)
    args = parser.parse_args()

    payload = asyncio.run(crawl_page(args.url, args.timeout))
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
