"""Select entities for the MySkoda PublicAPI integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    AUX_START_MODE_HEATING,
    AUX_START_MODES,
    CHARGE_MODES,
    OP_SET_CHARGE_MODE,
    OP_START_AUXILIARY_HEATING,
    PARAM_START_MODE,
)
from .coordinator import MySkodaPublicApiConfigEntry, VehicleState
from .entity import MySkodaEntityDescriptionMixin, MySkodaVehicleEntity, entity_exists
from .utils import clean_value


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

    @property
    def current_option(self) -> str | None:
        """The mode the vehicle currently reports."""
        mode = clean_value(self.get("charging.settings.preferredChargeMode"))
        if mode is None:
            return None
        normalised = str(mode).lower()
        return normalised if normalised in self.options else None

    async def async_select_option(self, option: str) -> None:
        """Send the new charge mode to the vehicle."""
        await self.coordinator.async_send_command(
            self.vin,
            lambda: self.coordinator.api.async_set_charge_mode(
                self.vin, option.upper()
            ),
            "Changing the charge mode",
        )
