import io

from docx import Document

from findme.models import Manuscript, SearchSettings
from findme.pipeline import run_batch, run_pipeline


def sample_manuscript():
    return Manuscript(
        title="The Economy of Baraka and the Culture of Contentment in Syrian Society: A History of Economic Mentalities (1850–2026)",
        abstract="A historical study of baraka, qanaa and the moral economy of Syrian households, merchant ethics in Aleppo, rotating savings associations, debt, remittances, subsidised bread and price liberalisation across Ottoman and modern Syria.",
        author="Dr Test Author",
        field="Modern Syrian social and economic history",
        keywords=["baraka", "qanaa", "moral economy", "Syria", "social history"],
        language="en",
    )


def test_offline_pipeline_creates_four_journal_report(tmp_path):
    settings = SearchSettings(live=False, scan_websites=False, max_journals=4, apc_budget_usd=2500)
    result = run_pipeline(sample_manuscript(), settings, output_dir=tmp_path)
    assert len(result.journals) == 4
    assert result.docx_bytes[:2] == b"PK"
    assert result.output_path.endswith(".docx")
    assert any("REMMM" in j.name for j in result.journals)

    doc = Document(io.BytesIO(result.docx_bytes))
    text = "\n".join(p.text for p in doc.paragraphs)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                text += "\n" + cell.text
    assert "Journal Options Report" in text
    assert "Shortlist at a glance" in text
    assert "Detailed profiles" in text
    assert "Predatory-journal pre-submission checklist" in text
    assert "Think.Check.Submit" in text
    assert "Beall" in text
    assert "REMMM" in text


def test_required_indexing_can_exclude_all_with_note(tmp_path):
    settings = SearchSettings(
        live=False,
        scan_websites=False,
        required_indexing=["pubmed"],
        strict_indexing=True,
        max_journals=4,
    )
    result = run_pipeline(sample_manuscript(), settings, output_dir=tmp_path)
    # None of the history seed journals is MEDLINE-indexed.
    assert len(result.journals) < 4
    assert result.warnings


def test_batch_creates_one_docx_per_manuscript(tmp_path):
    m1 = sample_manuscript()
    m2 = Manuscript(
        title="Medication adherence and pharmacy practice in type 2 diabetes",
        abstract="Cross-sectional study of medication adherence, MMAS-8 and glycaemic control among adults with type 2 diabetes in Iraq.",
        keywords=["medication adherence", "diabetes", "pharmacy practice"],
        language="en",
        filename="adherence",
    )
    settings = SearchSettings(live=False, scan_websites=False, apc_budget_usd=2500)
    results = run_batch([m1, m2], settings, output_dir=tmp_path)
    assert len(results) == 2
    assert len(list(tmp_path.glob("*.docx"))) == 2
    assert all(len(r.journals) == 4 for r in results)
    # Second paper should pick pharmacy/health journals from the seed catalog.
    names = [j.name for j in results[1].journals]
    assert any("Pharmacy" in n or "Health Services" in n or "Medical Sciences" in n for n in names)
