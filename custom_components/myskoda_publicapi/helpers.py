"""Command helpers that combine API calls with locally held parameters.

Climate parameters such as the target temperature or the auxiliary-heating
duration are only accepted as part of a start command. They are therefore kept
in Home Assistant (see ``CommandSettings``) and merged in here.
"""

from __future__ import annotations

import copy
from typing import Any

from homeassistant.exceptions import HomeAssistantError

from .const import (
    OP_START_AUXILIARY_HEATING,
    PARAM_START_MODE,
    PARAM_TARGET_TEMPERATURE,
)
from .coordinator import MySkodaCoordinator
from .utils import nested_get

TEMPERATURE_UNITS = {"CELSIUS", "FAHRENHEIT"}


def supports_aux_parameter(
    coordinator: MySkodaCoordinator, vin: str, parameter: str
) -> bool:
    """Whether auxiliary heating may be started with a vehicle-dependent field.

    Since API 1.2.0 a field the vehicle does not list is rejected with 422.
    When the vehicle does not report its operations at all, the field is sent
    as before and the API decides.
    """
    data = coordinator.vehicles[vin].data
    if data is None:
        return True
    return data.supports_parameter(OP_START_AUXILIARY_HEATING, parameter) is not False


def resolve_temperature_unit(coordinator: MySkodaCoordinator, vin: str) -> str:
    """Return the temperature unit to send, following the vehicle if it reports one."""
    state = coordinator.vehicles[vin]
    if state.data is not None:
        for path in (
            "airConditioning.targetTemperature.unit",
            "auxiliaryHeating.targetTemperature.unit",
        ):
            reported = nested_get(state.data.raw, path)
            if isinstance(reported, str) and reported in TEMPERATURE_UNITS:
                return reported
    return state.settings.temperature_unit


async def async_start_air_conditioning(
    coordinator: MySkodaCoordinator,
    vin: str,
    *,
    temperature: float | None = None,
    without_external_power: bool | None = None,
) -> None:
    """Start air conditioning using the locally configured parameters."""
    settings = coordinator.settings(vin)
    await coordinator.api.async_start_air_conditioning(
        vin,
        target_temperature=(
            temperature if temperature is not None else settings.target_temperature
        ),
        temperature_unit=resolve_temperature_unit(coordinator, vin),
        without_external_power=(
            without_external_power
            if without_external_power is not None
            else settings.air_conditioning_without_external_power
        ),
    )


async def async_start_auxiliary_heating(
    coordinator: MySkodaCoordinator,
    vin: str,
    *,
    temperature: float | None = None,
    duration_minutes: int | None = None,
    start_mode: str | None = None,
    spin: str | None = None,
) -> None:
    """Start auxiliary heating. Requires the S-PIN.

    The S-PIN is not asked for during setup -- only the API key is -- so it has
    to be supplied either in the integration options or with the service call.
    """
    settings = coordinator.settings(vin)
    pin = spin or coordinator.spin
    # requiresSpin (API 1.3.0) is true for this operation today; should Škoda
    # ever drop the requirement, the start is no longer blocked locally.
    data = coordinator.vehicles[vin].data
    needs_pin = (
        data is None or data.requires_spin(OP_START_AUXILIARY_HEATING) is not False
    )
    if not pin and needs_pin:
        raise HomeAssistantError(
            "Auxiliary heating requires the S-PIN. Add it in the integration options "
            "(Settings > Devices & services > MySkoda PublicAPI > Configure), or pass it to "
            "the myskoda_publicapi.start_auxiliary_heating action."
        )

    # Values given explicitly with the action must not be dropped silently;
    # the stored defaults are simply left out for a vehicle without support.
    if temperature is not None and not supports_aux_parameter(
        coordinator, vin, PARAM_TARGET_TEMPERATURE
    ):
        raise HomeAssistantError(
            "This vehicle does not support a target temperature for auxiliary heating"
        )
    if start_mode is not None and not supports_aux_parameter(
        coordinator, vin, PARAM_START_MODE
    ):
        raise HomeAssistantError(
            "This vehicle does not support choosing the auxiliary heating start mode"
        )

    duration = (
        duration_minutes
        if duration_minutes is not None
        else settings.auxiliary_heating_duration_minutes
    )
    target_temperature: float | None = None
    if supports_aux_parameter(coordinator, vin, PARAM_TARGET_TEMPERATURE):
        target_temperature = (
            temperature if temperature is not None else settings.target_temperature
        )
    mode: str | None = None
    if supports_aux_parameter(coordinator, vin, PARAM_START_MODE):
        mode = start_mode or settings.auxiliary_heating_start_mode

    await coordinator.api.async_start_auxiliary_heating(
        vin,
        spin=pin,
        target_temperature=target_temperature,
        temperature_unit=resolve_temperature_unit(coordinator, vin),
        duration_in_seconds=int(duration) * 60,
        start_mode=mode,
    )


def build_charging_profile_update(
    coordinator: MySkodaCoordinator,
    vin: str,
    profile_id: int | None,
    changes: dict[str, Any],
) -> dict[str, Any]:
    """Return the complete charging profile with ``changes`` applied.

    The vehicle applies a submitted profile as a whole, so the update starts
    from the profile as last read and only the requested settings change.
    Without ``profile_id`` the profile at the vehicle's current position is
    used. ``changes`` holds ``ChargingProfileSettings`` fields; the nested
    ``minBatteryStateOfCharge`` object is merged rather than replaced.
    """
    data = coordinator.vehicles[vin].data
    raw = data.raw if data is not None else {}
    if profile_id is None:
        profile_id = nested_get(
            raw, "chargingProfiles.currentVehiclePositionProfile.id"
        )
        if profile_id is None:
            raise HomeAssistantError(
                "The vehicle is not at a saved charging location; pass a profile_id"
            )

    profiles = nested_get(raw, "chargingProfiles.profiles")
    profile = next(
        (
            p
            for p in (profiles if isinstance(profiles, list) else [])
            if isinstance(p, dict) and str(p.get("id")) == str(profile_id)
        ),
        None,
    )
    if profile is None:
        raise HomeAssistantError(
            f"Charging profile {profile_id} is unknown for {vin}. Refresh the "
            "vehicle data, or check the ids in the charging profiles sensor."
        )

    updated = copy.deepcopy(profile)
    settings = updated.setdefault("settings", {})
    if not isinstance(settings, dict):
        settings = updated["settings"] = {}
    for key, value in changes.items():
        if isinstance(value, dict):
            current = settings.get(key)
            settings[key] = {**(current if isinstance(current, dict) else {}), **value}
        else:
            settings[key] = value
    return updated
