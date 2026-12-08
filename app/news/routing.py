"""Who sees which news item, by fixed rules (spec section 8). The model has no part in it.

Cells are "full", "brief" or absent. With two types a role gets the higher
cell. An item about Refoldly goes full to everyone. Urgency 3 raises only the
CEO's copy to full.
"""

FULL, BRIEF = "full", "brief"
OUR_COMPANY = "Refoldly"
RANK = {None: 0, BRIEF: 1, FULL: 2}

ALL_ROLES = ("ceo", "product", "tech", "marketing", "finance")
# type -> {role: cell}. A role missing from a row has an empty cell.
RIVAL = {
    "product": {"ceo": BRIEF, "product": FULL, "tech": BRIEF, "marketing": FULL},
    "tech": {"ceo": BRIEF, "product": BRIEF, "tech": FULL},
    "price": {"ceo": FULL, "product": FULL, "marketing": FULL, "finance": FULL},
    "policy": {"ceo": FULL, "product": FULL, "tech": BRIEF, "marketing": FULL},
    "deal": {"ceo": FULL, "marketing": BRIEF, "finance": FULL},
}


def route(item: dict, role: str) -> str | None:
    """"full", "brief" or None for this role."""
    if item["company"] == OUR_COMPANY:
        return FULL if role in ALL_ROLES else None
    best = None
    for kind in item["types"]:
        cell = RIVAL.get(kind, {}).get(role)
        if RANK[cell] > RANK[best]:
            best = cell
    if role == "ceo" and item.get("urgency") == 3:
        best = FULL
    return best
