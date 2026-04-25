from __future__ import annotations

import argparse
import json
from pathlib import Path

from .pipeline import CompanyBrandKnowledgePipeline
from .runtime import repo_root


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Logo_v3 brand graph knowledge-base scaffold")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init-company", help="Create a company workspace from a seed file")
    init_parser.add_argument("--seed", required=True, help="Path to a company seed JSON file")

    plan_parser = subparsers.add_parser("plan-company", help="Show the planned research tasks for a company seed")
    plan_parser.add_argument("--seed", required=True, help="Path to a company seed JSON file")

    run_parser = subparsers.add_parser("run-company", help="Run the minimally complete v3 company pipeline")
    run_parser.add_argument("--seed", required=True, help="Path to a company seed JSON file")
    run_parser.add_argument(
        "--max-brands",
        type=int,
        default=0,
        help="Optional cap on the number of brands to research; 0 means no cap",
    )

    graph_parser = subparsers.add_parser("run-graph", help="Build a v3 entity graph from a company seed/workspace")
    graph_parser.add_argument("--seed", required=True, help="Path to a company or graph seed JSON file")
    graph_parser.add_argument(
        "--max-brands",
        type=int,
        default=0,
        help="Optional cap if the company baseline must be refreshed; 0 means no cap",
    )
    graph_parser.add_argument(
        "--refresh-company",
        action="store_true",
        help="Rerun the company baseline before building the graph",
    )

    verify_parser = subparsers.add_parser("verify-graph", help="Verify candidate/seeded v3 graph nodes with web sources")
    verify_parser.add_argument("--seed", required=True, help="Path to a company or graph seed JSON file")
    verify_parser.add_argument("--limit", type=int, default=0, help="Optional number of graph entities to verify; 0 means all targets")
    verify_parser.add_argument(
        "--entity-id",
        action="append",
        default=None,
        help="Verify only this entity id; can be passed multiple times",
    )

    knowledge_parser = subparsers.add_parser("build-knowledge", help="Build the linked v3 knowledge pack")
    knowledge_parser.add_argument("--seed", required=True, help="Path to a company or graph seed JSON file")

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
    elif args.command == "run-graph":
        max_brands = None if args.max_brands == 0 else max(1, args.max_brands)
        result = pipeline.run_graph_pipeline(
            seed,
            max_brands=max_brands,
            refresh_company=args.refresh_company,
        )
    elif args.command == "verify-graph":
        limit = None if args.limit == 0 else max(1, args.limit)
        result = pipeline.verify_graph_pipeline(seed, limit=limit, entity_ids=args.entity_id)
    elif args.command == "build-knowledge":
        result = pipeline.build_knowledge_pack_pipeline(seed)
    else:
        parser.error(f"Unsupported command: {args.command}")
        return 2

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
