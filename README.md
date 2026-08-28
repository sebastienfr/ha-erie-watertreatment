# Erie Water Treatment — Home Assistant integration

Home Assistant integration for **Erie IQsoft** water softeners driven by the
**Erie Connect** cloud (Pentair). It exposes 26 entities: water consumption,
remaining capacity, regeneration history, salt usage and alerts.

[![Add this repository to HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=sebastienfr&repository=ha-erie-watertreatment&category=integration)

[![Validate](https://github.com/sebastienfr/ha-erie-watertreatment/actions/workflows/validate.yml/badge.svg)](https://github.com/sebastienfr/ha-erie-watertreatment/actions/workflows/validate.yml)
![HACS](https://img.shields.io/badge/HACS-custom-41BDF5.svg)
![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)

> Unofficial integration, not affiliated with Erie Water Treatment or Pentair.
> The cloud API is not publicly documented: it was reconstructed by observing
> the mobile application's traffic and may change without notice.

## Entities

The identifiers below assume an appliance named `home` in the mobile
application — an “Erie home” device in Home Assistant — and an instance
configured in English.

> **Your actual identifiers may differ.** Entities declare `has_entity_name`,
> so Home Assistant builds their `entity_id` from the device name and the
> translated entity name, in your instance's language at the time they were
> added. On a French instance, `capacity_level` becomes `niveau_de_capacite`.
> Check the exact identifiers under **Developer tools → States**, or rename the
> entities from their settings page — which the modern naming makes possible,
> unlike the original version that had no `unique_id`.

### Sensors

| Entity | Example | Unit | Notes |
|---|---|---|---|
| `sensor.erie_home_total_volume` | 358,476 | L | Total volume since installation. Increasing counter, usable in the **Energy dashboard**. |
| `sensor.erie_home_water_flow` | 0 | L/min | Instantaneous flow. |
| `sensor.erie_home_remaining_capacity` | 2,930 | L | Softened water left before regeneration. |
| `sensor.erie_home_capacity_level` | 97 | % | Equivalent of the application's progress bar. |
| `sensor.erie_home_days_remaining` | 16 | d | Days left, as reported by the appliance. |
| `sensor.erie_home_status` | `In Service` | — | Operating status. |
| `sensor.erie_home_last_regeneration` | 2026-08-27 15:59 | — | Timestamp of the last regeneration. |
| `sensor.erie_home_last_maintenance` | `unknown` | — | Empty until a service is recorded. |
| `sensor.erie_home_regeneration_count` | 175 | — | Total regenerations. The last 20 are listed in an attribute. |
| `sensor.erie_home_salt_used_last_regeneration` | 1,250 | g | Salt consumed by the last regeneration. |
| `sensor.erie_home_last_regeneration_level` | 40 | % | Share of a full regeneration (3,125 g). |
| `sensor.erie_home_consumption_today` | 0 | L | Consumption for the current day. |
| `sensor.erie_home_consumption_this_month` | 2,224 | L | Consumption for the current month. |
| `sensor.erie_home_warning` | `None` | — | Normalised, **translated** warning: None / Low salt / Maintenance required / Other. |
| `sensor.erie_home_warnings` | `unknown` | — | Raw labels returned by the API, joined. Full list in an attribute. |
| `sensor.erie_home_water_hardness` | 36 | °f | Installation hardness; the unit follows the appliance setting. |
| `sensor.erie_home_hardness_unit` | `°f` | — | Unit configured on the appliance. |
| `sensor.erie_home_system_time` | `0:36` | — | Appliance internal clock. |
| `sensor.erie_home_scheduled_regeneration_time` | `02:00 h` | — | Scheduled regeneration time. |
| `sensor.erie_home_device_language` | `French` | — | Appliance language. |

### Binary sensors

| Entity | Class | Notes |
|---|---|---|
| `binary_sensor.erie_home_low_salt` | problem | Low salt level alert. |
| `binary_sensor.erie_home_maintenance_required` | problem | Service due. |
| `binary_sensor.erie_home_problem` | problem | At least one active warning. |
| `binary_sensor.erie_home_holiday_mode` | — | Holiday mode enabled. |
| `binary_sensor.erie_home_salt_alarm_enabled` | — | Cloud-side “salt alarm” notification enabled. |
| `binary_sensor.erie_home_maintenance_alarm_enabled` | — | Cloud-side “maintenance” notification enabled. |

Entities marked as diagnostic are grouped separately on the device page. Those
the water softener does not advertise — through the `features` endpoint — are
not created at all.

## Several water softeners

If your account drives more than one appliance — a main residence and a holiday
home, for instance — the setup offers a selection menu. **Each softener gets its
own config entry**: simply add the integration again to configure the next one.
Already configured appliances drop out of the list, and when none is left the
setup stops and says so.

Each appliance becomes a separate device in Home Assistant, with its own serial
number, entities and prefix (`Erie house`, `Erie cottage`).

## Languages

The integration ships in **English and French**; Home Assistant picks up your
instance's language for entity names, setup screens and error messages.

The Erie Connect API itself is always queried in English: that is what makes
warning recognition reliable, whatever language the appliance is set to.
Warnings are therefore reduced to normalised states that Home Assistant
translates — `sensor.*_warning` reads “Niveau de sel bas” on a French instance.
The raw API label stays available on `sensor.*_warnings` and in its attributes.

To add a language, copy `custom_components/erie_watertreatment/translations/en.json`
under the wanted language code and translate the values; `make test` checks that
no key is missing and no label is empty.

## Installation

### Through HACS (recommended)

1. Click the **Add this repository to HACS** button above, or in HACS:
   **⋮ → Custom repositories**, this repository's URL, category **Integration**.
2. Install “Erie Water Treatment”, then restart Home Assistant.

### Manually

```bash
make install HA_CONFIG=/path/to/config
```

Or copy `custom_components/erie_watertreatment/` into the `custom_components/`
folder of your configuration and restart.

## Setup

**Settings → Devices & services → Add integration → Erie Water Treatment**, then
enter the credentials of the Erie Connect / Pentair Home mobile application.

The integration polls the cloud every 90 seconds for the live state. Settings,
regeneration history and consumption graphs, which change slowly, are re-read
roughly every 15 minutes — to keep the load on an undocumented API reasonable.

If the password changes, Home Assistant offers a **re-authentication** flow; the
integration no longer has to be removed and added again.

## Lovelace cards

### Overview

```yaml
type: entities
title: Water softener
entities:
  - entity: sensor.erie_home_status
    name: Status
  - entity: sensor.erie_home_capacity_level
    name: Remaining capacity
  - entity: sensor.erie_home_remaining_capacity
    name: Softened water left
  - entity: sensor.erie_home_days_remaining
    name: Days until regeneration
  - entity: sensor.erie_home_last_regeneration
    name: Last regeneration
  - entity: sensor.erie_home_salt_used_last_regeneration
    name: Salt used
  - entity: binary_sensor.erie_home_low_salt
    name: Salt level
```

### Water consumption

Because `total_volume` is declared with `device_class: water` and
`state_class: total_increasing`, Home Assistant computes its own statistics.
The native card is enough, with no dependency on `mini-graph-card`:

```yaml
type: statistics-graph
title: Daily water consumption
entities:
  - sensor.erie_home_total_volume
stat_types:
  - change
period: day
days_to_show: 30
chart_type: bar
```

That sensor can also be added to the **Energy dashboard**
(*Settings → Dashboards → Energy → Water consumption*).

> The `consumption_today` and `consumption_this_month` sensors deliberately have
> no `device_class`, so they are not offered to the Energy dashboard where they
> would duplicate `total_volume`.

## Automations

### Low salt alert

```yaml
automation:
  - alias: "Water softener — low salt"
    triggers:
      - trigger: state
        entity_id: binary_sensor.erie_home_low_salt
        to: "on"
        for: "01:00:00"
    actions:
      - action: notify.mobile_app_iphone
        data:
          title: "Water softener"
          message: "🧂 Salt is running low, time to refill the brine tank."
```

### Regeneration reminder

```yaml
automation:
  - alias: "Water softener — no recent regeneration"
    triggers:
      - trigger: time
        at: "09:00:00"
    conditions:
      - condition: template
        value_template: >
          {{ states('sensor.erie_home_last_regeneration') not in
             ['unknown', 'unavailable'] and
             (now() - as_datetime(states('sensor.erie_home_last_regeneration'))).days > 30 }}
    actions:
      - action: notify.mobile_app_iphone
        data:
          message: "No regeneration for more than 30 days."
```

## Troubleshooting

Two standalone tools diagnose the setup without Home Assistant. They read the
credentials from a local `.env` file, never from the command line:

```bash
cp .env.example .env && chmod 600 .env   # then fill in your credentials
make diag        # query every endpoint and print the raw responses
make selftest    # print the entities as they will be created, with their values
```

`.env` is git-ignored. `make diag --dump` redacts personal data (address,
tokens) so the result can be attached to an issue, and refuses to write inside
the repository.

To enable verbose logging:

```yaml
logger:
  logs:
    custom_components.erie_watertreatment: debug
```

## Development

```bash
make help       # list the available targets
make venv       # development environment
make check      # ruff + unit tests
make test       # tests only (no network access)
```

The tests run without installing Home Assistant: `tools/ha_stubs.py` provides
stand-ins for the modules involved. They are based on responses actually
observed on an appliance, including its edge cases (empty `last_maintenance`,
values suffixed with their unit).

## Known limitations

- **Read-only.** The API does accept writes (`POST settings`,
  `PUT notifications`), but the shape of those requests has not been
  established, so nothing is ever sent to the appliance. The mobile
  application's actions — “Salt added?”, “Regenerate now”, “Holiday mode” — are
  not exposed.
- `days_remaining` is undocumented by the API; it is surfaced as-is.
- Warning labels are requested in English, since salt detection relies on them.

## Credits and licences

This repository continues two projects by **Tomasz Gebarowski**, whose commit
history it preserves:

- [`erie-watertreatment-homeassistant`](https://github.com/tgebarowski/erie-watertreatment-homeassistant) — the original integration (Apache-2.0);
- [`erie-connect`](https://github.com/tgebarowski/erie-connect) — the API client (MIT), now **vendored in this repository** (`api.py`) and rewritten to be asynchronous, which removes every external dependency.

See [NOTICE](NOTICE) for the detailed attributions. This repository is
distributed under the Apache-2.0 licence.
