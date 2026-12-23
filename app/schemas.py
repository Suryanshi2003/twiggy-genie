"""Pydantic request/response models. MCP tools use the *Output models as their
typed output schemas; REST endpoints reuse the same shapes."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# --------------------------------------------------------------------------- auth


class SignupRequest(BaseModel):
    email: str
    password: str = Field(min_length=6, max_length=128)
    name: str | None = Field(default=None, max_length=80)
    diet: str = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    city: str
    address: str | None = Field(default=None, max_length=300)
    budget: int | None = Field(default=None, ge=0, le=100000)
    lat: float | None = None
    lng: float | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1] or len(v) > 254:
            raise ValueError("Enter a valid email address.")
        return v


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    diet: str | None = None
    allergens: list[str] | None = None
    city: str | None = None
    address: str | None = Field(default=None, max_length=300)
    budget: int | None = Field(default=None, ge=0, le=100000)
    lat: float | None = None
    lng: float | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str | None
    name: str | None
    diet: str
    allergens: list[str]
    city: str
    address: str | None
    lat: float | None
    lng: float | None
    budget: int | None
    created_at: Any


class AuthOut(BaseModel):
    token: str
    user: UserOut


class EvalTokenRequest(BaseModel):
    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int | None = Field(default=None, ge=0, le=100000)
    address: str | None = None
    lat: float | None = None
    lng: float | None = None


class EvalTokenOut(BaseModel):
    token: str
    user_id: str
    profile: dict


# --------------------------------------------------------------------------- catalog


class DishOut(BaseModel):
    id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    prep_minutes: int
    eta_minutes: int
    rating: float
    compatible: bool = True
    incompatible_reasons: list[str] | None = None


class RestaurantCard(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    price_band: int
    open_hours: str
    is_open: bool
    distance_km: float | None = None
    eta_minutes: int | None = None


class SearchRestaurantItem(RestaurantCard):
    total_matching_dishes: int
    cheapest_matching_price: int
    matched_dishes: list[DishOut]


class SearchRestaurantsOutput(BaseModel):
    restaurants: list[SearchRestaurantItem]
    count: int
    total_restaurants_matched: int
    applied_filters: dict[str, Any]
    message: str | None = None


class MenuOutput(BaseModel):
    restaurant: RestaurantCard
    dishes: list[DishOut]
    dish_count: int
    compatible_dish_count: int
    note: str | None = None


# --------------------------------------------------------------------------- cart


class CartRestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    is_open: bool
    rating: float


class CartItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    prep_minutes: int
    eta_minutes: int
    compatible: bool = True


class CartOutput(BaseModel):
    restaurant: CartRestaurantOut | None = None
    items: list[CartItemOut] = Field(default_factory=list)
    item_count: int = 0
    line_count: int = 0
    subtotal: int = 0
    total: int = 0
    eta_minutes: int | None = None
    fingerprint: str
    warnings: list[str] = Field(default_factory=list)


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = 1


# --------------------------------------------------------------------------- orders


class PreviewRequest(BaseModel):
    acknowledge_high_value: bool = False


class PlaceOrderRequest(BaseModel):
    confirmation_id: str


class PreviewRestaurantOut(BaseModel):
    id: str
    name: str


class PreviewItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class PreviewOutput(BaseModel):
    confirmation_id: str
    expires_at: str
    expires_in_seconds: int
    restaurant: PreviewRestaurantOut
    items: list[PreviewItemOut]
    item_count: int
    subtotal: int
    total: int
    eta_minutes: int
    budget: int | None
    over_budget: bool
    high_value: bool
    high_value_limit: int
    high_value_acknowledged: bool
    requires_extra_confirmation: bool
    message: str


class OrderItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str | None = None
    jain_friendly: bool | None = None
    spice_level: int | None = None
    allergens: list[str] = Field(default_factory=list)


class OrderRestaurantOut(BaseModel):
    id: str
    name: str


class TimelineEntry(BaseModel):
    status: str
    at: str


class OrderOutput(BaseModel):
    order_id: str
    status: str
    restaurant: OrderRestaurantOut
    items: list[OrderItemOut]
    item_count: int
    subtotal: int
    total: int
    eta_minutes: int
    address: str
    placed_at: str
    updated_at: str | None
    cancelled_at: str | None
    timeline: list[TimelineEntry]
    stages: list[str]
    can_cancel: bool
    next_status: str | None
    next_change_in_seconds: float | None


class OrderListOutput(BaseModel):
    orders: list[OrderOutput]
    count: int


# --------------------------------------------------------------------------- chat


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None


SortBy = Literal["relevance", "rating", "eta", "price"]
