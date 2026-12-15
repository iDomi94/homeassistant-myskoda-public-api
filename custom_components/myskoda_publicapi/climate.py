"""Climate entities for the MySkoda PublicAPI integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityDescription,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    AIR_CONDITIONING_STATES_ACTIVE,
    AUX_START_MODE_HEATING,
    AUX_START_MODE_VENTILATION,
    AUXILIARY_HEATING_STATES_ACTIVE,
    MAX_TARGET_TEMPERATURE,
    MIN_TARGET_TEMPERATURE,
    OP_START_AIR_CONDITIONING,
    OP_START_AUXILIARY_HEATING,
    OP_STOP_AIR_CONDITIONING,
    OP_STOP_AUXILIARY_HEATING,
    PARAM_START_MODE,
    PARAM_TARGET_TEMPERATURE,
    TARGET_TEMPERATURE_STEP,
)
from .coordinator import MySkodaPublicApiConfigEntry
from .entity import MySkodaEntityDescriptionMixin, MySkodaVehicleEntity, entity_exists
from .helpers import (
    async_start_air_conditioning,
    async_start_auxiliary_heating,
    supports_aux_parameter,
)
from .utils import clean_value

TEMPERATURE_UNITS = {
    "CELSIUS": UnitOfTemperature.CELSIUS,
    "FAHRENHEIT": UnitOfTemperature.FAHRENHEIT,
}

#: Maps the reported air-conditioning state onto what the system is doing.
AIR_CONDITIONING_ACTIONS = {
    "OFF": HVACAction.OFF,
    "COOLING": HVACAction.COOLING,
    "HEATING": HVACAction.HEATING,
    "HEATING_AUXILIARY": HVACAction.HEATING,
    "VENTILATION": HVACAction.FAN,
    "COMPLETED": HVACAction.IDLE,
}

AUXILIARY_HEATING_ACTIONS = {
    "OFF": HVACAction.OFF,
    "PREHEATING": HVACAction.PREHEATING,
    "HEATING_AUXILIARY": HVACAction.HEATING,
    "VENTILATION": HVACAction.FAN,
}

PRESET_HEATING = "heating"
PRESET_VENTILATION = "ventilation"
START_MODE_PRESETS = {
    AUX_START_MODE_HEATING: PRESET_HEATING,
    AUX_START_MODE_VENTILATION: PRESET_VENTILATION,
}
PRESET_START_MODES = {value: key for key, value in START_MODE_PRESETS.items()}


@dataclass(frozen=True, kw_only=True)
class MySkodaClimateDescription(
    ClimateEntityDescription, MySkodaEntityDescriptionMixin
):
    """Describes a MyŠkoda climate entity."""


AIR_CONDITIONING_DESCRIPTION = MySkodaClimateDescription(
    key="air_conditioning",
    translation_key="air_conditioning",
    part="airConditioning",
    operations=(OP_START_AIR_CONDITIONING, OP_STOP_AIR_CONDITIONING),
)

AUXILIARY_HEATING_DESCRIPTION = MySkodaClimateDescription(
    key="auxiliary_heating",
    translation_key="auxiliary_heating",
    part="auxiliaryHeating",
    operations=(OP_START_AUXILIARY_HEATING, OP_STOP_AUXILIARY_HEATING),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MySkodaPublicApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the climate platform."""
    coordinator = entry.runtime_data
    entities: list[ClimateEntity] = []
    for vin, state in coordinator.vehicles.items():
        if entity_exists(state, AIR_CONDITIONING_DESCRIPTION):
            entities.append(
                MySkodaAirConditioning(coordinator, vin, AIR_CONDITIONING_DESCRIPTION)
            )
        if entity_exists(state, AUXILIARY_HEATING_DESCRIPTION):
            entities.append(
                MySkodaAuxiliaryHeating(coordinator, vin, AUXILIARY_HEATING_DESCRIPTION)
            )
    async_add_entities(entities)


