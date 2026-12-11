# Changelog

This project follows [semantic versioning](https://semver.org/).

## 2.0.10 — 2026-12-11

### Fixed

- The alert card of the README dashboard showed the raw warning key
  (`⚠️ low_salt`) instead of its translation (`⚠️ Niveau de sel bas` on a
  French instance): it read the sensor with `states()`, which returns the key.
  It now uses `state_translated()`. The raw API labels, always in English, are
  listed only for an unrecognised warning, and several of them now render as a
  list instead of a single line. Copy the updated card into your dashboard;
  the integration itself is unchanged.

## 2.0.9 — 2026-08-31

### Fixed

- `consumption_today` lagged behind `total_volume`: the counter is read on
  every cycle (90 s) while the hourly graph it is rebuilt from was only
  fetched on the slow cycle, once every fifteen minutes. The dashboard showed
  64 L against 68 L drawn since midnight — the same water, read at two
  different moments. The day graph now refreshes on every cycle, like the
  counter.

  The extra request is paid for elsewhere: yesterday's graph is frozen once
  the day is over and is now fetched once a day instead of every slow cycle.

## 2.0.8 — 2026-08-28

### Fixed

- `consumption_this_month` had the same timezone flaw as the daily sensor,
  fixed in 2.0.7. `graphs/month` returns daily totals bucketed on UTC days, so
  the local month is shifted at both ends: it opens with the closing hours of
  the last day of the previous month, and the final hours of the last UTC day
  already belong to the next local month. Both boundaries are now accounted
  for — 2292 L instead of 2272 L on the month this was found.

  The opening boundary is cached: it only changes when the month does, so the
  extra request runs once a month rather than on every cycle. The closing one
  reuses the daily graph already being fetched, and only applies on the last
  day of the month.

## 2.0.7 — 2026-08-28

### Fixed

- `consumption_today` under-reported the day's consumption. The API buckets
  consumption by **UTC** hour — the mobile application shifts them to local time
  before plotting — so east of Greenwich the first hours of the local day sit at
  the end of the previous UTC day. Summing a single UTC day silently dropped
  them: 38 L reported against 55 L actually consumed on the day this was found,
  a 31 % shortfall. The sensor now rebuilds the local day from two UTC days,
  using the offset of the Home Assistant timezone, so it stays correct across
  daylight saving changes and west of Greenwich.

  The flow and volume sensors were never affected, since the API returns them
  without any notion of hour — and neither were the alerts documented in 2.0.6,
  which rely on those two.

## 2.0.6 — 2026-08-28

Documentation release; the integration code is unchanged since 2.0.3. The water
alerts published in 2.0.5 were revised before anyone could rely on them, and
2.0.5 was tagged on an earlier commit that did not carry the revision.

### Changed

- The leak alert now bounds the flow on **both** sides (0 to 3 L/min) instead of
  watching for any flow at all. What gives a leak away is not its rate but its
  steadiness: household use comes in bursts and returns to zero, a leak never
  does. Without an upper bound, a long shower would trigger it.
- Its window goes from 30 to 45 minutes: a washing machine draws water in
  stages, and each return to zero restarts the timer, so the longer window rules
  out the remaining long-running uses.
- The alert is no longer restricted to night-time. A leak is just as likely to
  start during the day, when nobody is home to notice it.

### Added

- A burst pipe alert: above 15 L/min for 3 minutes, the fastest reaction the
  90-second polling rhythm allows.
- A condition excluding regeneration on every alert, as a safety net.
- Guidance on calibrating the thresholds against one's own history, and the
  finding that regeneration water does not appear in the consumption graphs.

## 2.0.5 — 2026-08-28

Documentation release; the integration code is unchanged since 2.0.3.

### Added

- Water alert automations: sustained flow, slow overnight leak, and 100 litres
  in a single hour. The last one goes through a `statistics` helper, because
  `total_volume` only ever grows and cannot be compared to a threshold
  directly.
- A note on what these alerts can and cannot see: the softener only measures
  the water flowing through it, and `water_flow` is sampled every 90 seconds
  while `total_volume` misses nothing between polls.

## 2.0.4 — 2026-08-28

Documentation release; the integration code is unchanged since 2.0.3.

### Fixed

- Broken images in the README as rendered by HACS. HACS rewrites the relative
  paths of Markdown images towards the GitHub CDN, but leaves the `src` of raw
  HTML tags untouched — and the README is rendered outside the repository, so
  those resolved to nothing. Every image now uses an absolute URL, which
  renders correctly on GitHub, in HACS and anywhere else.

## 2.0.3 — 2026-08-28

### Added

- Brand images shipped with the integration, in
  `custom_components/erie_watertreatment/brand/`: `icon`, `logo` and a
  `dark_logo` variant whose wordmark stays readable on dark themes, each with
  its hDPI counterpart. Home Assistant 2026.3 and newer pick local brand images
  up automatically and give them priority over the CDN, so the device page no
  longer shows "logo not available" — and no pull request to the
  `home-assistant/brands` repository is required. Older versions keep falling
  back to the CDN placeholder.

### Changed

- The icon now fills its square. The drop left a wide transparent margin, which
  made it look smaller than the other integrations in the list.

## 2.0.2 — 2026-08-28

Documentation release; the integration code is unchanged since 2.0.1.

### Added

- Screenshots of the dashboard, the device page and the setup screen, plus a
  table mapping the mobile application's screens onto the entities.
- A section documenting the polling rhythm: 90 s for live data, about 15
  minutes for settings, history and consumption graphs. Also notes that the
  appliance's own clock may drift by a couple of minutes, which `system_time`
  reports faithfully.

### Changed

- The documented dashboard now reads the current figures from the
  `consumption_today` and `consumption_this_month` sensors rather than from a
  `statistic` card: those sensors carry the appliance's own history, whereas
  Home Assistant statistics only start on the day the integration is installed.

## 2.0.1 — 2026-08-28

### Fixed

- The status sensor exposed the raw English label returned by the API
  ("In Service"), which no translation could reach. It becomes an `enum` whose
  states Home Assistant translates, mapped by keyword so an unknown label falls
  back to "other" instead of being lost. The original label stays readable
  through the `raw_status` attribute. Error keywords are matched first, since
  "Out of service" contains "service" but reports a fault.

### Added

- Original icon (`img/icon.svg`, exported to PNG) and GitHub social preview.
  The manufacturer's logo is deliberately not reused: the integration is
  unofficial.

### Internal

- Deep-copy the test fixture: a shallow copy let a test mutating a nested value
  leak into the following ones.

## 2.0.0 — 2026-08-28

Complete rewrite. The repository becomes a standalone project, installable
through HACS, with no external dependency left.

### Added

- **HACS installation**: `hacs.json`, a `custom_components/` layout, a one-click
  add button and continuous integration (hassfest, HACS action, ruff, pytest).
- **Support for several water softeners**: when an account drives more than one,
  a selection screen appears and each appliance gets its own config entry, with
  its own device and entities. The previous version silently kept the first one.
- **Translated warnings**: a `warning` sensor of type `enum` reduces the API's
  free-form labels to normalised states that Home Assistant translates according
  to the instance language. The raw label stays exposed separately.
- **20 new entities**, bringing the total to 26: real instantaneous flow,
  remaining capacity (litres and percent), days remaining, status, salt used by
  the last regeneration, consumption for the day and the month, hardness,
  hardness unit, system time, scheduled regeneration time, language, holiday
  mode, alarm states, overall warning.
- **Device grouping**: `unique_id` based on the serial number, `DeviceInfo` with
  manufacturer, model, serial number and firmware version. Entities can now be
  renamed from the user interface.
- **Re-authentication flow**: a password change is handled in the interface,
  without removing and re-adding the integration.
- **French and English translations**, for the config flow as well as the entity
  names.
- **Standalone diagnostic tools**: `make diag` (raw API responses), `make probe`
  (API capabilities), `make selftest` (entities and values, outside Home
  Assistant). Credentials are read from a local `.env` file.
- **Unit tests** (103) runnable without installing Home Assistant, based on
  responses actually observed, including a consistency check of the language
  files (no missing key, no empty label, every entity named).
- `Makefile`, `ruff` configuration, `NOTICE` recording the licence attributions.

### Changed

- **API client vendored** (`api.py`) and rewritten on top of aiohttp: the
  `erie-connect==0.4.4` dependency, frozen since May 2023, disappears from the
  manifest, along with running a synchronous client in a thread.
- **TLS verification enabled.** The original client disabled certificate
  validation and therefore had to silence the `urllib3` logger; the API
  certificate is valid, so this was never warranted.
- **`total_volume`** is declared `device_class: water` /
  `state_class: total_increasing`: Home Assistant computes the consumption
  statistics itself and the sensor can feed the Energy dashboard.
- Two-speed polling: 90 s for the live state, roughly 15 minutes for settings,
  history and graphs, to go easy on an undocumented API.
- Entities the appliance does not advertise (`features` endpoint) are no longer
  created.

### Fixed

- `async_unload_entry` always raised a `NameError`: the `asyncio` module was
  used there without being imported.
- Platforms were forwarded once **per platform** with the complete list, which
  created every entity twice.
- The low-salt alert only inspected the **first** warning, so an alert arriving
  in second position went unnoticed. The search now covers every warning,
  case-insensitively.
- `last_maintenance` exposed an empty string instead of an “unknown” state when
  no service had been recorded, which made any date arithmetic on that sensor
  impossible.
- The coordinator was stored in `hass.data[DOMAIN]` without an entry key,
  preventing any second instance.
- The polling interval was hard-coded to 120 s, contradicting the
  `SCAN_INTERVAL` constant set to 90 s.
- `strings.py` had the wrong extension (`.json` expected) and did not declare
  the password field.

### Removed

- The `flow` sensor that simulated a flow rate by subtracting two successive
  `total_volume` readings — it returned `0` at start-up and wrongly declared
  `state_class: total_increasing` on a difference. The real flow now comes from
  the dedicated endpoint, and per-period consumption is computed by Home
  Assistant.

### Migrating from 1.0.3

Entity identifiers change: remove the old integration, delete the manually
installed `custom_components/erie_watertreatment` folder, then add the
integration again. Cards relying on `sensor.erie_watertreatment_flow` should be
replaced with a `statistics-graph` card based on `total_volume` (see the
README). An entry created by version 1.x is detected at start-up and reported
with an explicit message rather than a raw traceback.

## 1.0.3 and earlier

Versions published by Tomasz Gebarowski in the original repository,
[`tgebarowski/erie-watertreatment-homeassistant`](https://github.com/tgebarowski/erie-watertreatment-homeassistant).
