import base64
import binascii
import json
from datetime import datetime
from uuid import UUID


class InvalidCursor(ValueError):
    pass


def encode_cursor(created_at, file_id):
    payload = json.dumps(
        {
            "created_at": created_at.isoformat(),
            "file_id": str(UUID(str(file_id))),
        },
        separators=(",", ":"),
    ).encode("utf-8")

    return base64.urlsafe_b64encode(
        payload
    ).decode("ascii").rstrip("=")


def decode_cursor(cursor):
    if not isinstance(cursor, str) or not cursor:
        raise InvalidCursor("Invalid cursor")

    if len(cursor) > 1024:
        raise InvalidCursor("Invalid cursor")

    try:
        padded = cursor + "=" * (-len(cursor) % 4)

        payload = json.loads(
            base64.b64decode(
                padded,
                altchars=b"-_",
                validate=True,
            ).decode("utf-8")
        )

        if not isinstance(payload, dict):
            raise ValueError()

        if set(payload) != {"created_at", "file_id"}:
            raise ValueError()

        created_at = datetime.fromisoformat(
            payload["created_at"]
        )

        if created_at.utcoffset() is None:
            raise ValueError()

        file_id = UUID(payload["file_id"])

        return created_at, file_id

    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        UnicodeError,
        binascii.Error,
    ):
        raise InvalidCursor("Invalid cursor") from None
