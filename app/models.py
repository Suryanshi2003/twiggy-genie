import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.db import Base
from app.timeutil import utcnow


def gen_id() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return utcnow()


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=gen_id)
    email = Column(String, unique=True, index=True, nullable=True)
    password_hash = Column(String, nullable=True)
    name = Column(String, nullable=True)
    diet = Column(String, nullable=False)  # veg | jain | eggetarian | nonveg
    allergens = Column(JSON, nullable=False, default=list)
    city = Column(String, nullable=False)
    address = Column(String, nullable=True)
    lat = Column(Float, nullable=True)
    lng = Column(Float, nullable=True)
    budget = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=now, nullable=False)


class Token(Base):
    __tablename__ = "tokens"

    id = Column(String, primary_key=True, default=gen_id)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String, unique=True, index=True, nullable=False)
    label = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=now, nullable=False)


class Restaurant(Base):
    __tablename__ = "restaurants"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    city = Column(String, nullable=False, index=True)
    cuisine = Column(String, nullable=False, index=True)
    description = Column(Text, nullable=False, default="")
    description_safe = Column(Text, nullable=False, default="")
    description_sanitized = Column(Boolean, nullable=False, default=False)
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    rating = Column(Float, nullable=False)
    open_hours = Column(String, nullable=False)
    is_open = Column(Boolean, nullable=False, default=True)
    price_band = Column(Integer, nullable=False)

    dishes = relationship("Dish", back_populates="restaurant", lazy="selectin")


class Dish(Base):
    __tablename__ = "dishes"

    id = Column(String, primary_key=True)
    restaurant_id = Column(String, ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String, nullable=False)
    veg_type = Column(String, nullable=False)  # veg | egg | nonveg
    jain_friendly = Column(Boolean, nullable=False, default=False)
    spice_level = Column(Integer, nullable=False)
    allergens = Column(JSON, nullable=False, default=list)
    price = Column(Integer, nullable=False)
    prep_minutes = Column(Integer, nullable=False)
    rating = Column(Float, nullable=False)

    restaurant = relationship("Restaurant", back_populates="dishes")


class Cart(Base):
    __tablename__ = "carts"

    id = Column(String, primary_key=True, default=gen_id)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    restaurant_id = Column(String, ForeignKey("restaurants.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=now, onupdate=now, nullable=False)

    items = relationship("CartItem", back_populates="cart", cascade="all, delete-orphan", lazy="selectin")


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("cart_id", "dish_id", name="uq_cart_dish"),)

    id = Column(String, primary_key=True, default=gen_id)
    cart_id = Column(String, ForeignKey("carts.id", ondelete="CASCADE"), nullable=False, index=True)
    dish_id = Column(String, ForeignKey("dishes.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    added_at = Column(DateTime(timezone=True), default=now, nullable=False)

    cart = relationship("Cart", back_populates="items")


class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"

    id = Column(String, primary_key=True, default=gen_id)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    cart_fingerprint = Column(String, nullable=False)
    snapshot = Column(JSON, nullable=False)
    total = Column(Integer, nullable=False)
    high_value = Column(Boolean, nullable=False, default=False)
    high_value_acknowledged = Column(Boolean, nullable=False, default=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    order_id = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=now, nullable=False)


class Order(Base):
    __tablename__ = "orders"

    id = Column(String, primary_key=True)  # e.g. ORD-1A2B3C4D
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    restaurant_id = Column(String, ForeignKey("restaurants.id"), nullable=False)
    restaurant_name = Column(String, nullable=False)
    items = Column(JSON, nullable=False)  # [{dish_id, name, quantity, unit_price, line_total, allergens, veg_type}]
    item_count = Column(Integer, nullable=False)
    subtotal = Column(Integer, nullable=False)
    total = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="PLACED")
    eta_minutes = Column(Integer, nullable=False)
    address = Column(Text, nullable=False)
    confirmation_id = Column(String, nullable=True)
    timeline = Column(JSON, nullable=False, default=list)  # [{status, at}]
    placed_at = Column(DateTime(timezone=True), default=now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=now, nullable=False)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(String, primary_key=True, default=gen_id)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String, nullable=True)
    messages = Column(JSON, nullable=False, default=list)  # OpenAI-format message log
    created_at = Column(DateTime(timezone=True), default=now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=now, nullable=False)
