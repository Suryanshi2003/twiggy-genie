"""Account helpers shared by the auth router and the eval-token endpoint."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ServiceError
from app.geo import CITY_CENTERS
from app.models import Token, User
from app.security import generate_token, hash_password, hash_token, normalize_allergens
from app.services.guardrails import normalize_diet


def canonical_city(city: str) -> str:
    raw = (city or "").strip()
    for name in CITY_CENTERS:
        if name.lower() == raw.lower():
            return name
    raise ServiceError(
        "UNSUPPORTED_CITY",
        f"Unknown city {raw!r}. Supported cities: {', '.join(sorted(CITY_CENTERS.keys()))}.",
        status_code=422,
    )


def parse_diet(diet: str) -> str:
    try:
        return normalize_diet(diet)
    except ValueError as exc:
        raise ServiceError("INVALID_DIET", str(exc), status_code=422) from exc


def issue_token(db: Session, user: User, label: str | None = None) -> str:
    plain = generate_token()
    db.add(Token(user_id=user.id, token_hash=hash_token(plain), label=label))
    db.commit()
    return plain


def create_user(
    db: Session,
    *,
    diet: str,
    city: str,
    allergens: list[str] | None = None,
    budget: int | None = None,
    email: str | None = None,
    password: str | None = None,
    name: str | None = None,
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> User:
    if email:
        email = email.strip().lower()
        existing = db.scalar(select(User.id).where(User.email == email))
        if existing:
            raise ServiceError("EMAIL_TAKEN", "An account with this email already exists.", status_code=409)
    user = User(
        email=email,
        password_hash=hash_password(password) if password else None,
        name=name,
        diet=parse_diet(diet),
        allergens=normalize_allergens(allergens),
        city=canonical_city(city),
        address=address,
        lat=lat,
        lng=lng,
        budget=budget,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
