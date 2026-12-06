import json
from app.config import DATA_DIR
from app.db import init_schema, pool

def seed() -> int:
    init_schema()
    docs_path = DATA_DIR / "documents.json"
    docs = json.loads(docs_path.read_text(encoding="utf-8"))
    with pool.connection() as conn:
        for d in docs:
            conn.execute(
                """
                INSERT INTO documents (tenant_id, document_id, version, status, authority, title, text)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, document_id, version)
                DO UPDATE SET
                    status = EXCLUDED.status,
                    authority = EXCLUDED.authority,
                    title = EXCLUDED.title,
                    text = EXCLUDED.text
                """,
                (
                    d["tenant_id"],
                    d["document_id"],
                    int(d["version"]),
                    d["status"],
                    d["authority"],
                    d["title"],
                    d["text"],
                ),
            )
        conn.commit()
    return len(docs)

if __name__ == "__main__":
    count = seed()
    print(f"Seeded {count} documents idempotently.")