class MySkodaClimateBase(MySkodaVehicleEntity, ClimateEntity):
    """Shared behaviour of the two climate entities."""

    _attr_min_temp = MIN_TARGET_TEMPERATURE
    _attr_max_temp = MAX_TARGET_TEMPERATURE
    _attr_target_temperature_step = TARGET_TEMPERATURE_STEP
    _attr_precision = TARGET_TEMPERATURE_STEP

    #: Dotted path to the temperature this entity reflects.
    temperature_path: str

    @property
    def coordinator_settings(self) -> Any:
        """Locally held command parameters for this vehicle."""
        return self.coordinator.settings(self.vin)

    @property
    def temperature_unit(self) -> str:
        """Follow the unit the vehicle reports, defaulting to Celsius."""
        reported = self.get(f"{self.temperature_path}.unit")
        return TEMPERATURE_UNITS.get(str(reported), UnitOfTemperature.CELSIUS)

    def _reported_value(self, key: str = "value") -> Any:
        """Return what the vehicle reports for the mode or the target."""
        if key == "hvac_mode":
            return self._reported_hvac_mode()
        if key == "temperature":
            reported = self.get(f"{self.temperature_path}.value")
            return float(reported) if isinstance(reported, (int, float)) else None
        return None

    def _reported_hvac_mode(self) -> HVACMode | None:
        """Return the mode the vehicle reports."""
        raise NotImplementedError

    @property
    def hvac_mode(self) -> HVACMode | None:
        """The requested mode until confirmed, then the reported one."""
        return self._with_pending(self._reported_hvac_mode(), "hvac_mode")

    @property
    def target_temperature(self) -> float | None:
        """Prefer the vehicle's own target, falling back to what we will send.

        A target just set shows until the vehicle reports it.
        """
        reported = self._reported_value("temperature")
        if reported is None:
            reported = self.coordinator_settings.target_temperature
        return self._with_pending(reported, "temperature")

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Store the new target, and re-issue the command if it is running.

        The API accepts a target temperature only as part of a start command,
        so setting one while the climate function is off is remembered for the
        next start rather than sent to the vehicle.
        """
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        self.coordinator_settings.target_temperature = float(temperature)
        self._set_pending(float(temperature), "temperature")
        # Only re-issue while it is known to be running. An unreported state
        # must not be read as "on", or moving the slider would start the
        # vehicle's climate control by itself.
        if self.hvac_mode not in (None, HVACMode.OFF):
            await self._async_start()

    async def _async_start(self) -> None:
        """Send the start command for this entity."""
        raise NotImplementedError

    async def _async_stop(self) -> None:
        """Send the stop command for this entity."""
        raise NotImplementedError

    async def async_turn_on(self) -> None:
        """Start the climate function."""
        await self._async_start()

    async def async_turn_off(self) -> None:
        """Stop the climate function."""
        await self._async_stop()


class MySkodaAirConditioning(MySkodaClimateBase):
    """Air conditioning as a climate entity.

    The API only offers start and stop plus a target temperature, so the entity
    exposes a single active mode next to off.
    """

    temperature_path = "airConditioning.targetTemperature"
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT_COOL]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def _reported_hvac_mode(self) -> HVACMode | None:
        """Whether air conditioning is currently running."""
        state = clean_value(self.get("airConditioning.state"))
        if state is None:
            return None
        return (
            HVACMode.HEAT_COOL
            if state in AIR_CONDITIONING_STATES_ACTIVE
            else HVACMode.OFF
        )

    @property
    def hvac_action(self) -> HVACAction | None:
        """What the air conditioning is doing right now."""
        state = clean_value(self.get("airConditioning.state"))
        if state is None:
            return None
        return AIR_CONDITIONING_ACTIONS.get(str(state))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Start or stop air conditioning."""
        if hvac_mode == HVACMode.OFF:
            await self._async_stop()
        else:
            await self._async_start()

    async def _async_start(self) -> None:
        """Start air conditioning with the current target temperature."""
        await self.coordinator.async_send_command(
            self.vin,
            lambda: async_start_air_conditioning(self.coordinator, self.vin),
            "Starting air conditioning",
        )
        self._set_pending(HVACMode.HEAT_COOL, "hvac_mode")

    async def _async_stop(self) -> None:
        """Stop air conditioning."""
        await self.coordinator.async_send_command(
            self.vin,
            lambda: self.coordinator.api.async_stop_air_conditioning(self.vin),
            "Stopping air conditioning",
        )
        self._set_pending(HVACMode.OFF, "hvac_mode")


