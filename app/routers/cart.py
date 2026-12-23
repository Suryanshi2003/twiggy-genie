from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.schemas import AddToCartRequest, CartOutput
from app.services import cart as cart_service

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartOutput)
def view_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.get_cart_snapshot(db, user)


@router.post("/items", response_model=CartOutput)
def add_item(payload: AddToCartRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.add_to_cart(db, user, payload.dish_id, payload.quantity)


@router.delete("/items/{dish_id}", response_model=CartOutput)
def remove_item(dish_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.remove_cart_item(db, user, dish_id)


@router.delete("", response_model=CartOutput)
def clear_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.clear_cart(db, user)
