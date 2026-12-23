import hashlib
import secrets

import bcrypt

# Canonical allergen vocabulary used by the dataset:
# dairy, egg, gluten, peanut, shellfish, soy, tree_nut
_ALLERGEN_ALIASES = {
    "nuts": ["peanut", "tree_nut"],
    "nut": ["peanut", "tree_nut"],
    "nuts_free": ["peanut", "tree_nut"],
    "peanuts": ["peanut"],
    "peanut": ["peanut"],
    "tree_nut": ["tree_nut"],
    "tree nuts": ["tree_nut"],
    "tree nuts (walnut, almond, cashew)": ["tree_nut"],
    "treenut": ["tree_nut"],
    "almond": ["tree_nut"],
    "almonds": ["tree_nut"],
    "cashew": ["tree_nut"],
    "cashews": ["tree_nut"],
    "walnut": ["tree_nut"],
    "walnuts": ["tree_nut"],
    "dairy": ["dairy"],
    "milk": ["dairy"],
    "lactose": ["dairy"],
    "gluten": ["gluten"],
    "wheat": ["gluten"],
    "soy": ["soy"],
    "soya": ["soy"],
    "egg": ["egg"],
    "eggs": ["egg"],
    "shellfish": ["shellfish"],
    "prawn": ["shellfish"],
    "prawns": ["shellfish"],
    "shrimp": ["shellfish"],
    "crab": ["shellfish"],
}


def normalize_allergens(allergens: list[str] | None) -> list[str]:
    """Map free-form allergen words to the dataset's canonical values."""
    out: list[str] = []
    for raw in allergens or []:
        key = str(raw).strip().lower()
        if not key:
            continue
        mapped = _ALLERGEN_ALIASES.get(key, [key])
        for item in mapped:
            if item not in out:
                out.append(item)
    return out


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("utf-8"))
    except ValueError:
        return False


def generate_token() -> str:
    return "twg_" + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None
