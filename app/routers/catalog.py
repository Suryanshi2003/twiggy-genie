from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.schemas import MenuOutput, SearchRestaurantsOutput
from app.services import catalog as catalog_service

router = APIRouter(prefix="/api", tags=["catalog"])


@router.get("/restaurants", response_model=SearchRestaurantsOutput)
def search_restaurants(
    query: str | None = Query(default=None, description="Free text: dish, cuisine or restaurant name"),
    cuisine: str | None = None,
    city: str | None = None,
    veg: bool | None = Query(default=None, description="true = veg only, false = non-veg only"),
    max_price: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=1, le=5),
    max_spice: int | None = Query(default=None, ge=1, le=5),
    open_only: bool = True,
    sort_by: Literal["relevance", "rating", "eta", "price"] = "relevance",
    limit: int = Query(default=8, ge=1, le=20),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return catalog_service.search_restaurants(
        db,
        user,
        query=query,
        cuisine=cuisine,
        city=city,
        veg=veg,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        min_spice=min_spice,
        max_spice=max_spice,
        open_only=open_only,
        sort_by=sort_by,
        limit=limit,
    )


@router.get("/restaurants/{restaurant_id}", response_model=MenuOutput)
def get_restaurant(restaurant_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return catalog_service.get_menu(db, user, restaurant_id)


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuOutput)
def get_menu(restaurant_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return catalog_service.get_menu(db, user, restaurant_id)
