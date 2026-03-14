"""Unit tests for ingredient normalization."""

import pytest

from src.tools.normalization.ingredient_map import (
    get_ingredient_mapper,
    normalize_ingredient,
)
from src.tools.normalization.units import (
    parse_fraction,
    parse_measure,
    to_grams,
    normalize_measure,
)


class TestIngredientMapper:
    """Tests for ingredient name normalization."""

    def test_normalize_known_ingredient(self):
        """Test normalizing a known ingredient."""
        result = normalize_ingredient("chicken breast")
        assert result["matched"] is True
        assert result["canonical_id"] == "ing:chicken_breast"
        assert "chicken" in result["display_name"].lower()

    def test_normalize_with_synonyms(self):
        """Test normalizing using synonyms."""
        result = normalize_ingredient("boneless chicken")
        assert result["matched"] is True
        assert result["canonical_id"] == "ing:chicken_breast"

    def test_normalize_unknown_ingredient(self):
        """Test normalizing an unknown ingredient."""
        result = normalize_ingredient("dragon fruit extract")
        assert result["matched"] is False
        assert "dragon" in result["canonical_id"]

    def test_allergen_detection(self):
        """Test that allergens are detected."""
        result = normalize_ingredient("peanuts")
        assert "peanut" in result["allergen_flags"]

    def test_dairy_allergen(self):
        """Test dairy allergen detection."""
        result = normalize_ingredient("milk")
        assert "dairy" in result["allergen_flags"]


class TestUnitParsing:
    """Tests for measurement parsing."""

    def test_parse_simple_fraction(self):
        """Test parsing simple fractions."""
        assert parse_fraction("1/2") == 0.5
        assert parse_fraction("1/4") == 0.25
        assert parse_fraction("3/4") == 0.75

    def test_parse_mixed_number(self):
        """Test parsing mixed numbers."""
        assert parse_fraction("1 1/2") == 1.5
        assert parse_fraction("2 1/4") == 2.25

    def test_parse_integer(self):
        """Test parsing integers."""
        assert parse_fraction("2") == 2.0
        assert parse_fraction("10") == 10.0

    def test_parse_decimal(self):
        """Test parsing decimals."""
        assert parse_fraction("1.5") == 1.5
        assert parse_fraction("0.75") == 0.75

    def test_parse_measure_with_unit(self):
        """Test parsing measure strings with units."""
        qty, unit = parse_measure("2 cups")
        assert qty == 2.0
        assert unit == "cups"

    def test_parse_measure_fraction_unit(self):
        """Test parsing fractional measures."""
        qty, unit = parse_measure("1/2 lb")
        assert qty == 0.5
        assert unit == "lb"

    def test_parse_measure_no_unit(self):
        """Test parsing measures without units."""
        qty, unit = parse_measure("3")
        assert qty == 3.0
        assert unit is None

    def test_parse_measure_empty(self):
        """Test parsing empty measure."""
        qty, unit = parse_measure("")
        assert qty is None
        assert unit is None


class TestGramConversion:
    """Tests for converting to grams."""

    def test_convert_weight_units(self):
        """Test converting weight units to grams."""
        assert to_grams(1, "lb", "") == pytest.approx(453.6, rel=0.01)
        assert to_grams(1, "oz", "") == pytest.approx(28.35, rel=0.01)
        assert to_grams(100, "g", "") == 100

    def test_convert_volume_units(self):
        """Test converting volume units (with default density)."""
        # 1 cup = 240ml, density 1 = 240g
        assert to_grams(1, "cup", "") == pytest.approx(240, rel=0.01)
        assert to_grams(1, "tbsp", "") == pytest.approx(15, rel=0.01)

    def test_convert_count_units(self):
        """Test converting count-based units."""
        # Eggs are ~50g each, so 2 eggs = 100g
        # Note: The actual implementation may vary, so we test that it returns a reasonable value
        result = to_grams(2, None, "eggs")
        assert result > 0
        # Eggs are typically 50-60g each, so 2 eggs should be 100-120g
        assert 80 <= result <= 150

    def test_normalize_measure_complete(self):
        """Test complete measure normalization."""
        result = normalize_measure("2 cups", "flour", 0.53)
        assert result["quantity"] == 2.0
        assert result["unit"] == "cups"
        assert result["grams"] > 0

