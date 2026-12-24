from findme.providers import openalex


def test_build_search_queries_short_and_clean():
    queries = openalex.build_search_queries(
        "Medication adherence among adults with type 2 diabetes: a cross-sectional study",
        "We assessed medication adherence using MMAS-8 among adults with type 2 diabetes in Iraq and its association with glycaemic control.",
        ["medication adherence", "type 2 diabetes"],
    )
    assert queries
    assert all(len(q.split()) >= 2 for q in queries)
    assert len(queries) <= 5
    assert queries[0].startswith("medication adherence adults type")


def test_search_variants_merge_venues(monkeypatch):
    calls = []

    def fake_search(query, years, per_page):
        calls.append(query)
        if len(calls) == 1:
            return {"sources": {}, "total_works": 0, "result_count": 0}
        return {
            "sources": {
                "S1": {
                    "openalex_id": "S1",
                    "display_name": "Journal A",
                    "issn": ["0000-0001"],
                    "match_count": 2,
                    "venue_weight": 1.5,
                    "evidence_titles": ["Related title"],
                }
            },
            "total_works": 10,
            "result_count": 10,
        }

    monkeypatch.setattr(openalex, "_search_one", fake_search)
    result = openalex.search_similar_works_for_manuscript("Title words here", "abstract words", [])
    assert result["ok"] is True
    assert len(result["sources"]) == 1
    assert len(calls) >= 2  # first query was empty, moved to next variant


def test_source_to_candidate_fields():
    source = {
        "id": "https://openalex.org/S123",
        "display_name": "Journal of Tests",
        "issn": ["1234-5678", "8765-4321"],
        "issn_l": "1234-5678",
        "host_organization_name": "Test Press",
        "homepage_url": "https://example.org",
        "is_oa": True,
        "is_in_doaj": True,
        "is_suspected_hijacked": False,
        "apc_usd": 0,
        "summary_stats": {"2yr_mean_citedness": 1.2, "h_index": 10},
        "works_count": 100,
        "topics": [{"display_name": "Topic", "field": {"display_name": "Field"}}],
    }
    fields = openalex.source_to_candidate_fields(source)
    assert fields["issn"] == "1234-5678"
    assert fields["eissn"] == "8765-4321"
    assert fields["publisher"] == "Test Press"
    assert fields["apc_usd"] == 0
    assert fields["metrics"]["h_index"] == 10
    assert fields["topics"] == ["Topic"]
