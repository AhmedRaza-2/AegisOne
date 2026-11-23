"""
AegisOne API — published benchmarks (admin only, read-only).

  GET /admin/models/benchmarks    AegisOne scored on public benchmarks next to the numbers published papers report

The data is `AIML/published_benchmarks.json`, written by `AIML/eval/publish_benchmarks.py` from the evaluation runs
(AIML/eval/results). It ships inside the backend image; the evaluation corpora do not.
"""
import json
from pathlib import Path

from fastapi import APIRouter, Depends

from api.auth.roles import Role, require_role
from api.database.models import User

router = APIRouter(prefix="/admin/models/benchmarks", tags=["Model benchmarks"])
PATH = Path(__file__).resolve().parents[2] / "AIML" / "published_benchmarks.json"


@router.get("")
async def get_benchmarks(user: User = Depends(require_role(Role.ADMIN))):
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"available": False}
