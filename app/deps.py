from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Token, User
from app.security import hash_token

bearer_scheme = HTTPBearer(auto_error=False)


def resolve_user_by_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    row = db.scalar(select(Token).where(Token.token_hash == hash_token(token.strip())))
    if row is None:
        return None
    return db.get(User, row.user_id)


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail={"code": "UNAUTHORIZED", "message": "Missing or invalid bearer token."},
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    token = credentials.credentials if credentials else None
    user = resolve_user_by_token(db, token)
    if user is None:
        raise unauthorized()
    return user
