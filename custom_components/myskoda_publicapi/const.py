"""Constants for the MySkoda PublicAPI (public API) integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "myskoda_publicapi"
MANUFACTURER: Final = "Škoda"

# --- API ---------------------------------------------------------------------

API_BASE_URL: Final = "https://public.api.connect.skoda-auto.cz"
API_KEY_HEADER: Final = "X-API-Key"
API_KEY_EXPIRES_HEADER: Final = "X-API-Key-Expires-At"

HEADER_RATELIMIT_LIMIT: Final = "RateLimit-Limit"
HEADER_RATELIMIT_REMAINING: Final = "RateLimit-Remaining"
HEADER_RATELIMIT_RESET: Final = "RateLimit-Reset"
HEADER_RETRY_AFTER: Final = "Retry-After"

API_KEY_MANAGEMENT_URL: Final = "https://go.skoda.eu/api-keys"

#: All parts of the vehicle payload that can be requested via ``include``.
#: We normally omit ``include`` entirely so unsupported parts are silently
#: absent instead of producing ``*_UNSUPPORTED`` entries in ``errors``.
VEHICLE_PARTS: Final = (
    "info",
    "status",
    "fuelStatus",
    "odometer",
    "parkingPosition",
    "airConditioning",
    "auxiliaryHeating",
    "activeVentilation",
    "charging",
    "chargingProfiles",
    "operations",
)

# Remote operations, named after the ``operationId`` of their endpoint. The
# vehicle lists the ones it supports in ``operations`` (API 1.2.0).
OP_START_CHARGING: Final = "startCharging"
OP_STOP_CHARGING: Final = "stopCharging"
OP_SET_CHARGING_CURRENT: Final = "setChargingCurrent"
OP_SET_CHARGING_LIMIT: Final = "setChargingLimit"
OP_SET_CHARGE_MODE: Final = "setChargeMode"
OP_UPDATE_CHARGING_PROFILE: Final = "updateChargingProfile"
OP_START_AIR_CONDITIONING: Final = "startAirConditioning"
OP_STOP_AIR_CONDITIONING: Final = "stopAirConditioning"
OP_START_AUXILIARY_HEATING: Final = "startAuxiliaryHeating"
OP_STOP_AUXILIARY_HEATING: Final = "stopAuxiliaryHeating"
OP_START_ACTIVE_VENTILATION: Final = "startActiveVentilation"
OP_STOP_ACTIVE_VENTILATION: Final = "stopActiveVentilation"

# Vehicle-dependent request body fields of ``startAuxiliaryHeating``.
PARAM_TARGET_TEMPERATURE: Final = "targetTemperature"
PARAM_START_MODE: Final = "startMode"
# Vehicle-dependent request body fields of ``setChargingCurrent``; a vehicle
# lists exactly one of them (API 1.3.0).
PARAM_CHARGING_CURRENT: Final = "chargingCurrent"
PARAM_MAX_CHARGING_CURRENT_AMPERE: Final = "maxChargingCurrentAmpere"

# Problem types (RFC 9457) documented by the API.
PROBLEM_API_KEY_EXPIRED: Final = f"{API_BASE_URL}/problems/api-key-expired"
PROBLEM_API_KEY_NOT_AUTHORIZED: Final = (
    f"{API_BASE_URL}/problems/api-key-not-authorized"
)
PROBLEM_OPERATION_NOT_AUTHORIZED: Final = (
    f"{API_BASE_URL}/problems/operation-not-authorized"
)
PROBLEM_OPERATION_NOT_SUPPORTED: Final = (
    f"{API_BASE_URL}/problems/operation-not-supported"
)
PROBLEM_OPERATION_DISABLED: Final = f"{API_BASE_URL}/problems/operation-disabled"
PROBLEM_RATE_LIMIT_EXCEEDED: Final = f"{API_BASE_URL}/problems/rate-limit-exceeded"
PROBLEM_VEHICLE_NOT_ACCEPTING: Final = (
    f"{API_BASE_URL}/problems/vehicle-not-accepting-requests"
)

# --- Configuration -----------------------------------------------------------

CONF_API_KEY: Final = "api_key"
CONF_VINS: Final = "vins"
CONF_SPIN: Final = "spin"
CONF_POLL_INTERVAL: Final = "poll_interval_in_minutes"
CONF_REFRESH_AFTER_COMMAND: Final = "refresh_after_command"
CONF_READONLY: Final = "readonly"

#: The quota is per API key and shared by every vehicle and every command. The
#: documentation says 20 requests per hour; keys have since been observed with
#: 50 (``RateLimit-Limit``). 30 minutes is safe under either.
DEFAULT_POLL_INTERVAL: Final = 30
#: Fractions are allowed, so a higher quota can be used fully: at 50 requests
#: per hour, 1.5 minutes polls one vehicle 40 times and leaves 10 for commands.
MIN_POLL_INTERVAL: Final = 1
MAX_POLL_INTERVAL: Final = 1440
POLL_INTERVAL_STEP: Final = 0.1

#: The documented quota, used until a response reports the real one.
DOCUMENTED_RATE_LIMIT: Final = 20
#: Requests per hour kept free of polling when recommending an interval: a
#: command costs one, its follow-up refresh another.
RATE_LIMIT_RESERVE: Final = 10

DEFAULT_REFRESH_AFTER_COMMAND: Final = True
#: Vehicles answer a command asynchronously; give them a moment before polling.
REFRESH_AFTER_COMMAND_DELAY: Final = 30
#: How long a setting sent to the vehicle is shown before it is confirmed.
#: The vehicle usually reports a new setting within one to two minutes.
PENDING_VALUE_TIMEOUT: Final = timedelta(minutes=5)
#: Never spend the last few requests of the quota on an automatic refresh.
REFRESH_AFTER_COMMAND_MIN_QUOTA: Final = 3

#: Minimum spacing between two manually triggered refreshes.
MANUAL_REFRESH_COOLDOWN: Final = 60.0

#: Fallbacks used when the quota is exhausted and the API gives no Retry-After.
DEFAULT_BACKOFF_SECONDS: Final = 300

# --- Local (non-API) command parameters --------------------------------------

DEFAULT_TARGET_TEMPERATURE: Final = 21.0
MIN_TARGET_TEMPERATURE: Final = 16.0
MAX_TARGET_TEMPERATURE: Final = 29.5
TARGET_TEMPERATURE_STEP: Final = 0.5

DEFAULT_AUX_HEATING_DURATION: Final = 20
MIN_AUX_HEATING_DURATION: Final = 5
MAX_AUX_HEATING_DURATION: Final = 60

AUX_START_MODE_HEATING: Final = "HEATING"
AUX_START_MODE_VENTILATION: Final = "VENTILATION"
AUX_START_MODES: Final = (AUX_START_MODE_HEATING, AUX_START_MODE_VENTILATION)

#: Vehicles "typically accept values between 50 and 100 in steps of 10".
MIN_CHARGING_LIMIT: Final = 50
MAX_CHARGING_LIMIT: Final = 100
CHARGING_LIMIT_STEP: Final = 10

CHARGING_CURRENT_LEVELS: Final = ("REDUCED", "MAXIMUM")
CHARGING_CURRENT_AMPERES: Final = (5, 10, 13, 32)

CHARGE_MODES: Final = (
    "MANUAL",
    "TIMER",
    "TIMER_CHARGING_WITH_CLIMATISATION",
    "PREFERRED_CHARGING_TIMES",
    "ONLY_OWN_CURRENT",
    "IMMEDIATE_DISCHARGING",
    "HOME_STORAGE_CHARGING",
)

# --- Services ----------------------------------------------------------------

SERVICE_REFRESH: Final = "refresh"
SERVICE_START_CHARGING: Final = "start_charging"
SERVICE_STOP_CHARGING: Final = "stop_charging"
SERVICE_START_AIR_CONDITIONING: Final = "start_air_conditioning"
SERVICE_STOP_AIR_CONDITIONING: Final = "stop_air_conditioning"
SERVICE_START_AUXILIARY_HEATING: Final = "start_auxiliary_heating"
SERVICE_STOP_AUXILIARY_HEATING: Final = "stop_auxiliary_heating"
SERVICE_START_ACTIVE_VENTILATION: Final = "start_active_ventilation"
SERVICE_STOP_ACTIVE_VENTILATION: Final = "stop_active_ventilation"
SERVICE_SET_CHARGING_LIMIT: Final = "set_charging_limit"
SERVICE_SET_CHARGE_MODE: Final = "set_charge_mode"
SERVICE_SET_CHARGING_CURRENT: Final = "set_charging_current"
SERVICE_UPDATE_CHARGING_PROFILE: Final = "update_charging_profile"

ATTR_VIN: Final = "vin"
ATTR_TEMPERATURE: Final = "temperature"
ATTR_WITHOUT_EXTERNAL_POWER: Final = "without_external_power"
ATTR_DURATION: Final = "duration"
ATTR_START_MODE: Final = "start_mode"
ATTR_SPIN: Final = "spin"
ATTR_TARGET_SOC: Final = "target_soc"
ATTR_CHARGE_MODE: Final = "charge_mode"
ATTR_CHARGING_CURRENT: Final = "charging_current"
ATTR_MAX_CURRENT_AMPERE: Final = "max_current_ampere"
ATTR_PROFILE_ID: Final = "profile_id"
ATTR_MAX_CHARGING_CURRENT: Final = "max_charging_current"
ATTR_AUTO_UNLOCK_PLUG: Final = "auto_unlock_plug"
ATTR_MIN_SOC_ENABLED: Final = "min_soc_enabled"
ATTR_MIN_SOC: Final = "min_soc"

# --- Value vocabularies ------------------------------------------------------

CHARGING_STATES_ACTIVE: Final = frozenset({"CHARGING"})
CHARGING_STATES_CABLE_DISCONNECTED: Final = frozenset({"CONNECT_CABLE"})
CHARGING_STATE_ERROR: Final = "CHARGING_ERROR"
PLUG_CONNECTED: Final = "CONNECTED"
PLUG_DISCONNECTED: Final = "DISCONNECTED"
PLUG_LOCKED: Final = "LOCKED"
PLUG_UNLOCKED: Final = "UNLOCKED"

AIR_CONDITIONING_STATES_ACTIVE: Final = frozenset(
    {"COOLING", "HEATING", "HEATING_AUXILIARY", "VENTILATION"}
)
AUXILIARY_HEATING_STATES_ACTIVE: Final = frozenset(
    {"PREHEATING", "HEATING_AUXILIARY", "VENTILATION"}
)
ACTIVE_VENTILATION_STATES_ACTIVE: Final = frozenset({"PREHEATING", "VENTILATION"})

#: Values that mean "the vehicle did not tell us" rather than a real state.
UNKNOWN_VALUES: Final = frozenset({"UNKNOWN", "UNSUPPORTED"})
