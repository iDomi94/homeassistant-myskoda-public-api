"""Select entities for the MySkoda PublicAPI integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    AUX_START_MODE_HEATING,
    AUX_START_MODES,
    CHARGE_MODES,
    CHARGING_CURRENT_AMPERES,
    CHARGING_CURRENT_LEVELS,
    OP_SET_CHARGE_MODE,
    OP_SET_CHARGING_CURRENT,
    OP_START_AUXILIARY_HEATING,
    PARAM_CHARGING_CURRENT,
    PARAM_MAX_CHARGING_CURRENT_AMPERE,
    PARAM_START_MODE,
)
from .coordinator import MySkodaPublicApiConfigEntry, VehicleState
from .entity import MySkodaEntityDescriptionMixin, MySkodaVehicleEntity, entity_exists
from .utils import clean_value, nested_get


@dataclass(frozen=True, kw_only=True)
class MySkodaSelectDescription(SelectEntityDescription, MySkodaEntityDescriptionMixin):
    """Describes a MyŠkoda select."""


def _start_mode_exists(state: VehicleState) -> bool:
    """Check for the part, and that the vehicle accepts the field."""
    data = state.data
    if data is None or not isinstance(data.raw.get("auxiliaryHeating"), dict):
        return False
    return (
        data.supports_parameter(OP_START_AUXILIARY_HEATING, PARAM_START_MODE)
        is not False
    )


START_MODE_DESCRIPTION = MySkodaSelectDescription(
    part="auxiliaryHeating",
    exists_fn=_start_mode_exists,
    expose_raw=False,
    key="auxiliary_heating_start_mode_setting",
    translation_key="auxiliary_heating_start_mode_setting",
    entity_category=EntityCategory.CONFIG,
    icon="mdi:radiator",
    options=[mode.lower() for mode in AUX_START_MODES],
)

#: Every documented charge mode; the entity narrows this down to the modes the
#: vehicle reports in ``availableChargeModes``.
CHARGE_MODE_DESCRIPTION = MySkodaSelectDescription(
    part="charging",
    operations=(OP_SET_CHARGE_MODE,),
    expose_raw=False,
    key="charge_mode",
    translation_key="charge_mode",
    icon="mdi:ev-plug-type2",
    options=[mode.lower() for mode in CHARGE_MODES],
)


@dataclass(frozen=True, kw_only=True)
class MySkodaChargingCurrentDescription(MySkodaSelectDescription):
    """Describes one of the two ways a vehicle takes the charging current."""

    #: Request body field of ``setChargingCurrent`` this select sends.
    parameter: str
    #: Where the vehicle reports the current value.
    value_path: str
    to_api: Callable[[str], dict[str, Any]]


def _current_parameters(state: VehicleState) -> frozenset[str] | None:
    """Return the ``setChargingCurrent`` fields the vehicle lists, if any.

    ``None`` when the operations are unknown, or the list is empty because the
    vehicle's charging settings could not be retrieved at the moment.
    """
    data = state.data
    if data is None or (operations := data.operations) is None:
        return None
    return operations.get(OP_SET_CHARGING_CURRENT) or None


def _charging_current_exists(
    parameter: str, value_path: str
) -> Callable[[VehicleState], bool]:
    """Create the select for the field the vehicle accepts.

    A vehicle lists exactly one field. When it lists none right now, fall back
    to the setting it reports, so a transient gap does not drop the entity.
    """

    def exists(state: VehicleState) -> bool:
        data = state.data
        if data is None or not isinstance(data.raw.get("charging"), dict):
            return False
        if data.supports_operation(OP_SET_CHARGING_CURRENT) is False:
            return False
        if (listed := _current_parameters(state)) is not None:
            return parameter in listed
        return nested_get(data.raw, value_path) is not None

    return exists


CHARGING_CURRENT_DESCRIPTIONS: tuple[MySkodaChargingCurrentDescription, ...] = (
    MySkodaChargingCurrentDescription(
        key="charging_current",
        translation_key="charging_current",
        part="charging",
        expose_raw=False,
        icon="mdi:current-ac",
        options=[level.lower() for level in CHARGING_CURRENT_LEVELS],
        parameter=PARAM_CHARGING_CURRENT,
        value_path="charging.settings.maxChargeCurrentAc",
        exists_fn=_charging_current_exists(
            PARAM_CHARGING_CURRENT, "charging.settings.maxChargeCurrentAc"
        ),
        to_api=lambda option: {"charging_current": option.upper()},
    ),
    MySkodaChargingCurrentDescription(
        key="charging_current_ampere",
        translation_key="charging_current_ampere",
        part="charging",
        expose_raw=False,
        icon="mdi:current-ac",
        options=[str(ampere) for ampere in CHARGING_CURRENT_AMPERES],
        parameter=PARAM_MAX_CHARGING_CURRENT_AMPERE,
        value_path="charging.settings.maxChargeCurrentAcAmpere",
        exists_fn=_charging_current_exists(
            PARAM_MAX_CHARGING_CURRENT_AMPERE,
            "charging.settings.maxChargeCurrentAcAmpere",
        ),
        to_api=lambda option: {"max_ampere": int(option)},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MySkodaPublicApiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the select platform."""
    coordinator = entry.runtime_data
    entities: list[SelectEntity] = []
    for vin, state in coordinator.vehicles.items():
        if entity_exists(state, START_MODE_DESCRIPTION):
            entities.append(
                MySkodaAuxiliaryHeatingStartMode(
                    coordinator, vin, START_MODE_DESCRIPTION
                )
            )
        if entity_exists(state, CHARGE_MODE_DESCRIPTION):
            entities.append(
                MySkodaChargeModeSelect(coordinator, vin, CHARGE_MODE_DESCRIPTION)
            )
        entities.extend(
            MySkodaChargingCurrentSelect(coordinator, vin, description)
            for description in CHARGING_CURRENT_DESCRIPTIONS
            if entity_exists(state, description)
        )
    async_add_entities(entities)


