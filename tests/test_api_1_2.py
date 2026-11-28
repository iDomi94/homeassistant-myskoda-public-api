"""Tests for what API contract 1.1.0 and 1.2.0 added.

* 1.1.0: ``plugConnectionState`` and ``plugLockState`` in the charging status.
* 1.2.0: ``CHARGING_ERROR`` with ``chargingErrorReason``, the ``operations``
  list with ``vehicleDependentParameters``, and the PUT endpoints for the
  charging limit, the charge mode and charging profiles.
"""

import copy
from http import HTTPStatus

import pytest
import voluptuous as vol
from api_mock import BASE, mock_vehicle
from fixtures import BEV, VIN_BEV
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.myskoda_publicapi.api import (
    MySkodaPreconditionFailedError,
    VehicleData,
)
from custom_components.myskoda_publicapi.const import (
    CONF_API_KEY,
    CONF_SPIN,
    CONF_VINS,
    DOMAIN,
)

ALL_OPERATIONS = [
    "startCharging",
    "stopCharging",
    "setChargingLimit",
    "setChargeMode",
    "updateChargingProfile",
    "startAirConditioning",
    "stopAirConditioning",
    "startAuxiliaryHeating",
    "stopAuxiliaryHeating",
    "startActiveVentilation",
    "stopActiveVentilation",
]


def operations(*names: str, aux_params: tuple[str, ...] = ()) -> list[dict]:
    """Build an ``operations`` list as the API returns it."""
    return [
        {
            "name": name,
            "vehicleDependentParameters": [{"name": p} for p in aux_params]
            if name == "startAuxiliaryHeating"
            else [],
        }
        for name in names
    ]


def bev(**vehicle_changes) -> dict:
    """Return the BEV fixture with top-level vehicle fields replaced."""
    payload = copy.deepcopy(BEV)
    payload["vehicle"].update(vehicle_changes)
    return payload


async def setup_with(hass: HomeAssistant, api, payload: dict, options=None):
    """Set up the integration for the BEV with a custom payload."""
    mock_vehicle(api, VIN_BEV, payload)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_KEY: "secret-key", CONF_VINS: [VIN_BEV]},
        options=options or {},
        unique_id=VIN_BEV,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def url(path: str) -> str:
    """URL of a command for the BEV."""
    return f"{BASE}/api/v1/vehicles/{VIN_BEV}/{path}"


def sent(api, method: str, path: str) -> dict:
    """Return the JSON body of the last recorded request."""
    for key, calls in api.requests.items():
        if key[0] == method and str(key[1]).endswith(f"/{VIN_BEV}/{path}"):
            return calls[-1].kwargs.get("json") or {}
    raise AssertionError(f"{method} {path} was not called")


def unique_ids(hass: HomeAssistant, entry) -> set[str]:
    """Return the unique ids of every entity of an entry."""
    return {
        e.unique_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }


# --------------------------------------------------------------------------
# Operations
# --------------------------------------------------------------------------


def test_operations_are_parsed() -> None:
    """``operations`` becomes a name -> parameters map; absent means unknown."""
    data = VehicleData.from_response(
        VIN_BEV,
        bev(
            operations=operations(
                "startCharging", "startAuxiliaryHeating", aux_params=("startMode",)
            )
        ),
    )
    assert data.supports_operation("startCharging") is True
    assert data.supports_operation("setChargeMode") is False
    assert data.supports_parameter("startAuxiliaryHeating", "startMode") is True
    assert (
        data.supports_parameter("startAuxiliaryHeating", "targetTemperature") is False
    )

    legacy = VehicleData.from_response(VIN_BEV, BEV)
    assert legacy.operations is None
    assert legacy.supports_operation("startCharging") is None


async def test_unlisted_operations_produce_no_entities(
    hass: HomeAssistant, api
) -> None:
    """Command entities only exist for operations the vehicle lists."""
    entry = await setup_with(
        hass, api, bev(operations=operations("startCharging", "stopCharging"))
    )
    ids = unique_ids(hass, entry)
    assert f"{VIN_BEV}_charging" in ids
    assert f"{VIN_BEV}_charging_limit" not in ids
    assert f"{VIN_BEV}_charge_mode" not in ids
    assert f"{VIN_BEV}_air_conditioning" not in ids
    assert f"{VIN_BEV}_auxiliary_heating" not in ids
    assert f"{VIN_BEV}_start_active_ventilation" not in ids
    # Reading the state is unaffected.
    assert f"{VIN_BEV}_air_conditioning_state" in ids


