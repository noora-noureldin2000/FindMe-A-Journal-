from findme.textutil import (
    extract_terms,
    normalize_text,
    overlap_terms,
    slugify,
    tfidf_cosine,
    tokenize,
    truncate,
)


def test_arabic_normalisation_and_tokenisation():
    assert normalize_text("الْإِسْرَاء") == "الاسراء"
    tokens = tokenize("تأمّلات في مفهوم المقام المحمود في سورة الإسراء")
    assert "تاملات" in tokens
    assert "في" not in tokens
    assert "المقام" in tokens


def test_tfidf_cosine_prefers_relevant_document():
    query = "medication adherence among adults with type 2 diabetes and pharmacy practice"
    docs = [
        "medication adherence type 2 diabetes pharmacy practice patient outcomes",
        "medieval Islamic architecture and ceramic production in Nishapur",
    ]
    sims = tfidf_cosine(query, docs)
    assert sims[0] > sims[1]
    assert sims[0] > 0.2


def test_overlap_terms_and_extract_terms():
    terms = extract_terms("baraka moral economy Syria. moral economy and baraka in Syrian households", top_n=8)
    assert "baraka" in terms or "moral economy" in terms
    hits = overlap_terms(terms, "A study of baraka and the moral economy in Syria")
    assert "baraka" in hits


def test_slugify_and_truncate():
    assert slugify("Journal Options: A Test!") == "journal-options-a-test"
    assert slugify("   ") == "manuscript"
    assert truncate("abcdef", 4).endswith("…")
