"""OpenAlex client for similar-work discovery and journal metadata."""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from ..cache import cached_json
from ..config import get_contact_email, get_openalex_key
from ..textutil import tokenize
from .http import cache_key, get_json

OPENALEX = "https://api.openalex.org"


def _request(endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
    params = dict(params)
    key = get_openalex_key()
    if key:
        params["api_key"] = key
    email = get_contact_email()
    if email:
        params["mailto"] = email
    url = f"{OPENALEX}/{endpoint.lstrip('/')}"

    def fetch() -> dict[str, Any]:
        return get_json(url, params=params, timeout=35)

    return cached_json("openalex", cache_key(url, params), fetch, ttl_seconds=7 * 24 * 3600)


def short_id(value: str | None) -> str:
    if not value:
        return ""
    return str(value).rstrip("/").split("/")[-1]


def _clean_abstract(inverted: dict[str, list[int]] | None) -> str:
    if not inverted:
        return ""
    positions: list[tuple[int, str]] = []
    for word, spots in inverted.items():
        for spot in spots:
            positions.append((spot, word))
    positions.sort()
    return " ".join(word for _, word in positions)[:500]


def build_search_queries(title: str, abstract: str, keywords: list[str] | None = None) -> list[str]:
    """Build short 2–4 term queries.

    OpenAlex search behaves close to AND across terms: a full 300-word abstract
    or long title often returns zero hits. Short focused queries are more robust,
    then the caller tries the next variant if the first is too narrow.
    """

    title_tokens = [t for t in tokenize(title) if not t.isdigit() and len(t) >= 3]
    kw_tokens = [t for t in tokenize(" ".join(keywords or [])) if not t.isdigit() and len(t) >= 3]
    abstract_counts = Counter(t for t in tokenize(abstract) if not t.isdigit() and len(t) >= 3)
    abstract_top = [token for token, _ in abstract_counts.most_common(12)]

    variants: list[str] = []
    title_unique = list(dict.fromkeys(title_tokens))
    if title_unique:
        variants.append(" ".join(title_unique[:4]))
    if len(title_unique) > 4:
        variants.append(" ".join(title_unique[:3]))
    if kw_tokens:
        variants.append(" ".join(list(dict.fromkeys(kw_tokens))[:3]))
    if abstract_top:
        variants.append(" ".join(abstract_top[:4]))
        variants.append(" ".join(abstract_top[:3]))

    clean: list[str] = []
    for item in variants:
        item = " ".join(item.split())
        if item and item not in clean and len(item.split()) >= 2:
            clean.append(item)
    return clean[:5]


def _search_one(query: str, years: int, per_page: int) -> dict[str, Any]:
    from_date = f"{date.today().year - years}-01-01"
    params = {
        "search": query[:520],
        "filter": f"primary_location.source.type:journal,type:article,from_publication_date:{from_date}",
        "per-page": per_page,
        "select": "id,title,publication_year,language,primary_location,doi",
    }
    payload = _request("works", params)
    venues: dict[str, dict[str, Any]] = {}
    results = payload.get("results", []) if isinstance(payload, dict) else []
    for rank, work in enumerate(results):
        source = (work.get("primary_location") or {}).get("source") or {}
        if not source or source.get("type") != "journal":
            continue
        issn_list = source.get("issn") or []
        if not issn_list and not source.get("issn_l"):
            continue
        sid = short_id(source.get("id"))
        if not sid:
            continue
        weight = 1.0 / ((rank + 1) ** 0.45)
        entry = venues.setdefault(
            sid,
            {
                "openalex_id": sid,
                "display_name": source.get("display_name") or "",
                "issn": list(issn_list or ([source.get("issn_l")] if source.get("issn_l") else [])),
                "issn_l": source.get("issn_l") or "",
                "publisher": source.get("host_organization_name") or "",
                "is_oa": source.get("is_oa"),
                "is_in_doaj": source.get("is_in_doaj"),
                "is_core": source.get("is_core"),
                "is_suspected_hijacked": source.get("is_suspected_hijacked", False),
                "listed_in": source.get("listed_in") or [],
                "match_count": 0,
                "venue_weight": 0.0,
                "evidence_titles": [],
                "example_doi": "",
                "publication_year": None,
            },
        )
        entry["match_count"] += 1
        entry["venue_weight"] += weight
        title = (work.get("title") or "").strip()
        if title and title not in entry["evidence_titles"] and len(entry["evidence_titles"]) < 8:
            entry["evidence_titles"].append(title)
        if not entry["example_doi"] and work.get("doi"):
            entry["example_doi"] = work.get("doi")
            entry["publication_year"] = work.get("publication_year")
    return {
        "sources": venues,
        "total_works": int((payload.get("meta") or {}).get("count") or len(results)),
        "result_count": len(results),
    }


def search_similar_works(
    query_text: str,
    years: int = 6,
    per_page: int = 100,
) -> dict[str, Any]:
    """Find recent works similar to ``query_text`` and aggregate their venues."""

    query = " ".join((query_text or "").split())[:520]
    if not query:
        return {"ok": True, "sources": [], "total_works": 0}
    try:
        one = _search_one(query, years, per_page)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "sources": [], "total_works": 0, "error": str(exc)}
    sources = sorted(one["sources"].values(), key=lambda item: (item["venue_weight"], item["match_count"]), reverse=True)
    return {"ok": True, "sources": sources, "total_works": one["total_works"], "query": query}