class MySkodaAuxiliaryHeatingStartMode(
    MySkodaVehicleEntity, SelectEntity, RestoreEntity
):
    """Whether auxiliary heating starts in heating or ventilation mode.

    The API accepts the mode only as part of the start command, so the choice
    is held in Home Assistant and applied on the next start.
    """

    @property
    def available(self) -> bool:
        """Always available: the value lives in Home Assistant, not the vehicle."""
        return True

    async def async_added_to_hass(self) -> None:
        """Restore the mode chosen before the restart."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in (self.options or []):
            self.coordinator.settings(
                self.vin
            ).auxiliary_heating_start_mode = last_state.state.upper()

    @property
    def current_option(self) -> str | None:
        """The mode that will be used on the next start."""
        mode = self.coordinator.settings(self.vin).auxiliary_heating_start_mode
        return (mode or AUX_START_MODE_HEATING).lower()

    async def async_select_option(self, option: str) -> None:
        """Store a new start mode."""
        self.coordinator.settings(
            self.vin
        ).auxiliary_heating_start_mode = option.upper()
        self.async_write_ha_state()


class MySkodaChargeModeSelect(MySkodaVehicleEntity, SelectEntity):
    """The vehicle's charge mode, changed through ``PUT .../charging/mode``."""

    entity_description: MySkodaSelectDescription

    @property
    def options(self) -> list[str]:
        """The modes the vehicle offers, or every documented one if unreported.

        Undocumented modes are left out: they would have no translation, and
        the API states that new values may appear at any time.
        """
        documented = self.entity_description.options or []
        available = self.get("charging.settings.availableChargeModes")
        if not isinstance(available, list):
            return list(documented)
        offered = [str(mode).lower() for mode in available]
        narrowed = [mode for mode in documented if mode in offered]
        return narrowed or list(documented)

    def _reported_value(self, key: str = "value") -> str | None:
        """Return the mode the vehicle currently reports."""
        mode = clean_value(self.get("charging.settings.preferredChargeMode"))
        if mode is None:
            return None
        normalised = str(mode).lower()
        return normalised if normalised in self.options else None

    @property
    def current_option(self) -> str | None:
        """The requested mode until confirmed, then the reported one."""
        return self._with_pending(self._reported_value())

    async def async_select_option(self, option: str) -> None:
        """Send the new charge mode to the vehicle."""
        await self.coordinator.async_send_command(
            self.vin,
            lambda: self.coordinator.api.async_set_charge_mode(
                self.vin, option.upper()
            ),
            "Changing the charge mode",
        )
        self._set_pending(option)


class MySkodaChargingCurrentSelect(MySkodaVehicleEntity, SelectEntity):
    """The AC charging current, changed through ``PUT .../charging/current``."""

    entity_description: MySkodaChargingCurrentDescription

    @property
    def available(self) -> bool:
        """Unavailable while the vehicle lists only the other field."""
        listed = _current_parameters(self.vehicle)
        if listed is not None and self.entity_description.parameter not in listed:
            return False
        return super().available

    def _reported_value(self, key: str = "value") -> str | None:
        """Return the current the vehicle reports."""
        value = clean_value(self.get(self.entity_description.value_path))
        if value is None:
            return None
        normalised = str(value).lower()
        return normalised if normalised in (self.options or []) else None

    @property
    def current_option(self) -> str | None:
        """The requested current until confirmed, then the reported one."""
        return self._with_pending(self._reported_value())

    async def async_select_option(self, option: str) -> None:
        """Send the new charging current to the vehicle."""
        kwargs = self.entity_description.to_api(option)
        await self.coordinator.async_send_command(
            self.vin,
            lambda: self.coordinator.api.async_set_charging_current(self.vin, **kwargs),
            "Setting the charging current",
        )
        self._set_pending(option)
