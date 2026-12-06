import json
from pathlib import Path
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from app.config import DATABASE_URL

pool = ConnectionPool(
    conninfo=DATABASE_URL,
    min_size=2,
    max_size=16,
    kwargs={"row_factory": dict_row, "autocommit": False},
)

def init_schema() -> None:
    sql = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
    with pool.connection() as conn:
        conn.execute(sql)
        conn.commit()

def append_trace(conn, run_id: str, event_type: str, data: dict) -> None:
    row = conn.execute(
        "SELECT COALESCE(MAX(sequence), 0) + 1 AS next_seq FROM trace_events WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    conn.execute(
        "INSERT INTO trace_events (run_id, sequence, type, data) VALUES (%s, %s, %s, %s::jsonb)",
        (run_id, row["next_seq"], event_type, json.dumps(data)),
    )