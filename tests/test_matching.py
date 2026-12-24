from findme.checks.predatory import metadata_screen
from findme.matching import cost_score, language_score, score_and_rank
from findme.models import JournalCandidate, Manuscript, SearchSettings


def make_candidate(
    key,
    name,
    *,
    keywords,
    scope,
    apc=0.0,
    languages=("English",),
    indexing_status="verified",
    review_days=90,
    risk="low",
    match_count=0,
):
    cand = JournalCandidate(
        key=key,
        name=name,
        issn="0002-3973",
        scope=scope,
        keywords=list(keywords),
        topics=list(keywords),
        languages=list(languages),
        apc_usd=apc,
        review_days=review_days,
        openalex_id="S1" if match_count else "",
        match_count=match_count,
        source="openalex" if match_count else "seed",
        indexing={
            "pubmed": {"status": indexing_status, "evidence": "", "url": ""},
            "scopus": {"status": indexing_status, "evidence": "", "url": ""},
            "wos": {"status": indexing_status, "evidence": "", "url": ""},
            "doaj": {"status": indexing_status, "evidence": "", "url": ""},
            "openalex": {"status": "verified" if match_count else "unknown", "evidence": "", "url": ""},
        },
        extra={"is_in_doaj": False},
    )
    cand.risk = {"risk": risk, "risk_score": {"low": 1, "moderate": 0.55, "high": 0}[risk]}
    return cand


def manuscript(language="en"):
    return Manuscript(
        title="Medication adherence and pharmacy practice in type 2 diabetes",
        abstract="A cross-sectional study of medication adherence, MMAS-8, glycaemic control and pharmacy practice among adults with type 2 diabetes in Iraq.",
        keywords=["medication adherence", "type 2 diabetes", "pharmacy practice"],
        language=language,
    )


def test_relevant_journal_ranks_first():
    ms = manuscript()
    relevant = make_candidate(
        "relevant",
        "Journal of Pharmacy Practice Research",
        keywords=["medication adherence", "type 2 diabetes", "pharmacy practice", "MMAS-8"],
        scope="Publishes medication adherence, diabetes care, pharmacy practice and patient outcomes research.",
    )
    irrelevant = make_candidate(
        "irrelevant",
        "Journal of Medieval Ceramics",
        keywords=["ceramics", "archaeology", "Nishapur", "pottery"],
        scope="Publishes medieval ceramic production and archaeology in Central Asia.",
    )
    settings = SearchSettings(apc_budget_usd=2500)
    kept, excluded = score_and_rank(ms, [relevant, irrelevant], settings)
    assert [c.key for c in kept] == ["relevant"]
    assert [c.key for c in excluded] == ["irrelevant"]
    assert kept[0].scope_score > 0
    assert kept[0].fit_score > 0


def test_cost_language_and_risk_rules():
    ms_ar = manuscript(language="ar")
    arabic = make_candidate("ar", "Arabic Journal", keywords=["adherence"], scope="adherence", languages=["Arabic", "English"])
    english = make_candidate("en", "English Journal", keywords=["adherence"], scope="adherence", languages=["English"], apc=1000)
    assert language_score(ms_ar, arabic) == 1.0
    assert language_score(ms_ar, english) < 0.5

    assert cost_score(arabic, 0) == 1.0
    assert cost_score(english, 0) == 0.05
    assert cost_score(english, 1000) < 1.0

    high = make_candidate("high", "High Risk Journal", keywords=["adherence"], scope="adherence", risk="high")
    kept, excluded = score_and_rank(manuscript(), [arabic, high], SearchSettings())
    assert [c.key for c in kept] == ["ar"]
    assert [c.key for c in excluded] == ["high"]


def test_required_indexing_filter():
    ms = manuscript()
    indexed = make_candidate("indexed", "Indexed Journal", keywords=["adherence"], scope="adherence", indexing_status="verified")
    not_indexed = make_candidate("no", "Not Indexed Journal", keywords=["adherence"], scope="adherence", indexing_status="not_found")
    settings = SearchSettings(required_indexing=["scopus"], strict_indexing=True)
    kept, excluded = score_and_rank(ms, [indexed, not_indexed], settings)
    assert [c.key for c in kept] == ["indexed"]
    assert [c.key for c in excluded] == ["no"]


def test_metadata_screen_does_not_call_network():
    cand = make_candidate("x", "X", keywords=["a"], scope="a")
    result = metadata_screen(cand)
    assert result["risk"] in {"low", "moderate", "high"}
    assert result["manual_checks"]
