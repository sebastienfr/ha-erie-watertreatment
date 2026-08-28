"""Constants for the Erie Water Treatment integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "erie_watertreatment"

MANUFACTURER = "Erie Water Treatment"
# Prefix applied to the free-form name returned by the cloud, so entities stay
# recognisable ("home" would otherwise yield `sensor.home_*`).
DEVICE_NAME_PREFIX = "Erie"
DEVICE_NAME_FALLBACK = "Erie IQsoft"
DEFAULT_MODEL = "IQsoft"

# Polling interval for live data (status, flow, volume). The cloud API
# documents no quota; this stays close to the mobile application's own rate.
SCAN_INTERVAL = timedelta(seconds=90)

# Settings, regeneration history and consumption graphs change slowly.
# Refreshing them on every cycle would more than double the traffic sent to an
# undocumented API for no benefit, so they are re-read every N cycles —
# roughly every quarter of an hour.
SLOW_UPDATE_CYCLES = 10

# Keys of the configuration data persisted in the config entry.
CONF_DEVICE_ID = "device_id"
CONF_DEVICE_NAME = "device_name"
CONF_SERIAL = "serial"

# Fields found in the API responses.
KEY_STATUS = "status"
KEY_TITLE = "title"
KEY_PERCENTAGE = "percentage"
KEY_EXTRA = "extra"
KEY_DAYS_REMAINING = "days_remaining"
KEY_WARNINGS = "warnings"
KEY_DESCRIPTION = "description"
KEY_HOLIDAY_MODE = "holiday_mode"
KEY_META = "meta"
KEY_REGEN_TIME = "regen_time"
KEY_FLOW = "flow"
KEY_TOTAL_VOLUME = "total_volume"
KEY_LAST_REGENERATION = "last_regeneration"
KEY_LAST_MAINTENANCE = "last_maintenance"
KEY_NR_REGENERATIONS = "nr_regenerations"
KEY_SERIAL = "serial"
KEY_SOFTWARE = "software"
KEY_SETTINGS = "settings"
KEY_NOTIFICATIONS = "notifications"
KEY_INSTALL_HARDNESS = "install_hardness"
KEY_SYSTEM_TIME = "system_time"
KEY_LANGUAGE = "language"
KEY_HARD_UNITS = "hard_units"
KEY_VALUE = "value"
KEY_DATETIME = "datetime"
KEY_SALT_USED = "salt_used"
KEY_FEATURE = "feature"

# Entity identifiers: suffix of the unique_id and translation key.
SENSOR_TOTAL_VOLUME = "total_volume"
SENSOR_WATER_FLOW = "water_flow"
SENSOR_REMAINING_CAPACITY = "remaining_capacity"
SENSOR_CAPACITY_PERCENTAGE = "capacity_percentage"
SENSOR_DAYS_REMAINING = "days_remaining"
SENSOR_LAST_REGENERATION = "last_regeneration"
SENSOR_LAST_MAINTENANCE = "last_maintenance"
SENSOR_REGENERATION_COUNT = "regeneration_count"
SENSOR_STATUS = "status"
SENSOR_WARNINGS = "warnings"
SENSOR_WARNING_STATE = "warning_state"
SENSOR_SALT_USED_LAST = "salt_used_last_regeneration"
SENSOR_LAST_REGEN_PERCENTAGE = "last_regeneration_percentage"
SENSOR_CONSUMPTION_TODAY = "consumption_today"
SENSOR_CONSUMPTION_MONTH = "consumption_month"
SENSOR_WATER_HARDNESS = "water_hardness"
SENSOR_HARDNESS_UNIT = "hardness_unit"
SENSOR_SYSTEM_TIME = "system_time"
SENSOR_REGEN_TIME = "regeneration_time"
SENSOR_DEVICE_LANGUAGE = "device_language"

BINARY_SENSOR_LOW_SALT = "low_salt"
BINARY_SENSOR_MAINTENANCE_REQUIRED = "maintenance_required"
BINARY_SENSOR_HOLIDAY_MODE = "holiday_mode"
BINARY_SENSOR_PROBLEM = "problem"
BINARY_SENSOR_SALT_ALARM_ENABLED = "salt_alarm_enabled"
BINARY_SENSOR_MAINTENANCE_ALARM_ENABLED = "maintenance_alarm_enabled"

# Extra state attributes.
ATTR_WARNINGS = "warnings"
ATTR_WARNING_COUNT = "warning_count"
ATTR_REGENERATION_HISTORY = "regeneration_history"

# Normalised warning states. The API returns free-form English labels; they are
# reduced to these keys, which Home Assistant then translates according to the
# instance language (see translations/*.json). The raw label stays available
# through the `warnings` sensor.
WARNING_STATE_NONE = "none"
WARNING_STATE_LOW_SALT = "low_salt"
WARNING_STATE_MAINTENANCE = "maintenance_required"
WARNING_STATE_OTHER = "other"

WARNING_STATES = (
    WARNING_STATE_NONE,
    WARNING_STATE_LOW_SALT,
    WARNING_STATE_MAINTENANCE,
    WARNING_STATE_OTHER,
)

# Normalised operating states. `dashboard.status.title` is a free-form English
# label ("In Service"); it is reduced to these keys so Home Assistant can
# translate it. The raw label stays available as an attribute.
STATUS_STATE_IN_SERVICE = "in_service"
STATUS_STATE_REGENERATING = "regenerating"
STATUS_STATE_STANDBY = "standby"
STATUS_STATE_HOLIDAY = "holiday"
STATUS_STATE_ERROR = "error"
STATUS_STATE_OTHER = "other"

STATUS_STATES = (
    STATUS_STATE_IN_SERVICE,
    STATUS_STATE_REGENERATING,
    STATUS_STATE_STANDBY,
    STATUS_STATE_HOLIDAY,
    STATUS_STATE_ERROR,
    STATUS_STATE_OTHER,
)

# Matched in order: "Out of service" holds "service" but means a fault, so the
# error keywords must be tested first.
STATUS_KEYWORDS = (
    (STATUS_STATE_ERROR, ("error", "fault", "alarm", "out of service", "failure")),
    (STATUS_STATE_REGENERATING, ("regen", "recharg", "brine", "backwash")),
    (STATUS_STATE_HOLIDAY, ("holiday", "vacation", "away")),
    (STATUS_STATE_STANDBY, ("standby", "stand-by", "idle", "pause")),
    (STATUS_STATE_IN_SERVICE, ("service", "operation", "running", "normal", "ok")),
)

ATTR_RAW_STATUS = "raw_status"

# Keywords looked for in the warnings. The `language` header sent to the API is
# pinned to "en", so the labels always come back in English.
WARNING_KEYWORDS_SALT = ("salt",)
WARNING_KEYWORDS_MAINTENANCE = ("maintenance", "service")

# Value returned by the `features` endpoint for a supported capability, and the
# capability keys that gate the creation of some entities.
FEATURE_AVAILABLE_KEY = "available"
FEATURE_FLOW = "flow"
FEATURE_TOTAL_VOLUME = "total_volume"
FEATURE_NUMBER_OF_REGENS = "number_of_regens"
FEATURE_LAST_REGEN_INFO = "last_regen_info"
FEATURE_LAST_MAINTENANCE = "last_maintenance"
FEATURE_REMAINING_CAPACITY = "remaining_capacity"
FEATURE_PROGRESS_BAR = "progress_bar"
FEATURE_STATUS = "status"
FEATURE_HARDNESS = "hardness"
FEATURE_HARDNESS_UNITS = "hardness_units"
FEATURE_SALT_ALARM = "salt_alarm"
FEATURE_MAINTENANCE_ALARM = "maintenance_alarm"
FEATURE_HOLIDAY_TOGGLE = "holiday_toggle"
FEATURE_SYSTEM_TIME = "system_time"
FEATURE_LANGUAGE = "language"
FEATURE_GRAPHS = "graphs"

# Water hardness unit. The appliance exposes its current setting ("°f", "°d" or
# "PPM"); this value is only a fallback until settings have been read. Home
# Assistant has no device class for hardness, so the unit is used as-is.
HARDNESS_UNIT_DEFAULT = "°f"
