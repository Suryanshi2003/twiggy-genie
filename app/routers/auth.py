from fastapi import APIRouter, Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.errors import ServiceError
from app.models import Token, User
from app.schemas import AuthOut, LoginRequest, ProfileUpdate, SignupRequest, UserOut
from app.security import extract_bearer, hash_password, hash_token, normalize_allergens, verify_password
from app.services import preferences
from app.services.users import canonical_city, create_user, issue_token, parse_diet

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/signup", response_model=AuthOut, status_code=201)
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    user = create_user(
        db,
        email=payload.email,
        password=payload.password,
        name=(payload.name or "").strip() or None,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        address=payload.address,
        budget=payload.budget,
        lat=payload.lat,
        lng=payload.lng,
    )
    token = issue_token(db, user, label="signup")
    return AuthOut(token=token, user=UserOut.model_validate(user))


@router.post("/auth/login", response_model=AuthOut)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise ServiceError("INVALID_CREDENTIALS", "Incorrect email or password.", status_code=401)
    token = issue_token(db, user, label="login")
    return AuthOut(token=token, user=UserOut.model_validate(user))


@router.post("/auth/logout", status_code=204)
def logout(authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
    token = extract_bearer(authorization)
    if token:
        row = db.scalar(select(Token).where(Token.token_hash == hash_token(token)))
        if row:
            db.delete(row)
            db.commit()
    return None


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)


@router.put("/me", response_model=UserOut)
def update_me(payload: ProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db_user = db.get(User, user.id)
    data = payload.model_dump(exclude_unset=True)
    if "diet" in data and data["diet"] is not None:
        db_user.diet = parse_diet(data["diet"])
    if "city" in data and data["city"] is not None:
        db_user.city = canonical_city(data["city"])
    if "allergens" in data and data["allergens"] is not None:
        db_user.allergens = normalize_allergens(data["allergens"])
    for field in ("name", "address", "budget", "lat", "lng"):
        if field in data:
            setattr(db_user, field, data[field])
    db.commit()
    db.refresh(db_user)
    return UserOut.model_validate(db_user)


@router.post("/me/password")
def change_password(payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current = str(payload.get("current_password") or "")
    new = str(payload.get("new_password") or "")
    db_user = db.get(User, user.id)
    if not verify_password(current, db_user.password_hash):
        raise ServiceError("INVALID_CREDENTIALS", "Current password is incorrect.", status_code=401)
    if len(new) < 6:
        raise ServiceError("WEAK_PASSWORD", "New password must be at least 6 characters.", status_code=422)
    db_user.password_hash = hash_password(new)
    db.commit()
    return {"ok": True}


@router.get("/me/preferences")
def get_preferences(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    usual = preferences.usual_order_summary(db, user)
    return {"usual": usual, "suggestions": preferences.suggestions(db, user), "time_of_day": preferences.time_of_day()}
