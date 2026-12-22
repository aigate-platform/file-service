from uuid import UUID

import psycopg
from psycopg.rows import dict_row


class PostgresSkillRepository:

    def __init__(self, database_url):
        self.database_url = database_url

    @staticmethod
    def parse_id(value):
        try:
            return UUID(str(value))
        except (ValueError, TypeError):
            return None

    @staticmethod
    def serialize(row):
        if row is None:
            return None

        return {
            "skill_id": str(row["id"]),
            "name": row["name"],
            "text": row["text"],
            "description": row["description"],
        }

    async def query(self, sql, params=(), many=False):
        async with await psycopg.AsyncConnection.connect(
            self.database_url,
            row_factory=dict_row,
        ) as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, params)

                if many:
                    return await cur.fetchall()

                return await cur.fetchone()

    async def get_owner(self, skill_id):
        skill_id = self.parse_id(skill_id)

        if skill_id is None:
            return None

        row = await self.query(
            """
            SELECT owner_id
            FROM files.skills
            WHERE id = %s
            """,
            (skill_id,),
        )

        return str(row["owner_id"]) if row else None

    async def list_owned(self, owner_id):
        owner_id = self.parse_id(owner_id)

        if owner_id is None:
            return []

        rows = await self.query(
            """
            SELECT id, name, text, description
            FROM files.skills
            WHERE owner_id = %s
            ORDER BY updated_at DESC, id
            """,
            (owner_id,),
            many=True,
        )

        return [self.serialize(row) for row in rows]

    async def get_owned(self, owner_id, skill_id):
        owner_id = self.parse_id(owner_id)
        skill_id = self.parse_id(skill_id)

        if owner_id is None or skill_id is None:
            return None

        row = await self.query(
            """
            SELECT id, name, text, description
            FROM files.skills
            WHERE owner_id = %s AND id = %s
            """,
            (owner_id, skill_id),
        )

        return self.serialize(row)

    async def create(self, owner_id, payload):
        owner_id = UUID(str(owner_id))

        row = await self.query(
            """
            INSERT INTO files.skills
                (owner_id, name, text, description)
            VALUES (%s, %s, %s, %s)
            RETURNING id, name, text, description
            """,
            (
                owner_id,
                payload["name"],
                payload["text"],
                payload.get("description"),
            ),
        )

        return self.serialize(row)

    async def update_owned(
        self, owner_id, skill_id, changes
    ):
        owner_id = self.parse_id(owner_id)
        skill_id = self.parse_id(skill_id)

        if owner_id is None or skill_id is None:
            return None

        allowed = {"name", "text", "description"}

        if not changes or set(changes) - allowed:
            raise ValueError("Invalid skill fields")

        assignments = []
        values = []

        for field, value in changes.items():
            assignments.append(f"{field} = %s")
            values.append(value)

        assignments.append("updated_at = now()")
        values.extend([owner_id, skill_id])

        row = await self.query(
            f"""
            UPDATE files.skills
            SET {", ".join(assignments)}
            WHERE owner_id = %s AND id = %s
            RETURNING id, name, text, description
            """,
            tuple(values),
        )

        return self.serialize(row)

    async def delete_owned(self, owner_id, skill_id):
        owner_id = self.parse_id(owner_id)
        skill_id = self.parse_id(skill_id)

        if owner_id is None or skill_id is None:
            return False

        row = await self.query(
            """
            DELETE FROM files.skills
            WHERE owner_id = %s AND id = %s
            RETURNING id
            """,
            (owner_id, skill_id),
        )

        return row is not None
