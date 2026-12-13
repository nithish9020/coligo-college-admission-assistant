"""Task 5: CHUNK_MODE=record keeps each branch-year record in one chunk."""

import re
from pathlib import Path

import pytest

from api.core.config import settings
from api.services import hybrid_search as hs
from api.services.chunker import (
    RECORD_HEADING_RE,
    chunk_records,
    chunk_text,
    resolve_chunk_mode,
    split_records,
    stored_document_ref,
)

DATA = Path(__file__).resolve().parents[1] / "data"

SAMPLE = (
    "Intro text about TNEA. SKCET TNEA cutoff marks 2024-2025 The following are "
    "the official marks. SKCET Computer Science and Engineering (CSE) TNEA cutoff "
    "marks for the year 2024-2025. OC: highest cutoff mark 197 (rank 1300). The "
    "lowest cutoff mark is the closing cutoff for CSE at SKCET in 2024-2025. SKCET "
    "M.Tech Data Science / Computer Science and Design (CSD) TNEA cutoff marks for "
    "the year 2024-2025. BC: highest cutoff mark 185.5 (rank 14778). Closing "
    "cutoff for CSD at SKCET in 2024-2025. Summary: CSE 192; CSD 186."
)


def test_split_records_sample():
    records, other = split_records(SAMPLE)
    assert len(records) == 2
    assert records[0].startswith("SKCET Computer Science and Engineering (CSE)")
    assert records[0].endswith("at SKCET in 2024-2025.")
    assert records[1].startswith("SKCET M.Tech Data Science")
    assert "Intro text" in other and "The following are" in other
    assert "Summary: CSE 192; CSD 186." in other


def test_heading_does_not_start_at_previous_sentence():
    text = (
        "admitted to CSE at SKCET in 2024-2025. SKCET Civil Engineering (CIVIL) "
        "TNEA cutoff marks for the year 2024-2025."
    )
    match = RECORD_HEADING_RE.search(text)
    assert match.group("branch") == "Civil Engineering (CIVIL)"


@pytest.mark.parametrize("year, branches", [(2023, 968), (2024, 715), (2025, 906)])
def test_every_cutoff_line_is_one_record(year, branches):
    text = (DATA / f"tnea_{year}_cutoffs.txt").read_text(encoding="utf-8")
    records, other = split_records(text)
    assert len(records) == branches
    assert other == ""
    for rec in records:
        assert len(re.findall(r"\(TNEA code \d+\)", rec)) == 1
        assert f"TNEA {year} closing cutoff" in rec
        for comm in ("OC", "BC", "BCM", "MBC", "SC", "SCA", "ST"):
            assert re.search(rf"\b{comm}\b", rec)


def test_admission_text_is_chunked_the_same_in_both_modes():
    text = (DATA / "tnea_2026_brochure.txt").read_text(encoding="utf-8")
    assert chunk_records(text) == chunk_text(text)


def test_admission_text_has_no_sample_certificates():
    for name in ("tnea_2026_brochure", "tnea_2026_schedule", "tnea_fee_concessions"):
        text = (DATA / f"{name}.txt").read_text(encoding="utf-8")
        assert "This is to certify that Sel" not in text
        assert "Certificate No: TN" not in text


def test_chunk_records_indexes_and_hashes():
    chunks = chunk_records(SAMPLE, chunk_size=512, overlap=50)
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))
    assert len({c["sha256"] for c in chunks}) == len(chunks)
    assert sum(1 for c in chunks if RECORD_HEADING_RE.match(c["text_content"])) == 2


def test_no_headings_falls_back_to_word_chunks():
    chunks = chunk_records("plain text " * 600, chunk_size=512, overlap=50)
    assert len(chunks) == 3  # 1200 words, step 462


def test_stored_ref_and_mode_validation(monkeypatch):
    assert stored_document_ref("data/kb.pdf", "record") == "data/kb.pdf#record"
    assert stored_document_ref("data/kb.pdf", "word512") == "data/kb.pdf"
    monkeypatch.setattr(settings, "CHUNK_MODE", "word512")
    assert resolve_chunk_mode(None) == "word512"
    assert resolve_chunk_mode("RECORD") == "record"
    with pytest.raises(ValueError):
        resolve_chunk_mode("sentences")


def test_retrieval_reads_only_active_chunk_mode(run_db, monkeypatch):
    from api.models import Document, DocumentChunk

    def vec(i):
        v = [0.0] * settings.EMBEDDING_DIMENSION
        v[i] = 1.0
        return v

    async def scenario(session):
        refs = {}
        for ref in ("data/kb.pdf", "data/kb.pdf#record"):
            doc = Document(document_ref=ref)
            session.add(doc)
            await session.flush()
            session.add(
                DocumentChunk(
                    document_id=doc.id,
                    chunk_index=0,
                    text_content=f"CSE cutoff chunk from {ref}",
                    embedding=vec(0),
                    sha256=ref.ljust(64, "x")[:64],
                )
            )
            refs[ref] = doc.id
        await session.commit()
        out = {}
        for mode in ("word512", "record"):
            monkeypatch.setattr(settings, "CHUNK_MODE", mode)
            dense = await hs.retrieve_chunks(session, "CSE", vec(0), [], 5, "dense")
            fts = await hs.keyword_search(session, "CSE cutoff", None, 5)
            out[mode] = ({r for _, r in dense}, {r for _, r, _ in fts})
        return out

    out = run_db(scenario)
    assert out["word512"] == ({"data/kb.pdf"}, {"data/kb.pdf"})
    assert out["record"] == ({"data/kb.pdf#record"}, {"data/kb.pdf#record"})
