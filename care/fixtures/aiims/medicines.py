"""The AIIMS New Delhi rate-contract formulary as CARE product definitions.

`data/aiims_formulary.json` holds the 1,513 drugs, consumables and nutrition
products from the Hospital Stores rate-contract annexures (tenders 39/H, 29/H
and 08/H, 2025-26), normalised into dosage forms, routes, ingredient strengths
and 29 therapeutic categories. Each product keeps its tender row, the strength
as listed, its annual consumption and any review notes on suspect source values.

They load once as shared product definitions (no facility), like the stocked
items in `formulary.py`, so the prescribing picker offers them at every campus.
Their category tree, "AIIMS rate-contract formulary", sits at the main campus.
A tender product whose name matches a stocked item is skipped, so the picker
shows the stocked (dispensable) one rather than two of the same.
"""

import json
import re
from pathlib import Path

from care.emr.models.product_knowledge import ProductKnowledge

DATA = Path(__file__).with_name("data") / "aiims_formulary.json"
ROOT_TITLE = "AIIMS rate-contract formulary"


def catalogue():
    return json.loads(DATA.read_text())


def slug(ref):
    """`39/H/Drugs/2025-26#12` -> `rc-39h-12`: short, stable, one per tender row."""
    tender, row = ref.split("#")
    number, letter = re.match(r"(\d+)/(\w)", tender).groups()
    return f"rc-{number}{letter.lower()}-{row}"


def ingredients(product):
    """CARE needs every ingredient's strength as both a ratio and a quantity.

    `500 mg` (per tablet) becomes 500 mg / 1 tablet; `200 mg/5 mL` keeps its
    ratio with 200 mg as the quantity. If any ingredient has no strength (the
    tender left it out), the product goes without an ingredient list rather
    than a partial one.
    """
    out = []
    for item in product["ingredients"]:
        strength = item.get("strength")
        if not strength:
            return []
        if "ratio" in strength:
            ratio = strength["ratio"]
            quantity = ratio["numerator"]
        else:
            quantity = strength["quantity"]
            ratio = {
                "numerator": quantity,
                "denominator": {"value": "1", "unit": product["unit"]},
            }
        out.append({**item, "strength": {"ratio": ratio, "quantity": quantity}})
    return out


def payload(product, category):
    # The product definition has no free-text field: the listed strength, annual
    # requirement and review notes stay in the data file, keyed by tender row.
    return {
        "name": product["name"][:255],
        "base_unit": product["unit"],
        "slug_value": slug(product["ref"]),
        "alternate_identifier": f"AIIMS-ND {', '.join(product['sources'])}",
        "product_type": product["type"],
        "status": "active",
        "category": category,
        "names": [{"name_type": "original_name", "name": product["generic"]}],
        "definitional": {
            "dosage_form": product["form"],
            "intended_routes": product["routes"],
            "ingredients": ingredients(product),
            "nutrients": [],
            "drug_characteristic": [],
        },
        "storage_guidelines": [],
    }


def load(api, facility_id):
    """Create the category tree at `facility_id` and the shared product
    definitions; return how many products were made."""
    data = catalogue()
    root = api.create_resource_category(
        facility_id, ROOT_TITLE, "product_knowledge", slug_value="pk-rc-formulary"
    )
    categories = {}
    for cat in data["categories"]:
        parent = categories[cat["parent"]] if cat["parent"] else root.slug
        categories[cat["slug"]] = api.create_resource_category(
            facility_id,
            cat["title"],
            "product_knowledge",
            slug_value=f"pk-rc-{cat['slug']}"[:50],
            parent=parent,
        ).slug
    stocked = {
        name.lower() for name in ProductKnowledge.objects.values_list("name", flat=True)
    }
    made = 0
    for product in data["products"]:
        if product["name"].lower() in stocked:
            continue
        api.create_product_knowledge(
            **payload(product, categories[product["category"]])
        )
        made += 1
    return made
