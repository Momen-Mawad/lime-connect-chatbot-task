from __future__ import annotations

import hashlib

from src.ingest.chunker import chunk_page
from src.ingest.scraper import ScrapedPage
from src.schemas.models import LanguageCode, SourceType


def test_hierarchical_chunker_preserves_tables_and_parent_context() -> None:
    """Markdown tables never split mid-row and every chunk carries breadcrumbs & SHA-256."""
    table_rows = "\n".join(
        f"| Channel {idx} | {idx * 10} MB | Supported format MP4 H.264/AAC |"
        for idx in range(1, 22)
    )
    markdown = (
        "# Channel Limits\n\n"
        "Lime Connect supports media attachments across messaging channels.\n\n"
        "## WhatsApp\n\n"
        "### File Sizes\n\n"
        "| Feature | Max Size | Notes |\n"
        "| --- | --- | --- |\n"
        f"{table_rows}\n\n"
        "Use the Widget Editor to toggle upload permissions for your team."
    )
    page = ScrapedPage(
        url="https://docs.lime-connect.com/en/channels/whatsapp-limits",
        source=SourceType.DOCS,
        language=LanguageCode.EN,
        title="Channel Limits",
        markdown=markdown,
    )

    chunks = chunk_page(
        page,
        parent_max_words=1050,
        child_target_words=60,
        child_max_words=80,
        overlap_words=10,
    )

    assert len(chunks) >= 2
    parent_ids = {c.parent_id for c in chunks}
    assert len(parent_ids) == 1

    table_chunks = [c for c in chunks if "| Channel " in c.text]
    assert len(table_chunks) >= 2

    for chunk in chunks:
        assert chunk.text.startswith("[Breadcrumb: ")
        assert chunk.parent_text.startswith("[Breadcrumb: ")
        assert len(chunk.parent_id) >= 8
        assert chunk.content_hash == hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()
        assert "WhatsApp" in chunk.parent_text

    for table_chunk in table_chunks:
        lines = [line for line in table_chunk.text.splitlines() if line.startswith("|")]
        assert lines[0] == "| Feature | Max Size | Notes |"
        assert lines[1] == "| --- | --- | --- |"
        for row in lines:
            assert row.endswith("|")
            assert row.count("|") == 4
