import io

from findme.batch import load_manuscripts
from findme.catalog import apply_overrides, load_overrides_csv, load_seed_journals


def test_seed_catalog_loads():
    journals = load_seed_journals()
    assert len(journals) >= 10
    names = {j.name for j in journals}
    assert any("REMMM" in n for n in names)
    remmm = next(j for j in journals if "REMMM" in j.name)
    assert remmm.indexing["wos"]["status"] == "verified_esci"
    assert remmm.indexing["pubmed"]["status"] == "listed_not_indexed"
    assert remmm.apc_usd == 0


def test_overrides_csv_and_apply():
    csv_text = (
        "issn,jif,jcr_quartile,citescore,scopus_quartiles,sjr,apc_usd,review_days,pubmed,scopus,wos,doaj\n"
        '0997-1327,0.5,Q3,0.4,"Q3 History",0.2,0,200,verified,verified,verified,verified\n'
    )
    overrides = load_overrides_csv(io.StringIO(csv_text))
    assert "09971327" in overrides
    journals = load_seed_journals()
    remmm = next(j for j in journals if "REMMM" in j.name)
    apply_overrides([remmm], overrides)
    assert remmm.metrics["jif"] == 0.5
    assert remmm.review_days == 200
    assert remmm.indexing["pubmed"]["status"] == "verified"
    assert remmm.apc_usd == 0


def test_load_manuscripts_csv_and_json():
    csv_text = (
        "title,abstract,author,field,keywords,language,notes,filename\n"
        'Title one,Abstract one,Auth,Field,"k1; k2",en,note,paper1\n'
        'Title two,Abstract two,,,,ar,,paper2\n'
    )
    items = load_manuscripts(io.StringIO(csv_text), filename="batch.csv")
    assert len(items) == 2
    assert items[0].keywords == ["k1", "k2"]
    assert items[1].language == "ar"

    json_text = '[{"title":"T","abstract":"A","keywords":["x","y"],"language":"fr"}]'
    items2 = load_manuscripts(io.StringIO(json_text), filename="batch.json")
    assert items2[0].language == "fr"
    assert items2[0].keywords == ["x", "y"]
