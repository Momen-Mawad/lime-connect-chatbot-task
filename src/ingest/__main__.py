from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

from src.ingest.indexer import run_ingestion


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest Lime Connect FAQ & Docs into the embedded hybrid index."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional max number of sitemap URLs to scrape (for smoke testing).",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Override target DATA_DIR from environment settings.",
    )
    return parser.parse_args()


def main() -> None:
    """CLI entrypoint for `python -m src.ingest`."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = _parse_args()
    summary = asyncio.run(
        run_ingestion(limit=args.limit, data_dir_override=args.data_dir),
    )
    print(
        f"Ingestion complete: pages={summary.pages_scraped} "
        f"(en={summary.en_pages}, de={summary.de_pages}), "
        f"chunks={summary.total_chunks}, fts={summary.fts_count}, vector={summary.vector_count}, "
        f"tokens={summary.prompt_tokens}, cost_usd=${summary.estimated_cost_usd:.6f}, "
        f"release={summary.release_dir}"
    )
    for hit in summary.smoke_hits:
        print(f"  Smoke [{hit.language.value}] {hit.query!r} -> {hit.top_title} ({hit.top_url})")


if __name__ == "__main__":
    main()
