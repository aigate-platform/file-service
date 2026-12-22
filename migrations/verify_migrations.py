import asyncio
import os
from pathlib import Path
import psycopg

EXPECTED_TABLES = {
    "file_objects",
    "file_bindings",
    "file_chat_links",
    "scope_states",
    "extraction_jobs",
    "skills",
    "quota_usage",
    "quota_reservations",
    "lifecycle_operations",
    "outbox_events",
}

async def verify_and_apply(admin_dsn: str, sql_dir: Path) -> None:
    async with await psycopg.AsyncConnection.connect(admin_dsn) as conn:
        async with conn.cursor() as cur:
            for name in ("00_bootstrap.sql", "02_files.sql"):
                path = sql_dir / name
                if path.exists():
                    await cur.execute(path.read_text(encoding="utf-8"))
                    print(f"[OK] Executed {name}")

            await cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'files'
                """
            )
            present = {row[0] for row in await cur.fetchall()}
            print(f"[INFO] Present tables in schema 'files': {sorted(present)}")

if __name__ == "__main__":
    dsn = os.environ["DATABASE_ADMIN_URL"]
    sql_root = Path(__file__).resolve().parent / "sql"
    asyncio.run(verify_and_apply(dsn, sql_root))
