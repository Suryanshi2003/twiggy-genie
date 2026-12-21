import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import ARRAY

from app.db import Base

def gen_id() -> str:
    return str(uuid.uuid4())

def now() -> datetime:
    return datetime.now(timezone.utc)

# --users--
class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=gen_id)
    email = Column(String, unique=True, index=True, nullable=True)   #can be null
    password_hash = Column(String, nullable=True)                    #can be null
    diet = Column(String, nullable=False)
    allergens = Column(ARRAY(String), nullable=False, default=list)
    city = Column(String, nullable=False)
    address = Column(String, nullable=True)
    budget = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=now, nullable=False)

# --tokens--
class Token(Base):
    __tablename__ = "tokens"

    id = Column(String, primary_key=True, default=gen_id)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String, unique=True, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=now, nullable=False)