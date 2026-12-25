"""Reports of the V7 model work: scores by stage of the race, model comparison, memory of the network, training hardware."""
import json
from typing import Literal

from fastapi import APIRouter, HTTPException

from .config import REPORTS

router = APIRouter(prefix="/api/v1/models", tags=["models"])
FILES = dict(phases="phases_v7", comparison="model_comparison_v7", memory="memory_v7", hardware="gpu_v7")


@router.get("/{name}")
def report(name: Literal["phases", "comparison", "memory", "hardware"]):
    """Stored scores only. Nothing is computed here, and the name picks a fixed file, so a request never forms a path."""
    file = REPORTS / f"{FILES[name]}.json"
    if not file.exists():
        raise HTTPException(404, "This report has not been made in this copy yet.")
    return json.loads(file.read_text(encoding="utf8"))
