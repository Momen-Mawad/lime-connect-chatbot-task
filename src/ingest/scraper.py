from __future__ import annotations

import asyncio
import json
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, NavigableString, PageElement, Tag
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from src.schemas.models import LanguageCode, SourceType

logger = logging.getLogger(__name__)

FAQ_SITEMAP_URL = "https://faq.lime-connect.com/sitemap.xml"
DOCS_SITEMAP_URL = "https://docs.lime-connect.com/sitemap.xml"

_EXCLUDED_LOCALE_PREFIXES: tuple[str, ...] = ("/nl", "/es", "/fr", "/it", "/pt")
_EXCLUDED_SLUG_RE = re.compile(
    r"(?:^|[-_/])(?:espanol|español|francais|français|italiano|nederlands|portugues|português)(?:$|[-_/])",
    re.IGNORECASE,
)
_EXCLUDED_UI_LANG_PREFIXES: tuple[str, ...] = ("es", "fr", "it", "nl", "pt")
_NON_EN_DE_TITLE_RE = re.compile(
    r"\b(?:español|français|italiano|nederlands|português|información|informações|informations|informazioni|informatie)\b",
    re.IGNORECASE,
)
_GERMAN_TITLE_SLUG_RE = re.compile(
    r"(?:^|[-_/])(?:deutsch)(?:$|[-_/])|informationen\s+in\s+deutsch",
    re.IGNORECASE,
)
_URL_STRIP_RE = re.compile(r"https?://\S+")
_ALPHA_WORD_RE = re.compile(r"[a-zA-Záéíóúñçàèìòùäöüß]+")
_NON_EN_DE_STOPWORDS: dict[str, frozenset[str]] = {
    "es": frozenset(
        {
            "que",
            "para",
            "los",
            "las",
            "por",
            "una",
            "como",
            "más",
            "pero",
            "sus",
            "del",
            "sobre",
            "esta",
            "este",
            "nuestra",
            "nuestro",
        }
    ),
    "fr": frozenset(
        {
            "les",
            "des",
            "pour",
            "avec",
            "une",
            "dans",
            "qui",
            "que",
            "sur",
            "vous",
            "nous",
            "est",
            "sont",
            "pas",
            "votre",
            "notre",
        }
    ),
    "it": frozenset(
        {
            "che",
            "per",
            "gli",
            "una",
            "sono",
            "come",
            "della",
            "delle",
            "degli",
            "nella",
            "vostro",
            "nostro",
            "anche",
            "questo",
            "questa",
        }
    ),
    "nl": frozenset(
        {
            "het",
            "een",
            "van",
            "voor",
            "met",
            "zijn",
            "naar",
            "niet",
            "ook",
            "dat",
            "deze",
            "jouw",
            "onze",
            "kunnen",
            "worden",
        }
    ),
    "pt": frozenset(
        {
            "para",
            "que",
            "uma",
            "como",
            "mais",
            "seus",
            "suas",
            "dos",
            "das",
            "você",
            "nossa",
            "nosso",
            "sobre",
            "pelo",
            "pela",
        }
    ),
}
_EN_DE_CORE_WORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "is",
        "are",
        "for",
        "with",
        "you",
        "your",
        "can",
        "to",
        "der",
        "die",
        "das",
        "und",
        "ist",
        "sind",
        "für",
        "mit",
        "sie",
        "können",
    }
)
_SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
_TITLE_SUFFIX_RE = re.compile(r"\s*[|\-–]\s*(?:Lime Connect|Userlike).*$", re.IGNORECASE)
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")


class _TransientFetchError(Exception):
    """Raised on transient HTTP status codes (429 / 5xx) to trigger retry."""


@dataclass(frozen=True)
class ScrapedPage:
    """Clean Markdown representation of a single Notaku FAQ or Docs page."""

    url: str
    source: SourceType
    language: LanguageCode
    title: str
    markdown: str


def _is_supported_locale_url(url: str) -> bool:
    """Return True for EN and DE URLs; exclude nl/es/fr/it/pt locales and slugs."""
    path = urlparse(url).path.rstrip("/") or "/"
    for prefix in _EXCLUDED_LOCALE_PREFIXES:
        if path == prefix or path.startswith(f"{prefix}/"):
            return False
    return _EXCLUDED_SLUG_RE.search(path) is None


