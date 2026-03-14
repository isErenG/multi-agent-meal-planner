"""Pytest configuration and fixtures."""

import pytest
from unittest.mock import patch, MagicMock


@pytest.fixture(autouse=True)
def set_temperature_zero():
    """Automatically set temperature=0 in settings for all tests."""
    with patch("src.utils.config.get_settings") as mock_settings:
        # Create mock settings with temperature=0
        mock_settings_instance = MagicMock()
        mock_settings_instance.temperature = 0.0
        mock_settings_instance.model_name = "gpt-4"
        mock_settings_instance.openai_api_key = "test-key"
        mock_settings_instance.anthropic_api_key = None
        mock_settings_instance.max_iterations = 5
        mock_settings.return_value = mock_settings_instance
        yield mock_settings

