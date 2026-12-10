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


def test_chunker_splits_top_level_h1_sections_cleanly() -> None:
    """Distinct H1 sections like Routing, Data privacy, and Advanced stay separate."""
    filler = " ".join(["word"] * 45)
    markdown = (
        f"# Routing\n\n{filler}\n\n"
        f"# Data privacy\n\n{filler}\n\n"
        "# Advanced\n\nSet a time after which conversations are considered inactive and ended."
    )
    page = ScrapedPage(
        url="https://docs.lime-connect.com/setup/widget-setup/widget-editor",
        source=SourceType.DOCS,
        language=LanguageCode.EN,
        title="Widget Editor",
        markdown=markdown,
    )
    chunks = chunk_page(page)
    advanced_chunks = [c for c in chunks if "considered inactive and ended" in c.text]
    assert len(advanced_chunks) == 1
    assert advanced_chunks[0].section_path == "Advanced"


def test_scraper_filters_non_en_de_pages_and_detects_german_slug() -> None:
    """Scraper rejects ES/FR/IT/NL/PT pages even without /es/ prefix and tags German slugs."""
    from src.ingest.scraper import _is_supported_locale_url, parse_notaku_page

    assert not _is_supported_locale_url(
        "https://docs.lime-connect.com/userlike-is-now-lime-connect/informacion-en-espanol"
    )
    assert not _is_supported_locale_url(
        "https://docs.lime-connect.com/userlike-is-now-lime-connect/informations-en-francais"
    )
    assert _is_supported_locale_url(
        "https://docs.lime-connect.com/userlike-is-now-lime-connect/informationen-in-deutsch"
    )

    spanish_html = (
        "<html><head><title>Información en español</title></head>"
        "<body><main><h1>Preguntas frecuentes sobre el cambio de marca</h1>"
        "<p>Hemos cambiado de marca para ofrecer una mejor experiencia a nuestros clientes.</p>"
        "</main></body></html>"
    )
    assert (
        parse_notaku_page(
            "https://docs.lime-connect.com/userlike-is-now-lime-connect/custom-es-page",
            spanish_html,
        )
        is None
    )

    german_html = (
        "<html><head><title>Informationen in Deutsch</title></head>"
        "<body><main><h1>Rebranding FAQ</h1>"
        "<p>Wir haben ein Rebranding durchgeführt und heißen jetzt Lime Connect.</p>"
        "</main></body></html>"
    )
    de_page = parse_notaku_page(
        "https://docs.lime-connect.com/userlike-is-now-lime-connect/informationen-in-deutsch",
        german_html,
    )
    assert de_page is not None
    assert de_page.language == LanguageCode.DE
