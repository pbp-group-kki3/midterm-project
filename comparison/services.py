import math
from main.services.openfoodfacts import get_product
from main.services.grading import GREEN_POINTS, NUTRI_POINTS, grade_value, spoonfeed_grade

# === PRODUCTS RETRIEVAL FOR COMPARISON ===
def load_comparison_products(barcodes):
    products = []
    unavailable_barcodes = []

    for barcode in barcodes:
        product = get_product(barcode)

        if not product:
            unavailable_barcodes.append(barcode)
            continue

        product = product.copy()
        product["compare_barcode"] = barcode

        grading = spoonfeed_grade(product)
        product["compare_grade"] = grading["grade"]
        product["compare_score"] = grading["score"]

        product["compare_nutri"] = normalize_grade(
            product.get("nutriscore_grade")
        )
        green_grade = normalize_grade(product.get("ecoscore_grade"), GREEN_POINTS)
        product["compare_green"] = grade_value(green_grade, GREEN_POINTS)
        product["compare_nova"] = normalize_nova(
            product.get("nova_group")
        )

        products.append(product)

    return products, unavailable_barcodes

# === SECTION BUILDER ===
def build_comparison_sections(products, nutrition_rows):
    return [
        {
            "title": "Scores",
            "rows": build_score_rows(products),
        },
        {
            "title": "Nutrition per 100 g/ml",
            "rows": nutrition_rows,
        },
        {
            "title": "Labels and allergens",
            "rows": build_label_rows(products),
        },
    ]

# === SCORES ===
def normalize_grade(value, points=NUTRI_POINTS):
    if not isinstance(value, str):
        return None

    grade = value.strip().lower()
    return grade if grade in points else None


def normalize_nova(value):
    number = get_numeric_value(value)

    if number in (1, 2, 3, 4):
        return int(number)

    return None


def build_ranked_cells(displays, ranks):
    available_ranks = [rank for rank in ranks if rank is not None]
    best_rank = None

    if len(available_ranks) >= 2 and len(set(available_ranks)) > 1:
        best_rank = min(available_ranks)

    return [
        {
            "display": display,
            "is_better": best_rank is not None and rank == best_rank,
        }
        for display, rank in zip(displays, ranks)
    ]


def build_score_rows(products):
    displays = []
    ranks = []

    for product in products:
        score = get_numeric_value(product.get("compare_score"))
        grade = product.get("compare_grade", "?")

        if score is None:
            displays.append("Not available")
            ranks.append(None)
        else:
            displays.append(f"{grade} ({score:g})")
            ranks.append(-score)

    rows = [
        {
            "label": "SpoonFeed grade",
            "cells": build_ranked_cells(displays, ranks),
        },
    ]

    for label, field, points in [
        ("Nutri-Score", "nutriscore_grade", NUTRI_POINTS),
        ("Green-Score", "ecoscore_grade", GREEN_POINTS),
    ]:
        grades = [
            normalize_grade(product.get(field), points)
            for product in products
        ]

        displays = [
            grade_value(grade, points) if grade else "Not available"
            for grade in grades
        ]

        ranks = [-points[grade] if grade is not None else None for grade in grades]

        rows.append({
            "label": label,
            "cells": build_ranked_cells(displays, ranks),
        })

    nova_values = [
        normalize_nova(product.get("nova_group"))
        for product in products
    ]

    rows.append({
        "label": "Processing (NOVA)",
        "cells": build_ranked_cells(
            [
                str(value) if value is not None else "Not available"
                for value in nova_values
            ],
            nova_values,
        ),
    })

    return rows


def format_tags(tags):
    if not isinstance(tags, list):
        return "Not available"

    names = []

    for tag in tags:
        if not isinstance(tag, str):
            continue

        name = tag.split(":", 1)[-1].replace("-", " ").strip()

        if name and name not in names:
            names.append(name)

    return ", ".join(names) if names else "Not available"


def build_label_rows(products):
    return [
        {
            "label": label,
            "cells": [
                {
                    "display": format_tags(product.get(field)),
                    "is_better": False,
                }
                for product in products
            ],
        }
        for label, field in [
            ("Labels", "labels_tags"),
            ("Allergens", "allergens_tags"),
        ]
    ]

# === NUTRITIONS ===
NUTRIENT_RULES = [
    ("Energy", "energy-kcal_100g", "kcal", "lower"),
    ("Fat", "fat_100g", "g", "lower"),
    ("Saturated fat", "saturated-fat_100g", "g", "lower"),
    ("Sugars", "sugars_100g", "g", "lower"),
    ("Protein", "proteins_100g", "g", "higher"),
    ("Fiber", "fiber_100g", "g", "higher"),
    ("Salt", "salt_100g", "g", "lower"),
]


def get_numeric_value(value):
    if value is None or isinstance(value, bool):
        return None

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(number) or number < 0:
        return None

    return number


def build_nutrition_rows(products):
    rows = []

    for label, field, unit, direction in NUTRIENT_RULES:
        values = []

        for product in products:
            nutriments = product.get("nutriments") or {}
            value = get_numeric_value(nutriments.get(field))
            values.append(value)

        available_values = [value for value in values if value is not None]
        best_value = None

        if len(available_values) >= 2 and len(set(available_values)) > 1:
            if direction == "lower":
                best_value = min(available_values)
            else:
                best_value = max(available_values)

        cells = []

        for value in values:
            cells.append({
                "display": (
                    f"{value:.2f}".rstrip("0").rstrip(".") + f" {unit}"
                    if value is not None
                    else "Not available"
                ),
                "is_better": (
                    best_value is not None and value == best_value
                ),
            })

        rows.append({
            "label": label,
            "cells": cells,
        })

    return rows