async def test_without_operations_every_entity_is_kept(
    hass: HomeAssistant, api
) -> None:
    """An older response or OPERATIONS_UNAVAILABLE must not hide anything."""
    entry = await setup_with(hass, api, bev())
    ids = unique_ids(hass, entry)
    assert {
        f"{VIN_BEV}_charging_limit",
        f"{VIN_BEV}_charge_mode",
        f"{VIN_BEV}_auxiliary_heating_start_mode_setting",
    } <= ids
    assert f"{VIN_BEV}_supported_operations" not in ids


async def test_supported_operations_sensor(hass: HomeAssistant, api) -> None:
    """The diagnostic sensor lists the operations and their parameters."""
    entry = await setup_with(
        hass,
        api,
        bev(operations=operations(*ALL_OPERATIONS, aux_params=("startMode",))),
    )
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{VIN_BEV}_supported_operations"
    )
    registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == str(len(ALL_OPERATIONS))
    assert state.attributes["operations"]["startAuxiliaryHeating"] == ["startMode"]


# --------------------------------------------------------------------------
# Auxiliary heating parameters
# --------------------------------------------------------------------------


async def test_aux_heating_omits_unsupported_parameters(
    hass: HomeAssistant, api
) -> None:
    """Fields the vehicle does not list are left out instead of causing a 422."""
    await setup_with(
        hass,
        api,
        bev(operations=operations(*ALL_OPERATIONS)),
        options={CONF_SPIN: "1234"},
    )
    assert hass.states.get("select.my_enyaq_auxiliary_heating_start_mode") is None
    climate = hass.states.get("climate.my_enyaq_auxiliary_heating")
    assert "preset_modes" not in climate.attributes

    api.post(url("auxiliary-heating/start"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "switch",
        "turn_on",
        {ATTR_ENTITY_ID: "switch.my_enyaq_auxiliary_heating"},
        blocking=True,
    )
    body = sent(api, "POST", "auxiliary-heating/start")
    assert body["spin"] == "1234"
    assert "targetTemperature" not in body
    assert "startMode" not in body


async def test_aux_heating_sends_listed_parameters(hass: HomeAssistant, api) -> None:
    """Listed fields are sent as before."""
    await setup_with(
        hass,
        api,
        bev(
            operations=operations(
                *ALL_OPERATIONS, aux_params=("targetTemperature", "startMode")
            )
        ),
        options={CONF_SPIN: "1234"},
    )
    api.post(url("auxiliary-heating/start"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "switch",
        "turn_on",
        {ATTR_ENTITY_ID: "switch.my_enyaq_auxiliary_heating"},
        blocking=True,
    )
    body = sent(api, "POST", "auxiliary-heating/start")
    assert body["targetTemperature"]["unit"] == "CELSIUS"
    assert body["startMode"] == "HEATING"


async def test_explicit_unsupported_parameter_is_refused(
    hass: HomeAssistant, api
) -> None:
    """A start mode passed to the action is not silently dropped."""
    await setup_with(
        hass,
        api,
        bev(operations=operations(*ALL_OPERATIONS)),
        options={CONF_SPIN: "1234"},
    )
    with pytest.raises(HomeAssistantError, match="start mode"):
        await hass.services.async_call(
            DOMAIN,
            "start_auxiliary_heating",
            {"vin": VIN_BEV, "start_mode": "ventilation"},
            blocking=True,
        )


# --------------------------------------------------------------------------
# Charging limit, charge mode, charging profiles
# --------------------------------------------------------------------------


async def test_charging_limit_number(hass: HomeAssistant, api) -> None:
    """The number shows the vehicle's limit and writes it with PUT."""
    await setup_with(hass, api, bev())
    assert hass.states.get("number.my_enyaq_charging_limit").state == "80"

    api.put(url("charging/limit"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "number",
        "set_value",
        {ATTR_ENTITY_ID: "number.my_enyaq_charging_limit", "value": 90},
        blocking=True,
    )
    assert sent(api, "PUT", "charging/limit") == {"targetStateOfChargeInPercent": 90}


async def test_charging_limit_action_validates_steps(hass: HomeAssistant, api) -> None:
    """Only 50..100 in steps of 10 are accepted by the action."""
    await setup_with(hass, api, bev())
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "set_charging_limit", {"target_soc": 85}, blocking=True
        )

    api.put(url("charging/limit"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        DOMAIN, "set_charging_limit", {"target_soc": 70}, blocking=True
    )
    assert sent(api, "PUT", "charging/limit") == {"targetStateOfChargeInPercent": 70}


async def test_charge_mode_select(hass: HomeAssistant, api) -> None:
    """The select offers the vehicle's modes and writes the choice with PUT."""
    await setup_with(hass, api, bev())
    state = hass.states.get("select.my_enyaq_charge_mode")
    assert state.state == "manual"
    assert state.attributes["options"] == ["manual", "timer"]

    api.put(url("charging/mode"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: "select.my_enyaq_charge_mode", "option": "timer"},
        blocking=True,
    )
    assert sent(api, "PUT", "charging/mode") == {"chargeMode": "TIMER"}


async def test_charge_mode_action(hass: HomeAssistant, api) -> None:
    """The action upper-cases the mode for the API."""
    await setup_with(hass, api, bev())
    api.put(url("charging/mode"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        DOMAIN,
        "set_charge_mode",
        {"vin": VIN_BEV, "charge_mode": "preferred_charging_times"},
        blocking=True,
    )
    assert sent(api, "PUT", "charging/mode") == {
        "chargeMode": "PREFERRED_CHARGING_TIMES"
    }


async def test_update_charging_profile_sends_the_whole_profile(
    hass: HomeAssistant, api
) -> None:
    """Only the requested settings change; timers and times are sent unchanged."""
    await setup_with(hass, api, bev())
    api.put(url("charging-profiles/123456"), status=HTTPStatus.ACCEPTED)
    await hass.services.async_call(
        DOMAIN,
        "update_charging_profile",
        {"target_soc": 100, "min_soc": 30},
        blocking=True,
    )
    body = sent(api, "PUT", "charging-profiles/123456")
    original = BEV["vehicle"]["chargingProfiles"]["profiles"][0]
    assert body["id"] == 123456
    assert body["timers"] == original["timers"]
    assert body["preferredChargingTimes"] == original["preferredChargingTimes"]
    assert body["settings"]["targetStateOfChargeInPercent"] == 100
    assert body["settings"]["maxChargingCurrent"] == "MAXIMUM"
    assert body["settings"]["minBatteryStateOfCharge"] == {
        "enabled": True,
        "minimumBatteryStateOfChargeInPercent": 30,
    }
    # The cached payload must not be modified by the update.
    assert original["settings"]["targetStateOfChargeInPercent"] == 80


async def test_update_unknown_charging_profile_is_refused(
    hass: HomeAssistant, api
) -> None:
    """An id that is not in the last response is caught before sending."""
    await setup_with(hass, api, bev())
    with pytest.raises(HomeAssistantError, match="unknown"):
        await hass.services.async_call(
            DOMAIN,
            "update_charging_profile",
            {"profile_id": 999, "max_charging_current": "reduced"},
            blocking=True,
        )


async def test_profile_id_mismatch_is_a_precondition_error(
    hass: HomeAssistant, api
) -> None:
    """HTTP 412 maps onto its own error type."""
    entry = await setup_with(hass, api, bev())
    api.put(
        url("charging-profiles/1"),
        status=HTTPStatus.PRECONDITION_FAILED,
        payload={"title": "Precondition Failed", "status": 412},
    )
    with pytest.raises(MySkodaPreconditionFailedError):
        await entry.runtime_data.api.async_update_charging_profile(
            VIN_BEV, {"id": 1, "name": "x"}
        )


# --------------------------------------------------------------------------
# Plug and charging error
# --------------------------------------------------------------------------


def with_status(**status) -> dict:
    """Return the BEV fixture with charging status fields replaced."""
    payload = bev()
    payload["vehicle"]["charging"]["status"].update(status)
    return payload


async def test_plug_state_comes_from_the_vehicle(hass: HomeAssistant, api) -> None:
    """``plugConnectionState`` wins over the derived charging state."""
    payload = with_status(plugConnectionState="CONNECTED", plugLockState="LOCKED")
    del payload["vehicle"]["charging"]["status"]["state"]
    await setup_with(hass, api, payload)
    assert hass.states.get("binary_sensor.my_enyaq_charging_cable").state == STATE_ON
    # Lock device class: off means locked.
    assert (
        hass.states.get("binary_sensor.my_enyaq_charging_plug_lock").state == STATE_OFF
    )
    # An omitted charging state is unknown, not "no error".
    assert (
        hass.states.get("binary_sensor.my_enyaq_charging_error").state == STATE_UNKNOWN
    )


async def test_charging_error_is_reported(hass: HomeAssistant, api) -> None:
    """CHARGING_ERROR and its reason are exposed."""
    await setup_with(
        hass,
        api,
        with_status(
            state="CHARGING_ERROR",
            chargingErrorReason="NO_GRID_VOLTAGE",
            plugConnectionState="CONNECTED",
        ),
    )
    assert hass.states.get("sensor.my_enyaq_charging_state").state == "charging_error"
    assert (
        hass.states.get("sensor.my_enyaq_charging_error_reason").state
        == "no_grid_voltage"
    )
    error = hass.states.get("binary_sensor.my_enyaq_charging_error")
    assert error.state == STATE_ON
    assert error.attributes["reason"] == "NO_GRID_VOLTAGE"
    assert hass.states.get("binary_sensor.my_enyaq_charging").state == STATE_OFF
