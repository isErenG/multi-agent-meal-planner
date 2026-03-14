import logging
import re
from fractions import Fraction
from typing import Optional

logger = logging.getLogger(__name__)


# Unit conversions to grams (approximate)
VOLUME_TO_ML = {
    "cup": 240,
    "cups": 240,
    "c": 240,
    "tablespoon": 15,
    "tablespoons": 15,
    "tbsp": 15,
    "tbs": 15,
    "tb": 15,
    "teaspoon": 5,
    "teaspoons": 5,
    "tsp": 5,
    "ts": 5,
    "fluid ounce": 30,
    "fluid ounces": 30,
    "fl oz": 30,
    "pint": 480,
    "pints": 480,
    "pt": 480,
    "quart": 960,
    "quarts": 960,
    "qt": 960,
    "gallon": 3840,
    "gallons": 3840,
    "gal": 3840,
    "liter": 1000,
    "liters": 1000,
    "l": 1000,
    "milliliter": 1,
    "milliliters": 1,
    "ml": 1,
}

WEIGHT_TO_GRAMS = {
    "gram": 1,
    "grams": 1,
    "g": 1,
    "kilogram": 1000,
    "kilograms": 1000,
    "kg": 1000,
    "ounce": 28.35,
    "ounces": 28.35,
    "oz": 28.35,
    "pound": 453.6,
    "pounds": 453.6,
    "lb": 453.6,
    "lbs": 453.6,
}

# Count-based items with typical weights in grams
COUNT_WEIGHTS = {
    "egg": 50,
    "eggs": 50,
    "large egg": 50,
    "large eggs": 50,
    "medium egg": 44,
    "clove": 5,
    "cloves": 5,
    "garlic clove": 5,
    "slice": 30,
    "slices": 30,
    "piece": 100,
    "pieces": 100,
    "stalk": 40,
    "stalks": 40,
    "leaf": 5,
    "leaves": 5,
    "sprig": 2,
    "sprigs": 2,
    "bunch": 150,
    "head": 500,
    "can": 400,
    "cans": 400,
    "jar": 450,
    "package": 400,
    "pkg": 400,
    "small": 100,
    "medium": 150,
    "large": 200,
}

# Common ingredient-specific counts (for items without unit)
INGREDIENT_WEIGHTS = {
    "chicken breast": 170,  # one breast
    "chicken breasts": 170,
    "chicken thigh": 130,
    "chicken thighs": 130,
    "onion": 150,
    "onions": 150,
    "tomato": 150,
    "tomatoes": 150,
    "potato": 170,
    "potatoes": 170,
    "carrot": 60,
    "carrots": 60,
    "banana": 120,
    "bananas": 120,
    "apple": 180,
    "apples": 180,
    "lemon": 60,
    "lemons": 60,
    "lime": 45,
    "limes": 45,
    "orange": 130,
    "oranges": 130,
    "avocado": 200,
    "avocados": 200,
    "bell pepper": 150,
    "bell peppers": 150,
    "cucumber": 200,
    "zucchini": 200,
}


def parse_fraction(text: str) -> Optional[float]:
    """Parse a fraction string like '1/2' or '1 1/2' into a float."""
    text = text.strip()

    if not text:
        return None

    # Handle mixed numbers like "1 1/2"
    parts = text.split()
    if len(parts) == 2:
        try:
            whole = float(parts[0])
            frac = float(Fraction(parts[1]))
            return whole + frac
        except (ValueError, ZeroDivisionError):
            pass

    # Handle simple fractions like "1/2"
    if "/" in text:
        try:
            return float(Fraction(text))
        except (ValueError, ZeroDivisionError):
            pass

    # Handle decimals and integers
    try:
        return float(text)
    except ValueError:
        return None


