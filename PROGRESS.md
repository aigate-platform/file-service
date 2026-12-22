# Progress — Malick (M04–M09)

- M04: Implemented `POST /internal/v1/files/{file_id}/prepare` and Redis `Q2` extraction worker (`src/file_service/extraction_api.py`) with version and state guards.
- M05: Implemented multi-format parsers (`src/file_service/parsers.py`) for `TXT`, `MD`, `CSV`, `DOCX`, `XLSX` (visible sheets/rows/columns only), and `PDF` (native text vs OCR page split).
- M06: Implemented HTTP OCR client (`src/file_service/ocr_client.py`) for `POST /internal/v1/ocr/recognize` with timeout and page-level failure handling.
- M07: Implemented `.meta` builder and validator with Unicode character offsets (`src/file_service/meta_storage.py`), non-overwrite S3 storage writes, atomic DB transition to `ready`, `Q3` publishing, and `GET /internal/v1/files/{file_id}/text`.
- M08: Implemented `POST /internal/v1/sources/files/read` and `PATCH /internal/v1/files/{file_id}/index-status` with access checks, hidden/deleted file protection, and optimistic version checks.
- M09: Added SQL schema verification helper (`migrations/verify_migrations.py`) and automated test suite (`tests/test_malick_m04_m09.py`).
