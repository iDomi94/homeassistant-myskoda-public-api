"""Tests for what API contract 1.3.0 added.

* ``setChargingCurrent`` (``PUT .../charging/current``), taking exactly one of
  ``chargingCurrent`` and ``maxChargingCurrentAmpere`` -- whichever the
  vehicle lists in ``vehicleDependentParameters``.
* ``requiresSpin`` on every operation.
"""

from http import HTTPStatus

import pytest
import voluptuous as vol
from fixtures import VIN_BEV
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from test_api_1_2 import ALL_OPERATIONS, bev, sent, setup_with, unique_ids, url

from custom_components.myskoda_publicapi.api import VehicleData
from custom_components.myskoda_publicapi.const import CONF_SPIN, DOMAIN


def operations_1_3(current_param: str | None, *, aux_spin: bool = True) -> list[dict]:
    """Build an ``operations`` list in the 1.3.0 shape."""
    result = []
    for name in (*ALL_OPERATIONS, "setChargingCurrent"):
        params: list[dict] = []
        if name == "setChargingCurrent" and current_param:
            params = [{"name": current_param}]
        result.append(
            {
                "name": name,
                "vehicleDependentParameters": params,
                "requiresSpin": aux_spin and name == "startAuxiliaryHeating",
            }
        )
    return result


def test_requires_spin_is_parsed() -> None:
    """``requiresSpin`` is read per operation; absent means unknown."""
    data = VehicleData.from_response(VIN_BEV, bev(operations=operations_1_3(None)))
    assert data.requires_spin("startAuxiliaryHeating") is True
    assert data.requires_spin("startCharging") is False
    assert data.requires_spin("unknownOperation") is None
    assert VehicleData.from_response(VIN_BEV, bev()).requires_spin("x") is None


async def test_level_vehicle_gets_the_level_select(hass: HomeAssistant, api) -> None:
    """A vehicle listing chargingCurrent gets REDUCED/MAXIMUM only."""
    entry = await setup_with(
        hass, api, bev(operations=operations_1_3("chargingCurrent"))
    )
    ids = unique_ids(hass, entry)
    assert f"{VIN_BEV}_charging_current" in ids
    assert f"{VIN_BEV}_charging_current_ampere" not in ids

    state = hass.states.get("select.my_enyaq_charging_current")
    assert state.state == "maximum"

    api.put(url("charging/current"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: "select.my_enyaq_charging_current", "option": "reduced"},
        blocking=True,
    )
    assert sent(api, "PUT", "charging/current") == {"chargingCurrent": "REDUCED"}


async def test_ampere_vehicle_gets_the_ampere_select(hass: HomeAssistant, api) -> None:
    """A vehicle listing maxChargingCurrentAmpere gets the ampere limit only."""
    entry = await setup_with(
        hass, api, bev(operations=operations_1_3("maxChargingCurrentAmpere"))
    )
    ids = unique_ids(hass, entry)
    assert f"{VIN_BEV}_charging_current_ampere" in ids
    assert f"{VIN_BEV}_charging_current" not in ids

    state = hass.states.get("select.my_enyaq_charging_current_limit")
    assert state.state == "32"
    assert state.attributes["options"] == ["5", "10", "13", "32"]

    api.put(url("charging/current"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: "select.my_enyaq_charging_current_limit", "option": "13"},
        blocking=True,
    )
    assert sent(api, "PUT", "charging/current") == {"maxChargingCurrentAmpere": 13}


async def test_empty_parameter_list_falls_back_to_reported_settings(
    hass: HomeAssistant, api
) -> None:
    """While the API cannot tell the field, the reported settings decide."""
    payload = bev(operations=operations_1_3(None))
    del payload["vehicle"]["charging"]["settings"]["maxChargeCurrentAcAmpere"]
    entry = await setup_with(hass, api, payload)
    ids = unique_ids(hass, entry)
    assert f"{VIN_BEV}_charging_current" in ids
    assert f"{VIN_BEV}_charging_current_ampere" not in ids


async def test_unlisted_operation_produces_no_current_select(
    hass: HomeAssistant, api
) -> None:
    """Without setChargingCurrent in the list there is nothing to set."""
    operations = [
        op
        for op in operations_1_3("chargingCurrent")
        if op["name"] != "setChargingCurrent"
    ]
    entry = await setup_with(hass, api, bev(operations=operations))
    ids = unique_ids(hass, entry)
    assert f"{VIN_BEV}_charging_current" not in ids
    assert f"{VIN_BEV}_charging_current_ampere" not in ids


async def test_select_is_unavailable_while_the_other_field_is_listed(
    hass: HomeAssistant, api
) -> None:
    """Created from the reported settings, but the vehicle wants amperes."""
    entry = await setup_with(hass, api, bev(operations=operations_1_3(None)))
    assert f"{VIN_BEV}_charging_current" in unique_ids(hass, entry)

    coordinator = entry.runtime_data
    coordinator.vehicles[VIN_BEV].data = VehicleData.from_response(
        VIN_BEV, bev(operations=operations_1_3("maxChargingCurrentAmpere"))
    )
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    assert hass.states.get("select.my_enyaq_charging_current").state == (
        STATE_UNAVAILABLE
    )


async def test_charging_current_action(hass: HomeAssistant, api) -> None:
    """The action takes exactly one of the two fields."""
    await setup_with(hass, api, bev())
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "set_charging_current", {"vin": VIN_BEV}, blocking=True
        )
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "set_charging_current",
            {"charging_current": "reduced", "max_current_ampere": 10},
            blocking=True,
        )
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "set_charging_current", {"max_current_ampere": 16}, blocking=True
        )

    api.put(url("charging/current"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        DOMAIN, "set_charging_current", {"max_current_ampere": "10"}, blocking=True
    )
    assert sent(api, "PUT", "charging/current") == {"maxChargingCurrentAmpere": 10}


async def test_aux_heating_still_requires_the_spin(hass: HomeAssistant, api) -> None:
    """A true requiresSpin keeps the local S-PIN check."""
    await setup_with(hass, api, bev(operations=operations_1_3(None)))
    with pytest.raises(HomeAssistantError, match="S-PIN"):
        await hass.services.async_call(
            "switch",
            "turn_on",
            {ATTR_ENTITY_ID: "switch.my_enyaq_auxiliary_heating"},
            blocking=True,
        )


async def test_aux_heating_without_spin_requirement(hass: HomeAssistant, api) -> None:
    """Should the requirement be dropped, the start is not blocked locally."""
    await setup_with(hass, api, bev(operations=operations_1_3(None, aux_spin=False)))
    api.post(url("auxiliary-heating/start"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "switch",
        "turn_on",
        {ATTR_ENTITY_ID: "switch.my_enyaq_auxiliary_heating"},
        blocking=True,
    )
    assert "spin" not in sent(api, "POST", "auxiliary-heating/start")


async def test_spin_is_sent_when_configured(hass: HomeAssistant, api) -> None:
    """With requiresSpin true the configured S-PIN goes out."""
    await setup_with(
        hass,
        api,
        bev(operations=operations_1_3(None)),
        options={CONF_SPIN: "1234"},
    )
    api.post(url("auxiliary-heating/start"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "switch",
        "turn_on",
        {ATTR_ENTITY_ID: "switch.my_enyaq_auxiliary_heating"},
        blocking=True,
    )
    assert sent(api, "POST", "auxiliary-heating/start")["spin"] == "1234"
