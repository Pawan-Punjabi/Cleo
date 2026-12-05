"""Keyless-first web image/text search for the studio agent.

Gives the agent live visual data for unpredictable asks ("show competitor
posters", "moodboard inspiration", "what does the category leader's ad look
like"). Providers are tried as a fallback chain until one returns results:

- ``duckduckgo`` — keyless scrape (no API key); some networks get an
  anti-bot challenge, in which case the chain moves on.
- ``openverse`` — keyless CC image index (api.openverse.org); sparse for
  commercial subjects but always real, query-matching results.
- ``bing-scrape`` — keyless Bing images HTML scrape; some networks are
  served decoy trending grids, in which case results may be off-topic.
- ``bing`` — official Bing Image Search API; requires ``CLEO_BING_API_KEY``
  and is the reliable option when set.

``CLEO_IMAGE_SEARCH_PROVIDER`` pins the FIRST provider tried; the chain
always continues with the remaining keyless providers when it comes up empty.
Text search uses DuckDuckGo instant answers, falling back to a Wikipedia
summary (Wikimedia blocks non-browser user agents, so we send a real one).

Never raises: any provider failure, timeout, or unexpected payload yields an
empty list and the caller degrades (tool failure → summary without images).
Results are cached per query for ``CACHE_TTL_SECONDS``.
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
import threading
import time
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 900
HTTP_TIMEOUT = 8.0
DEFAULT_COUNT = 6
MAX_COUNT = 12

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_WIKI_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 CleoStudio/1.0"
)

# Image provider chain order. The configured provider is moved to the front.
_IMAGE_CHAIN = ("duckduckgo", "openverse", "bing-scrape", "bing")

_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_cache_lock = threading.Lock()


def _provider() -> str:
    """The FIRST provider tried; the chain falls through the rest."""
    configured = (os.getenv("CLEO_IMAGE_SEARCH_PROVIDER") or "duckduckgo").strip().lower()
    if configured not in _IMAGE_CHAIN:
        configured = "duckduckgo"
    return configured


def _chain() -> list[str]:
    first = _provider()
    return [first] + [p for p in _IMAGE_CHAIN if p != first]


def _cached(key: str) -> Optional[list[dict[str, Any]]]:
    with _cache_lock:
        hit = _cache.get(key)
    if not hit:
        return None
    stamp, value = hit
    if time.time() - stamp > CACHE_TTL_SECONDS:
        return None
    return value


def _store(key: str, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
    with _cache_lock:
        if len(_cache) > 128:
            _cache.clear()
        _cache[key] = (time.time(), value)
    return value


def _clean_images(raw: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        url = str(item.get("image") or item.get("url") or "").strip()
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        entry: dict[str, Any] = {"url": url}
        title = " ".join(str(item.get("title") or "").split())[:120]
        if title:
            entry["title"] = title
        source = str(item.get("source") or item.get("source_url") or "").strip()
        if source.startswith(("http://", "https://")):
            entry["source_url"] = source
        out.append(entry)
        if len(out) >= count:
            break
    return out


# --------------------------------------------------------------------------- #
# providers
# --------------------------------------------------------------------------- #

def _ddg_vqd(query: str, client: httpx.Client) -> Optional[str]:
    try:
        res = client.get(
            "https://duckduckgo.com/",
            params={"q": query},
            headers={"User-Agent": _UA},
        )
        match = re.search(r'vqd=["\']?([\dA-Za-z_-]+)["\']?', res.text)
        return match.group(1) if match else None
    except Exception as exc:
        logger.warning("DuckDuckGo vqd fetch failed: %s", type(exc).__name__)
        return None


def _ddg_images(query: str, count: int) -> list[dict[str, Any]]:
    with httpx.Client(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
        vqd = _ddg_vqd(query, client)
        if not vqd:
            return []
        try:
            res = client.get(
                "https://duckduckgo.com/i.js",
                params={
                    "l": "us-en",
                    "o": "json",
                    "q": query,
                    "vqd": vqd,
                    "f": ",,,,",
                    "p": "1",
                },
                headers={"User-Agent": _UA, "Referer": "https://duckduckgo.com/"},
            )
            payload = res.json()
        except Exception as exc:
            logger.warning("DuckDuckGo image search failed: %s", type(exc).__name__)
            return []
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        return []
    return _clean_images(results, count)


def _openverse_images(query: str, count: int) -> list[dict[str, Any]]:
    """Keyless CC image index — real query-matching results, no key needed."""
    try:
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            res = client.get(
                "https://api.openverse.org/v1/images/",
                params={"q": query, "page_size": min(count, 20), "license_type": "all"},
                headers={"User-Agent": _UA},
            )
            payload = res.json()
    except Exception as exc:
        logger.warning("Openverse image search failed: %s", type(exc).__name__)
        return []
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        return []
    return _clean_images(
        [
            {
                "image": item.get("url"),
                "title": item.get("title"),
                "source": (item.get("foreign_landing_url") or ""),
            }
            for item in results
            if isinstance(item, dict)
        ],
        count,
    )


def _bing_scrape_images(query: str, count: int) -> list[dict[str, Any]]:
    """Keyless Bing images scrape. Caution: bot-detected clients are served
    decoy trending grids; results may be off-topic on such networks."""
    try:
        with httpx.Client(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
            res = client.get(
                "https://www.bing.com/images/async",
                params={
                    "q": query,
                    "async": "content",
                    "first": "0",
                    "adlt": "moderate",
                    "count": "35",
                },
                headers={
                    "User-Agent": _UA,
                    "Accept-Language": "en-US,en;q=0.9",
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
            text = res.text
    except Exception as exc:
        logger.warning("Bing scrape failed: %s", type(exc).__name__)
        return []
    attrs = re.findall(r'class="iusc"[^>]*m="(.*?)"', text)
    attrs += re.findall(r'm="(.*?)"[^>]*class="iusc"', text)
    items: list[dict[str, Any]] = []
    for raw in attrs:
        try:
            data = json.loads(html.unescape(raw))
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            items.append(
                {"image": data.get("murl"), "title": data.get("t"), "source": data.get("purl") or ""}
            )
    return _clean_images(items, count)


def _bing_api_images(query: str, count: int) -> list[dict[str, Any]]:
    key = (os.getenv("CLEO_BING_API_KEY") or "").strip()
    if not key:
        logger.warning("CLEO_IMAGE_SEARCH_PROVIDER=bing but CLEO_BING_API_KEY is missing.")
        return []
    try:
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            res = client.get(
                "https://api.bing.microsoft.com/v7.0/images/search",
                params={"q": query, "count": count, "safeSearch": "Moderate"},
                headers={"Ocp-Apim-Subscription-Key": key},
            )
            payload = res.json()
    except Exception as exc:
        logger.warning("Bing image search failed: %s", type(exc).__name__)
        return []
    value = payload.get("value") if isinstance(payload, dict) else None
    if not isinstance(value, list):
        return []
    return _clean_images(
        [
            {
                "image": item.get("contentUrl"),
                "title": item.get("name"),
                "source": (item.get("hostPageUrl") or ""),
            }
            for item in value
            if isinstance(item, dict)
        ],
        count,
    )


def search_images(query: str, count: int = DEFAULT_COUNT) -> list[dict[str, Any]]:
    """Public entry: chained providers, cached, never raises.

    Providers are tried in order until one returns results; ``bing`` (API) is
    skipped without a key. At most three providers are tried per query.
    """
    query = " ".join(str(query or "").split())[:200]
    count = max(1, min(int(count or DEFAULT_COUNT), MAX_COUNT))
    if not query:
        return []
    cache_key = f"img::{query.lower()}::{count}"
    hit = _cached(cache_key)
    if hit is not None:
        return hit
    found: list[dict[str, Any]] = []
    tried = 0
    for provider in _chain():
        if tried >= 3:
            break
        if provider == "bing" and not (os.getenv("CLEO_BING_API_KEY") or "").strip():
            continue
        tried += 1
        try:
            if provider == "bing":
                found = _bing_api_images(query, count)
            elif provider == "openverse":
                found = _openverse_images(query, count)
            elif provider == "bing-scrape":
                found = _bing_scrape_images(query, count)
            else:
                found = _ddg_images(query, count)
        except Exception as exc:  # defensive: providers must never fail a turn
            logger.warning("Image search provider %s crashed: %s", provider, type(exc).__name__)
            found = []
        if found:
            break
    return _store(cache_key, found)


def _wiki_summary(query: str) -> list[dict[str, str]]:
    """Wikipedia intro extract — dependable keyless fallback for entity-style
    questions. Wikimedia 403s non-browser user agents, hence the browser UA."""
    title = " ".join(str(query or "").split())[:200]
    if not title:
        return []
    try:
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            res = client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "prop": "extracts",
                    "exintro": "1",
                    "explaintext": "1",
                    "redirects": "1",
                    "format": "json",
                    "titles": title,
                },
                headers={"User-Agent": _WIKI_UA},
            )
            payload = res.json()
    except Exception as exc:
        logger.warning("Wikipedia summary failed: %s", type(exc).__name__)
        return []
    pages = (payload.get("query") or {}).get("pages") if isinstance(payload, dict) else None
    if not isinstance(pages, dict):
        return []
    for page in pages.values():
        if not isinstance(page, dict):
            continue
        extract = " ".join(str(page.get("extract") or "").split())
        if extract:
            return [
                {
                    "text": extract[:400],
                    "source": f"https://en.wikipedia.org/wiki/{page.get('title', title)}",
                }
            ]
    return []


def search_text(query: str, count: int = 4) -> list[dict[str, str]]:
    """Short factual snippets: DuckDuckGo instant answers, then Wikipedia."""
    query = " ".join(str(query or "").split())[:200]
    count = max(1, min(int(count or 4), 8))
    if not query:
        return []
    cache_key = f"txt::{query.lower()}::{count}"
    hit = _cached(cache_key)
    if hit is not None:
        return hit
    found: list[dict[str, str]] = []
    try:
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            res = client.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_redirect": "1", "no_html": "1"},
                headers={"User-Agent": _UA},
            )
            payload = res.json()
        abstract = " ".join(str(payload.get("AbstractText") or "").split())
        if abstract:
            found.append({"text": abstract[:400], "source": str(payload.get("AbstractURL") or "")})
        topics = payload.get("RelatedTopics") or []
        if isinstance(topics, list):
            for topic in topics:
                if len(found) >= count:
                    break
                if not isinstance(topic, dict):
                    continue
                text = " ".join(str(topic.get("Text") or "").split())
                if text:
                    found.append({"text": text[:300], "source": str(topic.get("FirstURL") or "")})
    except Exception as exc:
        logger.warning("Text search failed: %s", type(exc).__name__)
        return []
    if not found:
        found = _wiki_summary(query)[:count]
    return _store(cache_key, found)
