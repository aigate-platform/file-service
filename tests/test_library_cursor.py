from datetime import datetime, timezone
from uuid import uuid4

import pytest

from file_service.library_cursor import (
    InvalidCursor,
    encode_cursor,
    decode_cursor,
)


def test_cursor_roundtrip():
    created_at = datetime.now(timezone.utc)
    file_id = uuid4()

    cursor = encode_cursor(created_at, file_id)

    assert decode_cursor(cursor) == (
        created_at, file_id
    )


@pytest.mark.parametrize(
    "cursor",
    ["", "invalid!", "e30", "bnVsbA", "a" * 1025],
)
def test_invalid_cursor(cursor):
    with pytest.raises(InvalidCursor):
        decode_cursor(cursor)
