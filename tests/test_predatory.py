from findme.checks import predatory
from findme.models import JournalCandidate


def _candidate(**kwargs):
    data = dict(
        key="j",
        name="Journal of Testing",
        issn="0002-3973",
        homepage="https://example.org",
        source="openalex",
        openalex_id="S123",
        indexing={
            "pubmed": {"status": "verified", "evidence": "", "url": ""},
            "scopus": {"status": "verified", "evidence": "", "url": ""},
            "wos": {"status": "verified", "evidence": "", "url": ""},
            "doaj": {"status": "verified", "evidence": "", "url": ""},
            "openalex": {"status": "verified", "evidence": "", "url": ""},
        },
        extra={"is_in_doaj": True, "is_suspected_hijacked": False, "is_core": True},
    )
    data.update(kwargs)
    return JournalCandidate(**data)


def test_scan_text_detects_red_flags_and_free_email():
    scan = predatory.scan_text_for_red_flags(
        "Guaranteed publication within 72 hours! No revisions needed. Contact editor@gmail.com. "
        "Aims and scope; peer review; editorial board."
    )
    assert any("guaranteed publication" in flag.lower() for flag in scan["flags"])
    assert any("no revisions" in flag.lower() for flag in scan["flags"])
    assert any("gmail.com" in w for w in scan["warnings"])
    assert any("editorial board" in p.lower() for p in scan["positives"])


def test_metadata_screen_low_and_high_risk():
    good = _candidate()
    low = predatory.run_predatory_check(good, scan_website=False)
    assert low["risk"] == "low"
    assert any("PubMed/MEDLINE" in p for p in low["positives"])

    hijacked = _candidate(extra={"is_in_doaj": False, "is_suspected_hijacked": True})
    high = predatory.run_predatory_check(hijacked, scan_website=False)
    assert high["risk"] == "high"
    assert any("hijacked" in f.lower() for f in high["flags"])


def test_website_scan_can_escalate_risk(monkeypatch):
    def fake_fetch(url):
        return {
            "scanned": True,
            "url": url,
            "flags": ["Website contains the phrase “guaranteed acceptance”."],
            "warnings": [],
            "positives": [],
            "error": "",
        }

    monkeypatch.setattr(predatory, "_fetch_website", fake_fetch)
    result = predatory.run_predatory_check(_candidate(), scan_website=True)
    assert result["risk"] == "high"
    assert result["website"]["scanned"] is True
