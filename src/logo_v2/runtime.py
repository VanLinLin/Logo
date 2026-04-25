from __future__ import annotations

import sys
from pathlib import Path


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def ensure_local_crawl4ai_path() -> Path:
    """
    Reuse the shared local crawl4ai repo via symlink without copying its source.
    """
    root = repo_root()
    crawl4ai_repo = root / "crawl4ai"
    if crawl4ai_repo.exists():
        path_str = str(crawl4ai_repo)
        if path_str not in sys.path:
            sys.path.insert(0, path_str)
    return crawl4ai_repo


def logo_v1_root() -> Path:
    return repo_root().parent / "Logo_v1"


def logo_python() -> Path:
    return Path("/mnt/disk8t/conda-envs/logo/bin/python")
