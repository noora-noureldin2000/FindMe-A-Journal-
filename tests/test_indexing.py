from findme.checks import indexing
from findme.models import JournalCandidate


def _candidate(**kwargs):
    data = dict(
        key="test",
        name="Test Journal",
        issn="0002-3973",
        indexing={
            "pubmed": {"status": "unknown", "evidence": "", "url": ""},
            "scopus": {"status": "verified", "evidence": "curated", "url": ""},
            "wos": {"status": "not_found", "evidence": "curated", "url": ""},
            "doaj": {"status": "unknown", "evidence": "", "url": ""},
            "openalex": {"status": "unknown", "evidence": "", "url": ""},
        },
    )
    data.update(kwargs)
    return JournalCandidate(**data)


def test_validate_issn():
    assert indexing.validate_issn("0997-1327") is True
    assert indexing.validate_issn("1472-6963") is True
    assert indexing.validate_issn("0997-1328") is False
    assert indexing.validate_issn("not-an-issn") is False


def test_enrich_indexing_live(monkeypatch):
    calls = {}

    def fake_medline(issn):
        calls["medline"] = issn
        return {"ok": True, "status": "verified", "evidence": "NLM status Y", "url": "https://nlm"}

    def fake_doaj(issn):
        calls["doaj"] = issn
        return {
            "ok": True,
            "found": True,
            "data": {
                "languages": ["Arabic", "English"],
                "has_apc": False,
                "apc_usd": 0.0,
                "languages": ["Arabic", "English"],
                "journal_url": "https://journal.example",
                "review_process": ["Double anonymous peer review"],
            },
        }

    def fake_scopus(issn):
        return {"ok": True, "status": "manual", "evidence": "No key", "url": "https://scopus"}

    monkeypatch.setattr(indexing.ncbi, "lookup_medline", fake_medline)
    monkeypatch.setattr(indexing.doaj, "lookup_issn", fake_doaj)
    monkeypatch.setattr(indexing.elsevier, "lookup_scopus", fake_scopus)

    cand = _candidate(apc_usd=None)
    indexing.enrich_indexing(cand, live=True, verify_indexing=True, today="2026-12-24")

    assert calls["medline"] == "0002-3973"
    assert cand.indexing["pubmed"]["status"] == "verified"
    assert cand.indexing["doaj"]["status"] == "verified"
    assert cand.apc_usd == 0.0
    assert cand.is_oa is True
    assert cand.languages == ["Arabic", "English"]
    # Curated verified Scopus is preserved when no key is configured.
    assert cand.indexing["scopus"]["status"] == "verified"
    assert cand.last_verified == "2026-12-24"
    assert "PubMed/MEDLINE" in indexing.indexing_summary(cand)


def test_enrich_indexing_offline_does_not_call_network(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("network should not be called")

    monkeypatch.setattr(indexing.ncbi, "lookup_medline", fail)
    monkeypatch.setattr(indexing.doaj, "lookup_issn", fail)
    monkeypatch.setattr(indexing.elsevier, "lookup_scopus", fail)
    cand = _candidate()
    indexing.enrich_indexing(cand, live=False)
    assert cand.indexing["scopus"]["status"] == "verified"
    assert indexing.unverified_databases(cand) == ["PubMed/MEDLINE", "DOAJ"]


def test_disable_verify_indexing_skips_all_live_checks(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("network should not be called")

    monkeypatch.setattr(indexing.ncbi, "lookup_medline", fail)
    monkeypatch.setattr(indexing.doaj, "lookup_issn", fail)
    monkeypatch.setattr(indexing.elsevier, "lookup_scopus", fail)
    cand = _candidate(indexing={
        "pubmed": {"status": "unknown", "evidence": "", "url": ""},
        "scopus": {"status": "unknown", "evidence": "", "url": ""},
        "wos": {"status": "unknown", "evidence": "", "url": ""},
        "doaj": {"status": "unknown", "evidence": "", "url": ""},
        "openalex": {"status": "unknown", "evidence": "", "url": ""},
    })
    indexing.enrich_indexing(cand, live=True, verify_indexing=False)
    assert cand.indexing["pubmed"]["status"] == "unknown"
    assert cand.indexing["scopus"]["status"] == "unknown"
    assert cand.indexing["doaj"]["status"] == "unknown"


def test_pmc_preserved_when_nlm_says_listed_not_indexed(monkeypatch):
    cand = _candidate()
    cand.indexing["pubmed"] = {"status": "verified_pmc", "evidence": "PubMed/PMC (not MEDLINE)", "url": ""}
    monkeypatch.setattr(
        indexing.ncbi,
        "lookup_medline",
        lambda issn: {"ok": True, "status": "listed_not_indexed", "evidence": "NLM status N", "url": "https://nlm"},
    )
    monkeypatch.setattr(indexing.doaj, "lookup_issn", lambda issn: {"ok": True, "found": False, "data": None})
    monkeypatch.setattr(indexing.elsevier, "lookup_scopus", lambda issn: {"ok": True, "status": "manual", "evidence": "", "url": ""})
    indexing.enrich_indexing(cand, live=True, verify_indexing=True)
    assert cand.indexing["pubmed"]["status"] == "verified_pmc"
    assert "NLM Catalog current MEDLINE status: N" in cand.indexing["pubmed"]["evidence"]
