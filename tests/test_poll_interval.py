"""Fractional polling intervals, sized to the quota the API key really has.

The documentation says 20 requests per hour; keys have since been seen with a
``RateLimit-Limit`` of 50. Polling once per vehicle costs ``60 / interval``
requests per hour, so 1.5 minutes uses 40 of 50 and leaves 10 for commands.
"""

from datetime import timedelta

import pytest
from api_mock import setup_integration
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.myskoda_publicapi.const import CONF_SPIN
from custom_components.myskoda_publicapi.utils import (
    normalize_interval,
    recommended_interval,
    requests_per_hour,
)

ENTITY_ID = "number.myskoda_publicapi_polling_interval"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(1.5, 1.5), (1.54, 1.5), (30.0, 30), ("2.25", 2.2), (0.5, 1), (5000, 1440)],
)
def test_normalize_interval(value, expected) -> None:
    """Round to 0.1 minutes, clamp, and keep whole numbers as int."""
    result = normalize_interval(value)
    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    ("limit", "vehicles", "expected"),
    [(50, 1, 1.5), (50, 2, 3), (50, 3, 4.5), (20, 1, 6), (20, 2, 12), (8, 1, 15)],
)
def test_recommended_interval(limit, vehicles, expected) -> None:
    """60 * vehicles / (limit - 10), rounded up to 0.1 minutes."""
    assert recommended_interval(limit, vehicles) == expected


def test_one_and_a_half_minutes_leave_ten_of_fifty() -> None:
    """The arithmetic behind the recommendation."""
    assert requests_per_hour(1.5, 1) == 40
    assert requests_per_hour(1.2, 1) == pytest.approx(50)


async def test_fractional_interval_from_an_automation(hass: HomeAssistant, api) -> None:
    """number.set_value accepts 1.5 and the coordinator polls every 90 s."""
    entry = await setup_integration(hass, api)
    await hass.services.async_call(
        "number", "set_value", {ATTR_ENTITY_ID: ENTITY_ID, "value": 1.5}, blocking=True
    )
    await hass.async_block_till_done()

    assert entry.options["poll_interval_in_minutes"] == 1.5
    assert entry.runtime_data.update_interval == timedelta(seconds=90)
    assert hass.states.get(ENTITY_ID).state == "1.5"
    assert hass.states.get(ENTITY_ID).attributes["step"] == 0.1


async def test_options_flow_accepts_fractions_and_recommends(
    hass: HomeAssistant, api
) -> None:
    """The dialog shows the reported limit and the recommended interval."""
    entry = await setup_integration(hass, api)
    # As if the last response had carried ``RateLimit-Limit: 50``.
    entry.runtime_data.api.rate_limit.limit = 50
    assert entry.runtime_data.rate_limit == 50

    result = await hass.config_entries.options.async_init(entry.entry_id)
    placeholders = result["description_placeholders"]
    assert placeholders["limit"] == "50"
    assert placeholders["recommended"] == "1.5"
    assert placeholders["requests_per_hour"] == "2"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "poll_interval_in_minutes": 1.5,
            CONF_SPIN: "",
            "refresh_after_command": True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.runtime_data.poll_interval == 1.5
    assert entry.runtime_data.update_interval == timedelta(seconds=90)


async def test_documented_limit_is_the_fallback(hass: HomeAssistant, api) -> None:
    """Before a header arrives the documented 20 per hour applies."""
    entry = await setup_integration(hass, api)
    entry.runtime_data.api.rate_limit.limit = None
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["description_placeholders"]["limit"] == "20"
    assert result["description_placeholders"]["recommended"] == "6"
