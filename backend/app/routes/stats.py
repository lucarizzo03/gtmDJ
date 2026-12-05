from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import current_user_id
from app.deps import get_clock, get_db
from app.stats import compute_stats

router = APIRouter(tags=["stats"])


@router.get("/stats")
def stats(user_id: str = Depends(current_user_id), db: Session = Depends(get_db),
          clock: Callable[[], datetime] = Depends(get_clock)):
    return compute_stats(db, user_id, clock())
