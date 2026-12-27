import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def test_github_pages_files_exist():
    for rel in (
        "index.html",
        ".nojekyll",
        "favicon.svg",
        "seed_journals.json",
        "assets/styles.css",
        "assets/engine.js",
        "assets/docx.js",
        "assets/app.js",
    ):
        assert (DOCS / rel).is_file(), f"missing docs/{rel}"


def test_pages_seed_catalog_matches_data_catalog():
    data_seed = json.loads((ROOT / "data" / "seed_journals.json").read_text(encoding="utf-8"))
    docs_seed = json.loads((DOCS / "seed_journals.json").read_text(encoding="utf-8"))
    assert docs_seed == data_seed


def test_pages_index_uses_relative_assets():
    html = (DOCS / "index.html").read_text(encoding="utf-8")
    assert 'href="assets/styles.css"' in html
    assert 'src="assets/engine.js"' in html
    assert 'src="assets/docx.js"' in html
    assert 'src="assets/app.js"' in html
    # Works under /<repo>/ project-page base paths.
    assert "https://noora-noureldin2000.github.io" not in html
