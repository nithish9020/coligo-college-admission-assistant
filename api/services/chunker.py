import hashlib
import re
from typing import Any, Dict, List

from api.core.logging import get_logger

logger = get_logger(__name__)


def chunk_text(
    text: str, chunk_size: int = 512, overlap: int = 50
) -> List[Dict[str, Any]]:
    """Splits input text into chunks based on word limits with a sliding overlap.

    Returns a list of dicts:
    [
        {
            "chunk_index": int,
            "text_content": str,
            "sha256": str
        },
        ...
    ]
    """
    logger.debug(
        "starting_text_chunking",
        text_length=len(text),
        chunk_size=chunk_size,
        overlap=overlap,
    )

    words = text.split()
    if not words:
        logger.debug("chunking_aborted_empty_text")
        return []

    chunks: List[Dict[str, Any]] = []
    i = 0
    chunk_index = 0

    # Ensure overlap is strictly less than chunk_size to avoid infinite loops
    if overlap >= chunk_size:
        logger.warning(
            "overlap_larger_than_chunk_size",
            chunk_size=chunk_size,
            overlap=overlap,
        )
        overlap = max(0, chunk_size - 1)

    step = chunk_size - overlap

    while i < len(words):
        chunk_words = words[i : i + chunk_size]
        chunk_text_content = " ".join(chunk_words).strip()

        if chunk_text_content:
            # Generate SHA-256 hash of the text content for deduplication
            sha256_hash = hashlib.sha256(chunk_text_content.encode("utf-8")).hexdigest()
            chunks.append(
                {
                    "chunk_index": chunk_index,
                    "text_content": chunk_text_content,
                    "sha256": sha256_hash,
                }
            )
            chunk_index += 1

        i += step

    logger.debug("chunking_completed", total_chunks=len(chunks))
    return chunks


RECORD_SUFFIX = "#record"
CHUNK_MODES = ("word512", "record")


def resolve_chunk_mode(mode: str | None) -> str:
    from api.core.config import settings

    value = (mode or settings.CHUNK_MODE).strip().lower()
    if value not in CHUNK_MODES:
        raise ValueError(f"CHUNK_MODE must be one of {CHUNK_MODES}, got {value!r}")
    return value


def stored_document_ref(document_ref: str, mode: str) -> str:
    """document_ref as stored in the DB: record mode adds the '#record' suffix."""
    return f"{document_ref}{RECORD_SUFFIX}" if mode == "record" else document_ref


# ── Record mode (CHUNK_MODE=record) ──────────────────────────────────────────
# One chunk per "SKCET <Branch> TNEA cutoff marks for the year <YYYY-YYYY>."
# paragraph, so a branch and year are never separated from their numbers.
# The branch group may not contain "SKCET" or a sentence end (". "), so a match
# cannot start at an earlier "... at SKCET in 2024-2025." sentence.
RECORD_HEADING_RE = re.compile(
    r"SKCET (?P<branch>(?:(?!SKCET|\. ).){2,160}?) TNEA cutoff marks for the year "
    r"(?P<year>\d{4}-\d{4})\."
)
# Year-section headings ("SKCET TNEA cutoff marks 2023-2024 The following ...")
# end the preceding record; their intro text goes to the word-based chunks.
SECTION_HEADING_RE = re.compile(r"SKCET TNEA cutoff marks \d{4}-\d{4}\b")


# One line of data/tnea_<year>_cutoffs.txt: "<College> (TNEA code <n>), <Branch>:
# TNEA <year> closing cutoff OC ..., BC ...". Each line is one record.
CUTOFF_LINE_RE = re.compile(
    r"^[^\n]+\(TNEA code \d+\), [^\n]+: TNEA \d{4} closing cutoff [^\n]+$",
    re.MULTILINE,
)


def split_records(text: str) -> tuple[list[str], str]:
    """Return (records, remaining_text): cutoff lines first, then the older
    "SKCET <Branch> TNEA cutoff marks" paragraphs."""
    lines = [" ".join(m.group(0).split()) for m in CUTOFF_LINE_RE.finditer(text)]
    paragraphs, other = _split_paragraph_records(CUTOFF_LINE_RE.sub(" ", text))
    return lines + paragraphs, other


def _split_paragraph_records(text: str) -> tuple[list[str], str]:
    normalised = " ".join(text.split())
    headings = list(RECORD_HEADING_RE.finditer(normalised))
    if not headings:
        return [], normalised

    boundaries = sorted(
        {m.start() for m in headings}
        | {m.start() for m in SECTION_HEADING_RE.finditer(normalised)}
    )
    record_starts = {m.start() for m in headings}
    records: list[str] = []
    other: list[str] = [normalised[: boundaries[0]]]
    for i, start in enumerate(boundaries):
        end = boundaries[i + 1] if i + 1 < len(boundaries) else len(normalised)
        piece = normalised[start:end].strip()
        if start in record_starts:
            # A record ends with "... at SKCET in <year>."; anything after that
            # (e.g. a closing summary paragraph) is ordinary text.
            year = RECORD_HEADING_RE.match(piece).group("year")  # type: ignore[union-attr]
            closing = f"at SKCET in {year}."
            cut = piece.find(closing)
            if cut != -1:
                cut += len(closing)
                records.append(piece[:cut].strip())
                other.append(piece[cut:].strip())
            else:
                records.append(piece)
        else:
            other.append(piece)
    return records, " ".join(p for p in other if p.strip())


def chunk_records(
    text: str, chunk_size: int = 512, overlap: int = 50
) -> List[Dict[str, Any]]:
    """Record-mode chunking: one chunk per branch-year record paragraph; all
    other text is chunked with the usual word-based 512/50 window. Chunk
    indexes run over the non-record chunks first, then the records in order."""
    records, other_text = split_records(text)
    chunks = chunk_text(other_text, chunk_size=chunk_size, overlap=overlap)
    for record in records:
        chunks.append(
            {
                "chunk_index": len(chunks),
                "text_content": record,
                "sha256": hashlib.sha256(record.encode("utf-8")).hexdigest(),
            }
        )
    logger.debug("record_chunking_completed", records=len(records), total=len(chunks))
    return chunks
