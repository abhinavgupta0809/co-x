from pathlib import Path

from docx import Document as WordDocument
from openpyxl import Workbook

from app.ingestion.loaders import load_docx, load_pdf, load_xlsx
from app.ingestion.models import Document
from app.ingestion.refoldly_loader import load_collections, load_refoldly
from app.processing.deduplication import detect_duplicates

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "demo_data" / "refoldly"
SAMPLE = ROOT / "sample_data"
MEMBERS = {"rina", "theo", "ishan", "dalia", "peter"}


def test_loads_all_190_items():
    assert len(load_refoldly(DATA)) == 190


def test_every_item_has_access_metadata():
    for d in load_refoldly(DATA):
        assert d.metadata["collection_id"]
        assert 1 <= d.metadata["day"] <= 30
        assert d.metadata["owner"] in MEMBERS
        assert d.metadata["synthetic"] is True
        assert d.text.strip()


def test_ids_are_manifest_ids_and_metadata_shape():
    docs = {d.id: d for d in load_refoldly(DATA)}
    assert len(docs) == 190
    prd = docs["rf-doc-01"]
    assert prd.metadata["collection_id"] == "prod-prd"
    assert prd.metadata["owner"] == "theo"
    assert prd.metadata["day"] == 5
    assert prd.metadata["outcome"] == "reversed"
    assert prd.metadata["outcome_day"] == 20
    assert isinstance(prd.metadata["topics"], list) and prd.metadata["title"]
    email = docs["rf-email-001"]
    assert email.metadata["outcome"] is None and email.metadata["outcome_day"] is None


def test_load_collections():
    cols = {c["id"]: c for c in load_collections(DATA)}
    assert set(cols["ceo-board"]) == {"id", "owner", "name", "starting_level", "clue"}
    assert cols["ceo-board"]["owner"] == "rina"
    assert cols["ceo-board"]["starting_level"] == "private"
    assert cols["ceo-board"]["clue"] == "ceo"
    assert all(c["owner"] in MEMBERS for c in cols.values())


def test_docx_tables_are_kept(tmp_path):
    path = tmp_path / "t.docx"
    doc = WordDocument()
    doc.add_paragraph("Intro paragraph")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Owner"
    table.rows[0].cells[1].text = "Ishan"
    doc.save(path)
    assert load_docx(path).splitlines()[-1] == "Owner | Ishan"
    assert load_docx(path).splitlines()[0] == "Intro paragraph"


def test_xlsx_rows_become_text(tmp_path):
    path = tmp_path / "t.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    ws.append(["fee", 10])
    wb.save(path)
    assert "Plan" in load_xlsx(path) and "fee | 10" in load_xlsx(path)


def test_pdf_text_still_loads():
    text = load_pdf(SAMPLE / "project_orion_brief.pdf")
    assert "Orion" in text
    assert "\x7f" not in text and "\u2022\nLeo Martinez" in text


def _doc(i, text, collection):
    return Document(id=i, source="s", source_type="t", text=text,
                    metadata={"collection_id": collection})


def test_duplicates_only_within_a_collection():
    a1 = _doc("a1", "Same text", "a")
    b1 = _doc("b1", "same   text", "b")
    a2 = _doc("a2", "SAME text", "a")
    detect_duplicates([a1, b1, a2])
    assert not a1.metadata["is_duplicate"]
    assert not b1.metadata["is_duplicate"]
    assert a2.metadata["is_duplicate"] and a2.metadata["duplicate_of"] == "a1"
