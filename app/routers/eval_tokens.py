from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import EvalTokenOut, EvalTokenRequest
from app.services.users import create_user, issue_token

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token", response_model=EvalTokenOut)
def create_eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)):
    """Create a fresh user with the given profile and return a bearer token.

    Used by automated tests and the eval script; the token works for REST and /mcp.
    """
    user = create_user(
        db,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
        address=payload.address,
        lat=payload.lat,
        lng=payload.lng,
        name="Eval User",
    )
    token = issue_token(db, user, label="eval")
    return EvalTokenOut(
        token=token,
        user_id=user.id,
        profile={
            "diet": user.diet,
            "allergens": list(user.allergens or []),
            "city": user.city,
            "budget": user.budget,
        },
    )
