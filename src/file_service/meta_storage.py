import hashlib
from datetime import datetime, timezone
from uuid import UUID


def build_and_validate_meta(
    file_id: UUID | str,
    job_id: UUID | str,
    full_text: str,
    page_offsets: list[dict],
) -> dict:
    """Builds and validates .meta with exact Unicode codepoint character offsets (M07)."""
    total_chars = len(full_text)
    for page in page_offsets:
        start = page["start"]
        end = page["end"]
        if not (0 <= start <= end <= total_chars):
            raise ValueError(f"Invalid Unicode offset [{start}:{end}] for length {total_chars}")
        _ = full_text[start:end]

    return {
        "schema_version": "1.0",
        "file_id": str(file_id),
        "job_id": str(job_id),
        "encoding": "utf-8",
        "char_count": total_chars,
        "sha256": hashlib.sha256(full_text.encode("utf-8")).hexdigest(),
        "pages": page_offsets,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