def _is_non_en_de_page(title: str, body_md: str, ui_lang: str) -> bool:
    """Detect Spanish, French, Italian, Dutch, or Portuguese pages by metadata, title, or text."""
    lowered_ui = ui_lang.strip().lower()
    if any(
        lowered_ui == code or lowered_ui.startswith(f"{code}-") or lowered_ui.startswith(f"{code}_")
        for code in _EXCLUDED_UI_LANG_PREFIXES
    ):
        return True
    if _NON_EN_DE_TITLE_RE.search(title) or _NON_EN_DE_TITLE_RE.search(body_md[:300]):
        return True

    stripped_body = _URL_STRIP_RE.sub(" ", f"{title}\n{body_md[:2500]}").lower()
    words = _ALPHA_WORD_RE.findall(stripped_body)
    if len(words) < 12:
        return False

    en_de_hits = sum(1 for w in words if w in _EN_DE_CORE_WORDS)
    min_hits = 4 if len(words) < 30 else 8
    for stopwords in _NON_EN_DE_STOPWORDS.values():
        hits = sum(1 for w in words if w in stopwords)
        if hits >= min_hits and hits / len(words) >= 0.08 and hits > en_de_hits:
            return True
    return False


def _infer_source_and_language(
    url: str,
    ui_lang: str = "",
    title: str = "",
) -> tuple[SourceType, LanguageCode]:
    """Infer source domain and EN/DE language from URL path, title, and metadata."""
    parsed = urlparse(url)
    source = SourceType.FAQ if "faq." in parsed.netloc else SourceType.DOCS
    path = parsed.path.rstrip("/")
    if (
        path == "/de"
        or path.startswith("/de/")
        or ui_lang.lower().startswith("de")
        or _GERMAN_TITLE_SLUG_RE.search(path) is not None
        or _GERMAN_TITLE_SLUG_RE.search(title) is not None
    ):
        return source, LanguageCode.DE
    return source, LanguageCode.EN


def _parse_sitemap_urls(xml_text: str) -> list[str]:
    """Extract and filter EN/DE URLs from a Notaku XML sitemap."""
    root = ET.fromstring(xml_text)
    seen: set[str] = set()
    urls: list[str] = []
    for loc in root.findall(".//sm:loc", _SITEMAP_NS):
        if not loc.text:
            continue
        url = loc.text.strip()
        if not url or url in seen or not _is_supported_locale_url(url):
            continue
        seen.add(url)
        urls.append(url)
    return urls


def _clean_inline_whitespace(text: str) -> str:
    return _MULTI_SPACE_RE.sub(" ", text.replace("\xa0", " "))


def _render_inline(node: PageElement, base_url: str) -> str:
    """Render inline HTML nodes (links, bold, italic, code) to Markdown."""
    if isinstance(node, NavigableString):
        return _clean_inline_whitespace(str(node))
    if not isinstance(node, Tag):
        return ""

    tag = node.name.lower()
    if tag in {"script", "style", "svg", "noscript"}:
        return ""
    if tag == "br":
        return "\n"
    if tag == "code":
        code_text = node.get_text()
        return f"`{code_text}`" if code_text else ""

    inner = "".join(_render_inline(child, base_url) for child in node.children)
    if tag == "a":
        return _format_link(node, inner, base_url)
    if tag in {"b", "strong"}:
        return _wrap_emphasis(inner, "**")
    if tag in {"i", "em"}:
        return _wrap_emphasis(inner, "*")
    return inner


