"""Unit tests for Pydantic models."""

import pytest
import importlib.util
from pathlib import Path

# Import directly to avoid circular import issues with __init__.py
spec = importlib.util.spec_from_file_location(
    "nutritionist_models",
    Path(__file__).parent.parent.parent / "src" / "agents" / "nutritionist" / "models.py"
)
nutritionist_models = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nutritionist_models)
PortionAdjustment = nutritionist_models.PortionAdjustment
IngredientSubstitution = nutritionist_models.IngredientSubstitution

from src.api.models import ConfidenceLevel


class TestPortionAdjustment:
    """Tests for PortionAdjustment model."""

    def test_valid_portion_adjustment(self):
        """Test creating a valid portion adjustment."""
        adjustment = PortionAdjustment(
            day="monday",
            meal_type="dinner",
            recipe_name="Chicken Curry",
            current_servings=1.0,
            recommended_servings=1.5,
            reason="Increase protein intake",
        )
        assert adjustment.day == "monday"
        assert adjustment.meal_type == "dinner"
        assert adjustment.current_servings == 1.0
        assert adjustment.recommended_servings == 1.5

    def test_servings_clamping(self):
        """Test that servings are clamped to minimum 0.5."""
        adjustment = PortionAdjustment(
            day="tuesday",
            meal_type="lunch",
            recipe_name="Salad",
            current_servings=0.1,  # Below minimum
            recommended_servings=0.2,  # Below minimum
            reason="Test clamping",
        )
        assert adjustment.current_servings >= 0.5
        assert adjustment.recommended_servings >= 0.5

    def test_invalid_servings_handling(self):
        """Test handling of invalid serving values."""
        adjustment = PortionAdjustment(
            day="wednesday",
            meal_type="breakfast",
            recipe_name="Oatmeal",
            current_servings="invalid",  # Will be clamped to 1.0
            recommended_servings=-5,  # Will be clamped to 0.5
            reason="Test invalid values",
        )
        assert adjustment.current_servings >= 0.5
        assert adjustment.recommended_servings >= 0.5


class TestIngredientSubstitution:
    """Tests for IngredientSubstitution model."""

    def test_valid_substitution(self):
        """Test creating a valid ingredient substitution."""
        substitution = IngredientSubstitution(
            original_ingredient="chicken breast",
            substitute_ingredient="tofu",
            substitute_canonical_id="ing:tofu",
            reason="increase_protein",
            quantity_adjustment=1.2,
            makes_sense=True,
            confidence=ConfidenceLevel.HIGH,
        )
        assert substitution.original_ingredient == "chicken breast"
        assert substitution.substitute_ingredient == "tofu"
        assert substitution.substitute_canonical_id == "ing:tofu"
        assert substitution.makes_sense is True
        assert substitution.confidence == ConfidenceLevel.HIGH

    def test_default_quantity_adjustment(self):
        """Test default quantity adjustment is 1.0."""
        substitution = IngredientSubstitution(
            original_ingredient="rice",
            substitute_ingredient="quinoa",
            substitute_canonical_id="ing:quinoa",
            reason="increase_protein",
            makes_sense=True,
        )
        assert substitution.quantity_adjustment == 1.0

    def test_default_confidence(self):
        """Test default confidence level."""
        substitution = IngredientSubstitution(
            original_ingredient="milk",
            substitute_ingredient="almond_milk",
            substitute_canonical_id="ing:almond_milk",
            reason="remove_allergen",
            makes_sense=True,
        )
        assert substitution.confidence == ConfidenceLevel.MEDIUM

