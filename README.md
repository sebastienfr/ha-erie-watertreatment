<img src="https://raw.githubusercontent.com/sebastienfr/ha-erie-watertreatment/main/img/icon.png" width="104" align="right" alt="Erie Water Treatment">

# Erie Water Treatment — Home Assistant integration

Home Assistant integration for **Erie IQsoft** water softeners driven by the
**Erie Connect** cloud (Pentair). It exposes 26 entities: water consumption,
remaining capacity, regeneration history, salt usage and alerts.

[![Add this repository to HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=sebastienfr&repository=ha-erie-watertreatment&category=integration)

[![Validate](https://github.com/sebastienfr/ha-erie-watertreatment/actions/workflows/validate.yml/badge.svg)](https://github.com/sebastienfr/ha-erie-watertreatment/actions/workflows/validate.yml)
![HACS](https://img.shields.io/badge/HACS-custom-41BDF5.svg)
![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)

![Dashboard](https://raw.githubusercontent.com/sebastienfr/ha-erie-watertreatment/main/img/screenshots/dashboard.png)

> Unofficial integration, not affiliated with Erie Water Treatment or Pentair.
> The cloud API is not publicly documented: it was reconstructed by observing
> the mobile application's traffic and may change without notice.
>
> The screenshots come from a French instance; entity names follow the language
> of your own Home Assistant.

## Installation

### Through HACS (recommended)

1. Click the **Add this repository to HACS** button above, or in HACS:
   **⋮ → Custom repositories**, this repository's URL, category **Integration**.
2. Install “Erie Water Treatment”, then **restart Home Assistant**.

### Manually

```bash
make install HA_CONFIG=/path/to/config
```

Or copy `custom_components/erie_watertreatment/` into the `custom_components/`
folder of your configuration and restart.

> Restarting matters: reloading the integration is not enough after an upgrade,
> because Python does not re-import an already loaded module.

## Setup

**Settings → Devices & services → Add integration → Erie Water Treatment**, then
enter the credentials of the Erie Connect / Pentair Home mobile application.

<img src="https://raw.githubusercontent.com/sebastienfr/ha-erie-watertreatment/main/img/screenshots/config-flow.png" width="620" alt="Setup screen">

The password field is masked, and the form is translated. If the password ever
changes, Home Assistant offers a **re-authentication** flow instead of forcing
you to delete and re-add the integration.

All entities are grouped under a single device carrying the manufacturer, the
model, the serial number and the firmware version — so they can be renamed and
assigned to an area from the interface.

<img src="https://raw.githubusercontent.com/sebastienfr/ha-erie-watertreatment/main/img/screenshots/device-page.png" width="760" alt="Device page">

## Entities

Identifiers depend on your device name and on the language of your instance.
The examples below assume a device named `Erie home` on an English instance;
check yours under **Developer tools → States**, or list them with:

```jinja
{% for e in integration_entities('erie_watertreatment') %}
{{ e }} = {{ states(e) }}
{%- endfor %}
```

### Sensors

| Entity | Example | Unit | Notes |
|---|---|---|---|
| `total_volume` | 358,520 | L | Total volume since installation. Increasing counter, usable in the **Energy dashboard**. |
| `water_flow` | 0 | L/min | Instantaneous flow. |
| `remaining_capacity` | 2,886 | L | Softened water left before regeneration. |
| `capacity_level` | 96 | % | Equivalent of the application's progress bar. |
| `days_remaining` | 16 | d | Days left, as reported by the appliance. |
| `status` | `In service` | — | Operating state, **translated**; the raw label stays in the `raw_status` attribute. |
| `last_regeneration` | 19 hours ago | — | Timestamp of the last regeneration. |
| `last_maintenance` | `unknown` | — | Empty until a service is recorded. |
| `regeneration_count` | 175 | — | Total regenerations. The last 20 are listed in an attribute. |
| `salt_used_last_regeneration` | 1,250 | g | Salt consumed by the last regeneration. |
| `last_regeneration_level` | 40 | % | Share of a full regeneration (3,125 g). |
| `consumption_today` | 30 | L | Consumption for the current day, **read from the appliance**. |
| `consumption_this_month` | 2,264 | L | Consumption for the current month. |
| `warning` | `None` | — | Normalised, **translated** warning: None / Low salt / Maintenance required / Other. |
| `warnings` | `unknown` | — | Raw labels returned by the API, joined. Full list in an attribute. |
| `water_hardness` | 36 | °f | Installation hardness; the unit follows the appliance setting. |
| `hardness_unit` | `°f` | — | Unit configured on the appliance. |
| `system_time` | `10:53` | — | Appliance internal clock. |
| `scheduled_regeneration_time` | `02:00 h` | — | Scheduled regeneration time. |
| `device_language` | `French` | — | Appliance language. |

### Binary sensors

| Entity | Class | Notes |
|---|---|---|
| `low_salt` | problem | Low salt level alert. |
| `maintenance_required` | problem | Service due. |
| `problem` | problem | At least one active warning. |
| `holiday_mode` | — | Holiday mode enabled. |
| `salt_alarm_enabled` | — | Cloud-side “salt alarm” notification enabled. |
| `maintenance_alarm_enabled` | — | Cloud-side “maintenance” notification enabled. |

Diagnostic entities are grouped separately on the device page. Entities the
appliance does not advertise — through the `features` endpoint — are not
created at all.

## What the integration reads

Every value comes from the same cloud the mobile application uses, so both stay
in agreement. The screenshot below shows the application next to the dashboard
above: `2886 L` remaining, `0 L/min`, regeneration scheduled at `02:00`.

<img src="https://raw.githubusercontent.com/sebastienfr/ha-erie-watertreatment/main/img/screenshots/mobile-app.png" width="330" align="right" alt="Erie Connect mobile application">

| Mobile application | Entity |
|---|---|
| Your appliance is: *In Service* | `status` |
| Current flow | `water_flow` |
| Progress bar | `capacity_level` |
| Remaining capacity | `remaining_capacity` |
| Water consumption graph | `consumption_today` / `consumption_this_month` |
| Holiday mode | `holiday_mode` |
| Settings → Hardness | `water_hardness` |
| Settings → System time | `system_time` |
| Settings → Notifications | `salt_alarm_enabled`, `maintenance_alarm_enabled` |
| Information → Last regeneration | `last_regeneration` |
| Information → Number of regenerations | `regeneration_count` |
| Information → Total volume | `total_volume` |

The application's three actions — *Salt added?*, *Regenerate*, *Holiday mode* —
are **not** exposed; see [Known limitations](#known-limitations).

<br clear="right">

## Polling

Live data (status, flow, volume, capacity) is polled every **90 seconds**, and
so is the hourly graph of the current day: `consumption_today` is compared
against the total counter on the same dashboard, and the two must not drift
apart. Settings, regeneration history and the monthly graph change slowly and
are re-read roughly every **15 minutes**, to keep the load on an undocumented
API reasonable.

Two consequences worth knowing:

- `system_time`, `water_hardness` and `consumption_this_month` can lag by up to
  a quarter of an hour.
- The appliance's own clock may drift from real time — a couple of minutes is
  normal, and `system_time` reports it faithfully rather than correcting it.

## Dashboard

The view above uses **native cards only**, with no extra HACS dependency.
Copy it into **Settings → Dashboards → your dashboard → ⋮ → Raw configuration
editor**, replacing the `erie_home` prefix with your own.

A preconfigured card shipped with the integration, to replace this copy, is a
possible evolution: see
[BACKLOG.md](https://github.com/sebastienfr/ha-erie-watertreatment/blob/main/BACKLOG.md).

<details>
<summary>Full YAML of the view</summary>

```yaml
- title: Water softener
  path: water-softener
  icon: mdi:water-opacity
  type: sections
  max_columns: 3
  sections:
    - type: grid
      cards:
        - type: markdown
          visibility:
            - condition: state
              entity: binary_sensor.erie_home_problem
              state: "on"
          content: |-
            ## ⚠️ {{ state_translated('sensor.erie_home_warning') }}

            {% if is_state('sensor.erie_home_warning', 'other') %}
            {% for w in state_attr('sensor.erie_home_warnings', 'warnings') %}
            - {{ w }}
            {% endfor %}
            {% endif %}

        - type: heading
          heading: Status
          icon: mdi:water-check

        - type: gauge
          entity: sensor.erie_home_capacity_level
          name: Remaining capacity
          min: 0
          max: 100
          needle: true
          severity:
            red: 0
            yellow: 15
            green: 40

        - type: tile
          entity: sensor.erie_home_status
          name: Status
        - type: tile
          entity: sensor.erie_home_water_flow
          name: Current flow
        - type: tile
          entity: sensor.erie_home_remaining_capacity
          name: Softened water left
        - type: tile
          entity: sensor.erie_home_days_remaining
          name: Days until regeneration

        - type: heading
          heading: Alerts
          heading_style: subtitle
          icon: mdi:alert-outline
        - type: tile
          entity: binary_sensor.erie_home_low_salt
          name: Salt level
          state_content: state
        - type: tile
          entity: binary_sensor.erie_home_maintenance_required
          name: Service
          state_content: state

    - type: grid
      cards:
        - type: heading
          heading: Regeneration
          icon: mdi:recycle

        - type: tile
          entity: sensor.erie_home_last_regeneration
          name: Last regeneration
        - type: tile
          entity: sensor.erie_home_regeneration_count
          name: Total count
        - type: tile
          entity: sensor.erie_home_salt_used_last_regeneration
          name: Salt used
        - type: tile
          entity: sensor.erie_home_scheduled_regeneration_time
          name: Scheduled at
        - type: tile
          entity: sensor.erie_home_last_maintenance
          name: Last service

        - type: heading
          heading: Appliance
          heading_style: subtitle
          icon: mdi:information-outline
        - type: entities
          show_header_toggle: false
          entities:
            - sensor.erie_home_water_hardness
            - sensor.erie_home_hardness_unit
            - sensor.erie_home_system_time
            - sensor.erie_home_device_language
            - binary_sensor.erie_home_holiday_mode
            - type: divider
            - binary_sensor.erie_home_salt_alarm_enabled
            - binary_sensor.erie_home_maintenance_alarm_enabled

    - type: grid
      cards:
        - type: heading
          heading: Consumption
          icon: mdi:chart-bar

        - type: tile
          entity: sensor.erie_home_consumption_today
          name: Today
        - type: tile
          entity: sensor.erie_home_consumption_this_month
          name: This month

        - type: statistics-graph
          title: Daily consumption
          entities:
            - sensor.erie_home_total_volume
          stat_types:
            - change
          period: day
          days_to_show: 30
          chart_type: bar

        - type: tile
          entity: sensor.erie_home_total_volume
          name: Meter
          state_content: state

        - type: history-graph
          title: Flow
          hours_to_show: 24
          entities:
            - sensor.erie_home_water_flow
```

</details>

Prefer the `consumption_today` and `consumption_this_month` **sensors** over a
`statistic` card for the current figures: they carry the appliance's own
history, whereas Home Assistant statistics only start the day you install the
integration. Keep `statistics-graph` for the long-term trend.

`total_volume` can also feed the **Energy dashboard**
(*Settings → Dashboards → Energy → Water consumption*), thanks to its
`device_class: water` and `state_class: total_increasing`.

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

### Burst pipe

A massive flow needs the fastest reaction the polling rhythm allows: two
consecutive readings, so about three minutes.

```yaml
automation:
  - alias: "Water — probable burst pipe"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.erie_home_water_flow
        above: 15
        for: "00:03:00"
    conditions:
      - condition: not
        conditions:
          - condition: state
            entity_id: sensor.erie_home_status
            state: regenerating
    actions:
      - action: notify.mobile_app_iphone
        data:
          title: "🚨 Water"
          message: >-
            {{ states('sensor.erie_home_water_flow') }} L/min for 3 minutes —
            shut the water off.
          data:
            push:
              sound:
                name: default
                critical: 1
                volume: 1.0
```

### Tap left running

```yaml
automation:
  - alias: "Water — sustained flow for 10 minutes"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.erie_home_water_flow
        above: 5
        for: "00:10:00"
    conditions:
      - condition: not
        conditions:
          - condition: state
            entity_id: sensor.erie_home_status
            state: regenerating
    actions:
      - action: notify.mobile_app_iphone
        data:
          message: "💧 Water has been flowing above 5 L/min for 10 minutes."
```

### Continuous slow leak

A leaking toilet runs at 0.1 to 1 L/min, far below the threshold above. What
gives a leak away is not its rate but its **steadiness**: household use comes in
bursts and returns to zero, a leak never does.

Hence the upper bound: without it, a long shower or garden watering would
trigger the alert. And 45 minutes rather than 30, because a washing machine
draws water in stages — each return to zero restarts the timer.

```yaml
automation:
  - alias: "Water — continuous low flow"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.erie_home_water_flow
        above: 0
        below: 3
        for: "00:45:00"
    conditions:
      - condition: not
        conditions:
          - condition: state
            entity_id: sensor.erie_home_status
            state: regenerating
    actions:
      - action: notify.mobile_app_iphone
        data:
          message: "💧 Low but uninterrupted flow for 45 minutes — probable leak."
```

### 100 litres in a single hour

`total_volume` only ever grows, so it cannot be compared to a threshold
directly: a `statistics` helper turns it into the volume consumed over a moving
window. Being a counter, it also misses nothing between two polls, unlike the
sampled flow.

Create the helper from the interface — **Settings → Devices & services →
Helpers → Create helper → Statistics** — with:

| Field | Value |
|---|---|
| Entity | `sensor.erie_home_total_volume` |
| Characteristic | **Change** |
| Max age | 1 hour |
| Sampling size | **100** |
| Precision | 0 |

> Raise the sampling size: the default of 20 samples covers only half an hour at
> one reading every 90 seconds, so the helper would silently measure a shorter
> window than the one you asked for.

Or in YAML:

```yaml
sensor:
  - platform: statistics
    name: "Water used last hour"
    unique_id: water_used_last_hour
    entity_id: sensor.erie_home_total_volume
    state_characteristic: change
    max_age:
      hours: 1
    sampling_size: 100
```

```yaml
automation:
  - alias: "Water — 100 L in one hour"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.water_used_last_hour
        above: 100
    actions:
      - action: notify.mobile_app_iphone
        data:
          message: >-
            💧 {{ states('sensor.water_used_last_hour') | round(0) }} L used in
            the past hour.
```

> **Calibrate against your own history.** On the installation these examples come
> from, daily use ranges from 140 to 410 L and the highest hourly peak ever
> recorded is 85 L — so 100 L in an hour is genuinely abnormal there. Check your
> own peaks before reusing the threshold; filling a pool or washing a car will
> cross it.

> **Regeneration.** On the appliance tested, the water a regeneration consumes
> does **not** appear in the consumption graphs: the softener meters the water
> it delivers, not what it flushes to the drain. The `status` condition on each
> automation is a safety net in case yours behaves differently.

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

## Several water softeners

If your account drives more than one appliance — a main residence and a holiday
home, for instance — the setup offers a selection menu. **Each softener gets its
own config entry**: add the integration again to configure the next one. Already
configured appliances drop out of the list.

## Languages

The integration ships in **English and French**; Home Assistant picks up your
instance's language for entity names, setup screens and error messages.

The Erie Connect API itself is always queried in English: that is what makes
status and warning recognition reliable, whatever language the appliance is set
to. Both are reduced to normalised states that Home Assistant translates, while
the raw labels stay available in attributes.

To add a language, copy `custom_components/erie_watertreatment/translations/en.json`
under the wanted language code and translate the values; `make test` checks that
no key is missing and no label is empty.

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
values suffixed with their unit, mixed-case authentication headers).

## Known limitations

- **Read-only.** The API does accept writes (`POST settings`,
  `PUT notifications`), but the shape of those requests has not been
  established, so nothing is ever sent to the appliance. The mobile
  application's actions — *Salt added?*, *Regenerate now*, *Holiday mode* — are
  not exposed.
- `days_remaining` is undocumented by the API; it is surfaced as-is.
- Warning and status labels are requested in English, since their recognition
  relies on them.

## Credits and licences

This repository continues two projects by **Tomasz Gebarowski**, whose commit
history it preserves:

- [`erie-watertreatment-homeassistant`](https://github.com/tgebarowski/erie-watertreatment-homeassistant) — the original integration (Apache-2.0);
- [`erie-connect`](https://github.com/tgebarowski/erie-connect) — the API client (MIT), now **vendored in this repository** (`api.py`) and rewritten to be asynchronous, which removes every external dependency.

See [NOTICE](NOTICE) for the detailed attributions. This repository is
distributed under the Apache-2.0 licence.

The icon and logo (`img/*.svg`) are original artwork made for this project,
released under the same licence. They deliberately do not reuse the
manufacturer's logo: this integration is unofficial and must not be mistaken
for a Pentair product.

They are shipped inside the integration, in
`custom_components/erie_watertreatment/brand/`, where Home Assistant picks them
up automatically — no entry in the `home-assistant/brands` repository is
needed. This requires **Home Assistant 2026.3 or newer**; older versions fall
back to the brands CDN and show a placeholder instead.