def _wrap_emphasis(text: str, marker: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    lead = " " if text[:1].isspace() else ""
    trail = " " if text[-1:].isspace() else ""
    return f"{lead}{marker}{stripped}{marker}{trail}"


def _format_link(tag: Tag, label: str, base_url: str) -> str:
    text = label.strip()
    href_raw = tag.get("href")
    href = href_raw.strip() if isinstance(href_raw, str) else ""
    if not href or href.startswith("#") or href.startswith("javascript:"):
        return text
    abs_url = urljoin(base_url, href)
    if not text:
        return abs_url
    if text == abs_url:
        return abs_url
    return f"[{text}]({abs_url})"


def _format_table(table: Tag, base_url: str) -> str:
    """Convert an HTML table into a single-line-per-row Markdown table."""
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = tr.find_all(["th", "td"], recursive=False)
        if not cells:
            cells = tr.find_all(["th", "td"])
        row_values: list[str] = []
        for cell in cells:
            raw = _render_inline(cell, base_url)
            cleaned = " ".join(raw.split()).replace("|", "\\|")
            row_values.append(cleaned)
        if any(row_values):
            rows.append(row_values)

    if not rows:
        return ""

    col_count = max(len(r) for r in rows)
    normalized = [r + [""] * (col_count - len(r)) for r in rows]
    lines = ["| " + " | ".join(normalized[0]) + " |", "| " + " | ".join(["---"] * col_count) + " |"]
    for row in normalized[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _format_list(list_tag: Tag, base_url: str, ordered: bool, indent: int = 0) -> str:
    """Convert <ul>/<ol> elements (including nested lists) into Markdown."""
    lines: list[str] = []
    prefix_space = "  " * indent
    items = list_tag.find_all("li", recursive=False)
    for idx, li in enumerate(items, start=1):
        bullet = f"{idx}." if ordered else "-"
        inline_parts: list[str] = []
        nested_blocks: list[str] = []
        for child in li.children:
            if isinstance(child, Tag) and child.name.lower() in {"ul", "ol"}:
                nested = _format_list(
                    child,
                    base_url,
                    ordered=child.name.lower() == "ol",
                    indent=indent + 1,
                )
                if nested:
                    nested_blocks.append(nested)
            else:
                inline_parts.append(_render_inline(child, base_url))
        item_text = " ".join("".join(inline_parts).split())
        if item_text:
            lines.append(f"{prefix_space}{bullet} {item_text}")
        lines.extend(nested_blocks)
    return "\n".join(lines)


def _format_callout(div: Tag, base_url: str) -> str:
    icon_el = div.find(class_="notion-page-icon")
    icon = icon_el.get_text(strip=True) if isinstance(icon_el, Tag) else ""
    text_el = div.find(class_="notion-callout-text")
    content = (
        _extract_blocks(text_el, base_url)
        if isinstance(text_el, Tag)
        else _render_inline(div, base_url)
    )
    cleaned = "\n".join(f"> {line}" if line else ">" for line in content.strip().splitlines())
    if icon and cleaned.startswith("> "):
        return f"> {icon} {cleaned[2:]}"
    return cleaned


def _extract_heading(tag: Tag) -> str:
    level = min(int(tag.name[1]), 4)
    text = " ".join(tag.get_text(" ", strip=True).split())
    return f"{'#' * level} {text}" if text else ""


def _extract_code_block(tag: Tag) -> str:
    code_text = tag.get_text().strip("\n")
    return f"```\n{code_text}\n```" if code_text else ""


def _is_container_div(tag: Tag) -> bool:
    classes = set(tag.get("class") or [])
    if classes & {"notion-row", "notion-column", "notion-text-children", "notion-page-content"}:
        return True
    return bool(tag.find(["h1", "h2", "h3", "h4", "table", "ul", "ol", "pre", "blockquote"]))


def _format_blockquote(tag: Tag, base_url: str) -> str:
    text = " ".join(_render_inline(tag, base_url).split())
    return f"> {text}" if text else ""


def _format_simple_block(child: Tag, name: str, base_url: str) -> str | None:
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        return _extract_heading(child)
    if name == "table":
        return _format_table(child, base_url)
    if name in {"ul", "ol"}:
        return _format_list(child, base_url, ordered=(name == "ol"))
    if name == "pre":
        return _extract_code_block(child)
    if name == "hr":
        return "---"
    if name == "blockquote":
        return _format_blockquote(child, base_url)
    return None


def _format_block(child: Tag, base_url: str) -> str:
    """Convert a single block-level HTML element into Markdown."""
    name = child.name.lower()
    classes = set(child.get("class") or [])

    if name in {"script", "style", "nav", "footer", "aside", "figure", "noscript"}:
        return ""
    if "notion-blank" in classes:
        return ""
    simple = _format_simple_block(child, name, base_url)
    if simple is not None:
        return simple
    if "notion-callout" in classes:
        return _format_callout(child, base_url)
    if name == "div" and _is_container_div(child):
        return _extract_blocks(child, base_url)
    return _format_text_block(child, base_url)


def _format_text_block(child: Tag, base_url: str) -> str:
    children_box = child.find(class_="notion-text-children", recursive=False)
    if isinstance(children_box, Tag):
        children_box.extract()
        lead = " ".join(_render_inline(child, base_url).split())
        nested = _extract_blocks(children_box, base_url)
        parts = [p for p in (lead, nested) if p]
        return "\n\n".join(parts)

    rendered = _render_inline(child, base_url)
    lines = [" ".join(line.split()) for line in rendered.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _extract_blocks(container: Tag, base_url: str) -> str:
    """Recursively convert child block elements inside a container to Markdown."""
    blocks: list[str] = []
    for child in container.children:
        if isinstance(child, NavigableString):
            text = " ".join(str(child).split())
            if text:
                blocks.append(text)
            continue
        if not isinstance(child, Tag):
            continue
        block = _format_block(child, base_url)
        if block:
            blocks.append(block)
    return "\n\n".join(blocks)


def _extract_next_data(soup: BeautifulSoup) -> dict[str, object]:
    script = soup.find("script", id="__NEXT_DATA__")
    if not isinstance(script, Tag) or not script.string:
        return {}
    try:
        parsed = json.loads(script.string)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    props = parsed.get("props")
    if not isinstance(props, dict):
        return {}
    page_props = props.get("pageProps")
    return page_props if isinstance(page_props, dict) else {}


def _strip_noise_elements(root: Tag) -> None:
    for selector in ("nav", "footer", "aside", "[role='navigation']", "[class*='helpful']"):
        for el in root.select(selector):
            el.decompose()


def parse_notaku_page(url: str, html: str) -> ScrapedPage | None:
    """Parse a Notaku FAQ/Docs HTML document into clean structured Markdown."""
    soup = BeautifulSoup(html, "lxml")
    page_props = _extract_next_data(soup)

    if page_props.get("forbidden") or page_props.get("passwordProtected"):
        return None

    raw_title = page_props.get("title")
    title = raw_title.strip() if isinstance(raw_title, str) else ""
    if not title:
        h1 = soup.find("h1")
        if h1:
            title = " ".join(h1.get_text(" ", strip=True).split())
    if not title and soup.title and soup.title.string:
        title = _TITLE_SUFFIX_RE.sub("", soup.title.string).strip()
    if not title or title == "404":
        return None

    content_root = soup.find("main") or soup.find("article") or soup.body
    if not isinstance(content_root, Tag):
        return None

    _strip_noise_elements(content_root)
    body_md = _extract_blocks(content_root, base_url=url)
    body_md = _MULTI_BLANK_RE.sub("\n\n", body_md).strip()
    if len(body_md) < 25:
        return None

    ui_lang = page_props.get("userInterfaceLanguage")
    ui_lang_str = ui_lang if isinstance(ui_lang, str) else ""
    if _is_non_en_de_page(title, body_md, ui_lang_str):
        return None

    markdown = body_md if body_md.startswith("# ") else f"# {title}\n\n{body_md}"
    source, language = _infer_source_and_language(url, ui_lang_str, title=title)

    return ScrapedPage(
        url=url,
        source=source,
        language=language,
        title=title[:300],
        markdown=markdown,
    )


@retry(
    stop=stop_after_attempt(6),
    wait=wait_exponential_jitter(initial=1.5, max=20.0),
    retry=retry_if_exception_type((httpx.HTTPError, _TransientFetchError)),
    reraise=True,
)
async def _fetch_text(client: httpx.AsyncClient, url: str) -> tuple[int, str]:
    response = await client.get(url, follow_redirects=True)
    if response.status_code in {429, 500, 502, 503, 504}:
        retry_after = response.headers.get("Retry-After", "")
        if retry_after.isdigit():
            await asyncio.sleep(min(float(retry_after), 15.0))
        raise _TransientFetchError(f"Transient HTTP {response.status_code} for {url}")
    return response.status_code, response.text


def _interleave_lists(lists: list[list[str]]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    max_len = max((len(items) for items in lists), default=0)
    for idx in range(max_len):
        for items in lists:
            if idx < len(items):
                url = items[idx]
                if url not in seen:
                    seen.add(url)
                    ordered.append(url)
    return ordered


async def scrape_all_pages(
    sitemap_urls: tuple[str, ...] = (FAQ_SITEMAP_URL, DOCS_SITEMAP_URL),
    max_concurrency: int = 6,
    limit: int | None = None,
) -> list[ScrapedPage]:
    """Fetch sitemaps and scrape all EN/DE Notaku pages into clean Markdown."""
    headers = {"User-Agent": "LimeConnectChatbotIngestor/1.0 (+https://lime-connect.com)"}
    timeout = httpx.Timeout(25.0, connect=10.0)
    limits = httpx.Limits(
        max_connections=max_concurrency + 4,
        max_keepalive_connections=max_concurrency,
    )

    async with httpx.AsyncClient(headers=headers, timeout=timeout, limits=limits) as client:
        per_sitemap: list[list[str]] = []
        for sitemap_url in sitemap_urls:
            status, xml_text = await _fetch_text(client, sitemap_url)
            if status != 200:
                logger.warning("Failed to fetch sitemap %s (status=%s)", sitemap_url, status)
                continue
            per_sitemap.append(_parse_sitemap_urls(xml_text))

        target_urls = _interleave_lists(per_sitemap)
        if limit is not None and limit > 0:
            target_urls = target_urls[:limit]

        semaphore = asyncio.Semaphore(max_concurrency)

        async def _worker(url: str) -> ScrapedPage | None:
            async with semaphore:
                try:
                    status, html = await _fetch_text(client, url)
                except (httpx.HTTPError, _TransientFetchError) as exc:
                    logger.warning("Skipping %s after retries: %s", url, exc)
                    return None
                if status != 200:
                    return None
                return parse_notaku_page(url, html)

        results = await asyncio.gather(*(_worker(url) for url in target_urls))

    return [page for page in results if page is not None]
