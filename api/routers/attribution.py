"""
AegisOne API — model attributions (scope 8.3, explainable AI).

  POST /xai/attribution {"kind": "text" | "url", "content": "..."}
      -> which words / which parts of the link moved the neural network's score (occlusion in log-odds; the
         perturbation principle of LIME / SHAP). Signed-in users only: it runs N+1 forward passes.
"""
import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.dependencies import get_current_user
from api.database.models import User

router = APIRouter(prefix="/xai", tags=["Explainable AI"])


class AttributionIn(BaseModel):
    kind: Literal["text", "url"]
    content: str = Field(..., min_length=1, max_length=4000)


@router.post("/attribution")
async def attribution(body: AttributionIn, user: User = Depends(get_current_user)):
    from api.services import attribution as at
    from api.services.model_orchestrator import _get_semaphore
    fn = at.explain_message if body.kind == "text" else at.explain_url
    async with _get_semaphore():
        out = await asyncio.to_thread(fn, body.content.strip())
    if not out.get("available"):
        raise HTTPException(503, out.get("reason", "model not available"))
    return out