class MySkodaAuxiliaryHeating(MySkodaClimateBase):
    """Auxiliary heating as a climate entity.

    Starting it needs the S-PIN, which is configured in the integration options.
    The preset selects whether the heater runs in heating or ventilation mode.
    Target temperature and preset are only offered when the vehicle lists the
    matching field for ``startAuxiliaryHeating`` (or does not report its
    operations at all).
    """

    temperature_path = "auxiliaryHeating.targetTemperature"
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]

    @property
    def supported_features(self) -> ClimateEntityFeature:
        """Offer only what the vehicle accepts in the start command."""
        features = ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
        if supports_aux_parameter(self.coordinator, self.vin, PARAM_TARGET_TEMPERATURE):
            features |= ClimateEntityFeature.TARGET_TEMPERATURE
        if self.preset_modes:
            features |= ClimateEntityFeature.PRESET_MODE
        return features

    @property
    def preset_modes(self) -> list[str] | None:
        """Heating or ventilation, if the vehicle lets us choose."""
        if supports_aux_parameter(self.coordinator, self.vin, PARAM_START_MODE):
            return [PRESET_HEATING, PRESET_VENTILATION]
        return None

    def _reported_hvac_mode(self) -> HVACMode | None:
        """Whether auxiliary heating is currently running."""
        state = clean_value(self.get("auxiliaryHeating.state"))
        if state is None:
            return None
        return (
            HVACMode.HEAT if state in AUXILIARY_HEATING_STATES_ACTIVE else HVACMode.OFF
        )

    @property
    def hvac_action(self) -> HVACAction | None:
        """What the auxiliary heater is doing right now."""
        state = clean_value(self.get("auxiliaryHeating.state"))
        if state is None:
            return None
        return AUXILIARY_HEATING_ACTIONS.get(str(state))

    @property
    def preset_mode(self) -> str | None:
        """The mode the heater will start in."""
        if not self.preset_modes:
            return None
        return START_MODE_PRESETS.get(
            self.coordinator_settings.auxiliary_heating_start_mode
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Choose heating or ventilation for the next start."""
        if (start_mode := PRESET_START_MODES.get(preset_mode)) is None:
            return
        self.coordinator_settings.auxiliary_heating_start_mode = start_mode
        self.async_write_ha_state()
        if self.hvac_mode not in (None, HVACMode.OFF):
            await self._async_start()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Start or stop auxiliary heating."""
        if hvac_mode == HVACMode.OFF:
            await self._async_stop()
        else:
            await self._async_start()

    async def _async_start(self) -> None:
        """Start auxiliary heating with the current parameters."""
        await self.coordinator.async_send_command(
            self.vin,
            lambda: async_start_auxiliary_heating(self.coordinator, self.vin),
            "Starting auxiliary heating",
        )
        self._set_pending(HVACMode.HEAT, "hvac_mode")

    async def _async_stop(self) -> None:
        """Stop auxiliary heating."""
        await self.coordinator.async_send_command(
            self.vin,
            lambda: self.coordinator.api.async_stop_auxiliary_heating(self.vin),
            "Stopping auxiliary heating",
        )
        self._set_pending(HVACMode.OFF, "hvac_mode")