def search_similar_works_for_manuscript(
    title: str,
    abstract: str,
    keywords: list[str] | None = None,
    years: int = 6,
    per_page: int = 100,
) -> dict[str, Any]:
    """Try short query variants until enough related recent works are found."""

    queries = build_search_queries(title, abstract, keywords)
    if not queries:
        return {"ok": True, "sources": [], "total_works": 0, "queries": []}
    combined: dict[str, dict[str, Any]] = {}
    total_unique = 0
    used: list[str] = []
    last_error: str | None = None
    result_count = 0
    for query in queries[:3]:
        try:
            one = _search_one(query, years, per_page)
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            continue
        used.append(query)
        result_count = max(result_count, one["result_count"])
        for sid, entry in one["sources"].items():
            if sid in combined:
                target = combined[sid]
                target["match_count"] += entry["match_count"]
                target["venue_weight"] += entry["venue_weight"]
                for title_text in entry["evidence_titles"]:
                    if title_text not in target["evidence_titles"] and len(target["evidence_titles"]) < 8:
                        target["evidence_titles"].append(title_text)
            else:
                combined[sid] = entry
        total_unique = len(combined)
        # Good enough: stop after the first productive query.
        if total_unique >= 12:
            break
    if not used and last_error:
        return {"ok": False, "sources": [], "total_works": 0, "error": last_error, "queries": queries}
    sources = sorted(combined.values(), key=lambda item: (item["venue_weight"], item["match_count"]), reverse=True)
    return {
        "ok": True,
        "sources": sources,
        "total_works": result_count,
        "queries": used,
    }


def _parse_topics(source: dict[str, Any]) -> list[str]:
    topics: list[str] = []
    for topic in source.get("topics") or []:
        name = topic.get("display_name")
        if name and name not in topics:
            topics.append(name)
        if len(topics) >= 12:
            break
    return topics


def get_sources_by_issns(issns: list[str]) -> dict[str, dict[str, Any]]:
    """Batch-fetch full OpenAlex source records by ISSN.

    One request per ~40 ISSNs keeps API cost low. Returns a mapping of every
    ISSN/eISSN to the full source dict.
    """

    clean = [i for i in dict.fromkeys(issns) if i]
    if not clean:
        return {}
    mapping: dict[str, dict[str, Any]] = {}
    for start in range(0, len(clean), 40):
        chunk = clean[start : start + 40]
        params = {
            "filter": "issn:" + "|".join(chunk),
            "per-page": 50,
        }
        try:
            payload = _request("sources", params)
        except Exception:  # noqa: BLE001
            continue
        for source in payload.get("results", []) if isinstance(payload, dict) else []:
            source["_topics"] = _parse_topics(source)
            for issn in source.get("issn") or []:
                mapping[issn] = source
            if source.get("issn_l"):
                mapping.setdefault(source["issn_l"], source)
    return mapping


def source_to_candidate_fields(source: dict[str, Any]) -> dict[str, Any]:
    """Translate a full OpenAlex source record into candidate fields."""

    issn_list = source.get("issn") or []
    issn_l = source.get("issn_l") or ""
    issn = issn_l or (issn_list[0] if issn_list else "")
    eissn = ""
    for candidate in issn_list:
        if candidate != issn:
            eissn = candidate
            break
    apc_usd = source.get("apc_usd")
    if apc_usd is None:
        apc_prices = source.get("apc_prices") or []
        for price in apc_prices:
            if str(price.get("currency", "")).upper() == "USD":
                apc_usd = price.get("price")
                break
    summary = source.get("summary_stats") or {}
    topics = source.get("_topics") or _parse_topics(source)
    subjects: list[str] = []
    for topic in source.get("topics") or []:
        for key in ("field", "subfield", "domain"):
            name = (topic.get(key) or {}).get("display_name")
            if name and name not in subjects:
                subjects.append(name)
    return {
        "openalex_id": short_id(source.get("id")),
        "name": source.get("display_name") or "",
        "issn": issn,
        "eissn": eissn,
        "publisher": source.get("host_organization_name") or "",
        "homepage": source.get("homepage_url") or "",
        "is_oa": source.get("is_oa"),
        "is_in_doaj": source.get("is_in_doaj"),
        "is_core": source.get("is_core"),
        "is_suspected_hijacked": source.get("is_suspected_hijacked", False),
        "listed_in": source.get("listed_in") or [],
        "apc_usd": float(apc_usd) if isinstance(apc_usd, (int, float)) else None,
        "topics": topics,
        "subjects": subjects,
        "metrics": {
            "two_year_citedness": summary.get("2yr_mean_citedness"),
            "h_index": summary.get("h_index"),
            "works_count": source.get("works_count"),
            "apc_usd_openalex": apc_usd,
        },
    }