def parse_measure(measure_str: str) -> tuple[Optional[float], Optional[str]]:
    """
    Parse a measurement string into (quantity, unit).

    Examples:
        "2 cups" -> (2.0, "cups")
        "1/2 lb" -> (0.5, "lb")
        "3" -> (3.0, None)
        "2 chicken breasts" -> (2.0, "chicken breasts")
    """
    if not measure_str or not measure_str.strip():
        return (None, None)

    text = measure_str.strip().lower()

    # Pattern: number(s) followed by optional unit
    # Handles: "2", "1/2", "1 1/2", "2 cups", "1/2 lb"
    pattern = r"^([\d\s/\.]+)?\s*(.*)$"
    match = re.match(pattern, text)

    if not match:
        return (None, text)

    qty_str = match.group(1) or ""
    unit_str = match.group(2) or ""

    quantity = parse_fraction(qty_str.strip())
    unit = unit_str.strip() if unit_str.strip() else None

    # Default to 1 if no quantity specified but there's a unit
    if quantity is None and unit:
        quantity = 1.0

    return (quantity, unit)


def to_grams(
    quantity: float,
    unit: Optional[str],
    ingredient_name: str = "",
    density_g_per_ml: float = 1.0,
) -> float:
    """
    Convert a quantity with unit to grams.

    Args:
        quantity: The numeric quantity
        unit: The unit (cups, oz, etc.) or None for count
        ingredient_name: Name of ingredient for count-based lookups
        density_g_per_ml: Density for volume conversions (default 1.0 = water)

    Returns:
        Weight in grams
    """
    if unit is None:
        # Count-based - look up ingredient weight
        ing_lower = ingredient_name.lower()
        for key, weight in INGREDIENT_WEIGHTS.items():
            if key in ing_lower:
                return quantity * weight
        # Default to 100g per unit if unknown
        return quantity * 100

    unit_lower = unit.lower()

    # Check for weight units first
    if unit_lower in WEIGHT_TO_GRAMS:
        return quantity * WEIGHT_TO_GRAMS[unit_lower]

    # Check for volume units
    if unit_lower in VOLUME_TO_ML:
        ml = quantity * VOLUME_TO_ML[unit_lower]
        return ml * density_g_per_ml

    # Check for count-based units
    if unit_lower in COUNT_WEIGHTS:
        return quantity * COUNT_WEIGHTS[unit_lower]

    # Check if unit contains ingredient name (e.g., "chicken breasts")
    for key, weight in INGREDIENT_WEIGHTS.items():
        if key in unit_lower or key in ingredient_name.lower():
            return quantity * weight

    # Fallback: treat as count with default weight
    logger.debug(f"Unknown unit '{unit}' for '{ingredient_name}', using estimate")
    return quantity * 100


def format_quantity(grams: float, ingredient_name: str = "") -> str:
    """
    Format a gram amount into a human-readable quantity.

    Args:
        grams: Weight in grams
        ingredient_name: Name of ingredient for context

    Returns:
        Formatted string like "2 cups" or "500g"
    """
    # For small amounts, use grams
    if grams < 50:
        return f"{grams:.0f}g"

    # For larger amounts, use kg if > 1000g
    if grams >= 1000:
        return f"{grams / 1000:.1f}kg"

    # Default to grams
    return f"{grams:.0f}g"


def normalize_measure(
    measure_str: str, ingredient_name: str = "", density_g_per_ml: float = 1.0
) -> dict:
    """
    Parse and convert a measure string to standardized form.

    Returns dict with:
        - original: original string
        - quantity: parsed quantity
        - unit: parsed unit
        - grams: weight in grams
        - display: formatted display string
    """
    quantity, unit = parse_measure(measure_str)

    if quantity is None:
        # Could not parse - return estimate
        return {
            "original": measure_str,
            "quantity": 1.0,
            "unit": None,
            "grams": 100.0,
            "display": measure_str or "1 serving",
            "confidence": "low",
        }

    grams = to_grams(quantity, unit, ingredient_name, density_g_per_ml)

    return {
        "original": measure_str,
        "quantity": quantity,
        "unit": unit,
        "grams": grams,
        "display": measure_str,
        "confidence": "medium" if unit in WEIGHT_TO_GRAMS else "low",
    }

