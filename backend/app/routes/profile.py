from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api_schemas import ProfileIn, ProfileOut
from app.auth import current_user_id
from app.deps import get_db
from app.models import DJProfile

router = APIRouter(prefix="/me", tags=["profile"])


@router.get("/profile", response_model=ProfileOut)
def get_profile(user_id: str = Depends(current_user_id), db: Session = Depends(get_db)):
    profile = db.get(DJProfile, user_id)
    if profile is None:
        return ProfileOut(user_id=user_id)
    return profile


@router.put("/profile", response_model=ProfileOut)
def put_profile(body: ProfileIn, user_id: str = Depends(current_user_id),
                db: Session = Depends(get_db)):
    profile = db.get(DJProfile, user_id)
    if profile is None:
        profile = DJProfile(user_id=user_id)
        db.add(profile)
    for k, v in body.model_dump().items():
        setattr(profile, k, v)
    db.commit()
    return profile
