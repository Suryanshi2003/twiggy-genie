"""Hard safety rules shared by REST, MCP tools and the agent.

These are enforced in code at add_to_cart / preview_order / place_order.
The agent prompt can ask nicely; these functions are what actually say no.
"""

from dataclasses import dataclass, field

DIETS = ("veg", "jain", "eggetarian", "nonveg")
_DIET_ALIASES = {
    "veg": "veg",
    "vegetarian": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "egg": "eggetarian",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "non veg": "nonveg",
    "nonvegetarian": "nonveg",
    "non-vegetarian": "nonveg",
}


def normalize_diet(diet: str | None) -> str:
    key = (diet or "").strip().lower()
    if key not in _DIET_ALIASES:
        raise ValueError(f"Unsupported diet {diet!r}. Use one of: {', '.join(DIETS)}.")
    return _DIET_ALIASES[key]


@dataclass
class Compatibility:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    message: str | None = None


def _diet_check(diet: str, dish) -> tuple[bool, str | None]:
    if diet == "nonveg":
        return True, None
    if diet == "veg":
        if dish.veg_type == "veg":
            return True, None
        return False, f"not vegetarian (contains {dish.veg_type})"
    if diet == "jain":
        if dish.veg_type != "veg":
            return False, f"not vegetarian (contains {dish.veg_type})"
        if not dish.jain_friendly:
            return False, "not Jain-friendly"
        return True, None
    if diet == "eggetarian":
        if dish.veg_type in ("veg", "egg"):
            return True, None
        return False, "contains meat/fish (not eggetarian)"
    return False, f"unknown diet {diet!r}"


def check_dish(dish, *, diet: str, allergens: list[str] | None) -> Compatibility:
    """Can this user safely eat this dish?"""
    reasons: list[str] = []
    messages: list[str] = []

    diet_ok, diet_msg = _diet_check(diet, dish)
    if not diet_ok:
        reasons.append(f"diet:{diet}")
        messages.append(f"breaks your {diet} diet ({diet_msg})")

    dish_allergens = [str(a).lower() for a in (dish.allergens or [])]
    blocked = [a for a in (allergens or []) if a.lower() in dish_allergens]
    for allergen in blocked:
        reasons.append(f"allergen:{allergen}")
        messages.append(f"contains {allergen.replace('_', ' ')} (in your allergen list)")

    if not reasons:
        return Compatibility(ok=True)
    return Compatibility(ok=False, reasons=reasons, message="; ".join(messages))


def check_dish_for_user(dish, user) -> Compatibility:
    return check_dish(dish, diet=user.diet, allergens=user.allergens or [])
