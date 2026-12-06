import os
from pathlib import Path

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://assessment_ai:local-assessment-only@db:5432/assessment_ai",
)
DATA_DIR = Path(os.getenv("DATA_DIR", "/assessment-data"))
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://kit:8091/v1").rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "kit-model-token")
LLM_MODEL = os.getenv("LLM_MODEL", "fixture")
TOOL_BASE_URL = os.getenv("TOOL_BASE_URL", "http://kit:8091").rstrip("/")
TOOL_API_KEY = os.getenv("TOOL_API_KEY", "kit-tool-token")

MAX_MODEL_CALLS = 6
MAX_TOOL_CALLS = 3
MAX_REPAIRS = 1
CALL_TIMEOUT_SECONDS = 10.0
RUN_DEADLINE_SECONDS = 60.0
LEASE_SECONDS = 20