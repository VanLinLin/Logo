from __future__ import annotations

import argparse
import json
from pathlib import Path

from .pipeline import CompanyBrandKnowledgePipeline
from .runtime import repo_root


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Logo_v2 company brand knowledge-base scaffold")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init-company", help="Create a company workspace from a seed file")
    init_parser.add_argument("--seed", required=True, help="Path to a company seed JSON file")

    plan_parser = subparsers.add_parser("plan-company", help="Show the planned research tasks for a company seed")
    plan_parser.add_argument("--seed", required=True, help="Path to a company seed JSON file")

    run_parser = subparsers.add_parser("run-company", help="Run the minimally complete v2 company pipeline")
    run_parser.add_argument("--seed", required=True, help="Path to a company seed JSON file")
    run_parser.add_argument(
        "--max-brands",
        type=int,
        default=0,
        help="Optional cap on the number of brands to research; 0 means no cap",
    )

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    pipeline = CompanyBrandKnowledgePipeline(repo_root())
    seed = pipeline.load_seed(Path(args.seed))

    if args.command == "init-company":
        result = pipeline.init_company_workspace(seed)
    elif args.command == "plan-company":
        result = pipeline.plan_company_research(seed)
    elif args.command == "run-company":
        max_brands = None if args.max_brands == 0 else max(1, args.max_brands)
        result = pipeline.run_company_pipeline(seed, max_brands=max_brands)
    else:
        parser.error(f"Unsupported command: {args.command}")
        return 2

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
