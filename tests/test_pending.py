"""Settings sent to the vehicle are shown until the vehicle confirms them."""

from datetime import timedelta
from http import HTTPStatus

import pytest
from api_mock import mock_vehicle
from fixtures import VIN_BEV
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from test_api_1_2 import bev, setup_with, url
from test_api_1_3 import operations_1_3

from custom_components.myskoda_publicapi.const import (
    CONF_REFRESH_AFTER_COMMAND,
    PENDING_VALUE_TIMEOUT,
)

SELECT = "select.my_enyaq_charging_current"
OPTIONS = {CONF_REFRESH_AFTER_COMMAND: False}


def payload(current: str) -> dict:
    """Return the BEV reporting a charging current, with the level select."""
    data = bev(operations=operations_1_3("chargingCurrent"))
    data["vehicle"]["charging"]["settings"]["maxChargeCurrentAc"] = current
    return data


async def poll(hass: HomeAssistant, entry, api, reported: dict) -> None:
    """Answer the next poll with ``reported`` and run it."""
    api.clear()
    mock_vehicle(api, VIN_BEV, reported)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def select_reduced(hass: HomeAssistant, api) -> None:
    """Send REDUCED through the select."""
    api.put(url("charging/current"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: SELECT, "option": "reduced"},
        blocking=True,
    )


async def test_select_shows_requested_value_until_confirmed(
    hass: HomeAssistant, api
) -> None:
    """The select does not jump back while the vehicle has not reported yet."""
    entry = await setup_with(hass, api, payload("MAXIMUM"), options=OPTIONS)
    assert hass.states.get(SELECT).state == "maximum"

    await select_reduced(hass, api)
    assert hass.states.get(SELECT).state == "reduced"

    # The vehicle still reports the old value: keep showing the request.
    await poll(hass, entry, api, payload("MAXIMUM"))
    assert hass.states.get(SELECT).state == "reduced"

    # Confirmed: from now on the reported value is shown again.
    await poll(hass, entry, api, payload("REDUCED"))
    assert hass.states.get(SELECT).state == "reduced"
    await poll(hass, entry, api, payload("MAXIMUM"))
    assert hass.states.get(SELECT).state == "maximum"


async def test_unconfirmed_value_expires(hass: HomeAssistant, api, freezer) -> None:
    """A command the vehicle never applies does not stick."""
    entry = await setup_with(hass, api, payload("MAXIMUM"), options=OPTIONS)
    await select_reduced(hass, api)
    assert hass.states.get(SELECT).state == "reduced"

    freezer.tick(PENDING_VALUE_TIMEOUT + timedelta(seconds=1))
    await poll(hass, entry, api, payload("MAXIMUM"))
    assert hass.states.get(SELECT).state == "maximum"


async def test_failed_command_keeps_reported_value(hass: HomeAssistant, api) -> None:
    """A rejected command shows nothing pending."""
    await setup_with(hass, api, payload("MAXIMUM"), options=OPTIONS)
    api.put(url("charging/current"), status=HTTPStatus.INTERNAL_SERVER_ERROR)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "select",
            "select_option",
            {ATTR_ENTITY_ID: SELECT, "option": "reduced"},
            blocking=True,
        )
    assert hass.states.get(SELECT).state == "maximum"


async def test_charging_limit_shows_requested_value(hass: HomeAssistant, api) -> None:
    """The charging limit keeps the requested value until confirmed."""
    entry = await setup_with(hass, api, payload("MAXIMUM"), options=OPTIONS)
    number = "number.my_enyaq_charging_limit"
    assert hass.states.get(number).state == "80"
    target = 90

    api.put(url("charging/limit"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "number",
        "set_value",
        {ATTR_ENTITY_ID: number, "value": target},
        blocking=True,
    )
    assert float(hass.states.get(number).state) == target

    await poll(hass, entry, api, payload("MAXIMUM"))
    assert float(hass.states.get(number).state) == target


async def test_switch_shows_requested_state_until_confirmed(
    hass: HomeAssistant, api
) -> None:
    """The charging switch stays off after a stop until the vehicle reports it."""
    entry = await setup_with(hass, api, payload("MAXIMUM"), options=OPTIONS)
    switch = "switch.my_enyaq_charging"
    assert hass.states.get(switch).state == "on"

    api.post(url("charging/stop"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "switch", "turn_off", {ATTR_ENTITY_ID: switch}, blocking=True
    )
    assert hass.states.get(switch).state == "off"

    await poll(hass, entry, api, payload("MAXIMUM"))
    assert hass.states.get(switch).state == "off"


async def test_climate_shows_requested_mode_and_target(
    hass: HomeAssistant, api
) -> None:
    """Stopping and a new target both show before the vehicle reports them."""
    entry = await setup_with(hass, api, payload("MAXIMUM"), options=OPTIONS)
    climate = "climate.my_enyaq_air_conditioning"
    assert hass.states.get(climate).state == "heat_cool"

    api.post(url("air-conditioning/start"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "climate",
        "set_temperature",
        {ATTR_ENTITY_ID: climate, "temperature": 19.5},
        blocking=True,
    )
    assert hass.states.get(climate).attributes["temperature"] == 19.5

    api.post(url("air-conditioning/stop"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "climate", "turn_off", {ATTR_ENTITY_ID: climate}, blocking=True
    )
    assert hass.states.get(climate).state == "off"

    await poll(hass, entry, api, payload("MAXIMUM"))
    state = hass.states.get(climate)
    assert state.state == "off"
    assert state.attributes["temperature"] == 19.5
