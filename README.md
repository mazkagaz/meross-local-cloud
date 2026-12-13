**English** · [Français](README.fr.md)

# Meross Local Cloud — Home Assistant integration for a local broker

> **Upgrading from 3.x?** Version 4.0.0 changes the Home Assistant domain from
> `meross_cloud` to `meross_local_cloud`. Remove the old integration entry and
> reinstall it; follow the [migration guide](docs/MIGRATION-4.0.md).

![Meross Local Cloud](branding/meross-local-cloud-banner.jpeg)

**Unofficial** Home Assistant integration, distributed via HACS. It controls
Meross devices paired to a local broker, without using the Meross cloud for
daily operation. Only local mode is supported: no official cloud credentials
are requested or used.

Since 3.0, the integration is **driven by the broker's device profiles**. It no
longer depends on `meross_iot`: a profile describes namespaces, payload paths,
entities and commands, and the broker publishes the signed catalog. Adding a
device family no longer requires an integration release, only a profile on the
broker side.

Families currently described: MRS100, **MSS110**, MSS310, MSS425/MSP844 power strips,
MSH300 with MS100/MS130/MTS100/MS200/MS400/GS559/MST subdevices,
MTS200/MTS300/MTS9, MS600, MSL lights, MSS plugs, MSS5 dimmer, MOD/MSXH0
diffusers, MAP100 purifier, EM/EM06 energy meters, MSG/RSG garage doors and
HP110.

- for the MRS100: `number` entities for open/close durations (typed fields), a
  Position slider, **Start calibration** / **Stop calibration** buttons, a
  **Calibration status** sensor, and a cover icon driven by movement (arrows
  while moving, open/closed/partial at rest);
- reliable removal of forgotten devices (Unbind), repairs for devices missing
  for 48 h and for “device without profile”.

## Supported devices

<!-- BEGIN SUPPORT SUMMARY -->

**Device support at a glance** — see the [supported-device matrix](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/SUPPORT.md) for details and issue links.

| Family                   | Profile + tests | Hardware                    |
| ------------------------ | --------------- | --------------------------- |
| MRS100 (roller shutters) | Yes             | Reference — validated       |
| MSS110 (plugs)           | Yes             | Validated (firmware 2.2.4)  |
| MSL610 (light)           | Yes             | Validated                   |
| MSS310 (plugs)           | Yes             | In progress                 |
| MSXH0 (diffuser)         | Yes             | In progress                 |
| MSS305 (plugs)           | Yes             | Validated (firmware 8.3.15) |
| MSS510X (plugs)          | Yes             | Reported working            |
| MSG100 (garage doors)    | Yes             | Reported working            |
| Other catalog families   | Yes             | Not validated               |

40 shipped profiles across the catalog.

<!-- END SUPPORT SUMMARY -->

The integration is profile-driven: it supports the families in the broker
catalog. See the
[supported-device matrix](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/SUPPORT.md)
for hardware status and issue links.

**Stable version 4.1.7**, compatible with broker **1.3.0 or newer** (1.10.9
recommended; 1.4.6 for MRS100 icons, 1.4.8 for Position and typed durations,
**1.7.0 for MSS110/MSS310 ToggleX**, **1.7.10 for MRS100 backlight**,
**1.9.2 for active time rules**, **1.9.3 for the persistent Local Agent
secret**, **1.10.0 for Debian trixie and non-root services**, **1.10.2 for
Local Agent TLS serialization**, **1.10.1 for complete service-log downloads**,
**1.10.8 for generic MSS energy and legacy retirement**, **1.10.9 for
cover/garage modules and the profile notification fix**) and pairer **2.5.1**.

## The three building blocks

| Component | Role | Repository |
|---|---|---|
| **Meross Local Broker** | add-on: MQTT broker + local API | [mazkagaz/meross-local-broker](https://github.com/mazkagaz/meross-local-broker) |
| **Meross Local Cloud** | this Home Assistant integration (HACS) | [mazkagaz/meross-local-cloud](https://github.com/mazkagaz/meross-local-cloud) |
| **Meross Local Pairer** | Android pairing app | [mazkagaz/meross-local-pairer](https://github.com/mazkagaz/meross-local-pairer) |

```
MRS100 ──MQTT/TLS──> Meross Local Broker add-on ──API/MQTT──> this integration
                            ^
                            │ initial pairing
                       Meross Local Pairer (Android)
```

## Version compatibility

<!-- BEGIN VERSION TABLE -->

| Component           | Current version | Notes                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| ------------------- | --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Meross Local Cloud  | 5.3.1           | Profile engine **3.2.0** and schema 4 socle; **5.1.0** activates the MSS energy pilot; **5.2.0** adds the schema 4 family engine and the MSL610 pilot with schema 3 fallback; **5.2.1** fixes tuning and override selection; **5.3.0** aligns profile engine 3.3.0 and the correction plan; **4.1.7** remains the schema 3 line.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Meross Local Broker | 2.3.0           | Minimum 1.2.1 (1.3.0 for the integration); **1.4.8+** for MRS100 Position; **1.5.0+** for HA Container; **1.9.2** for active time rules; **1.9.3** for the persistent Local Agent secret; **1.10.2** for Local Agent TLS serialization; **1.10.3** for MSXH0 and capture lifecycle; **1.10.4** for the profile capability schema; **1.10.5** for the optional MSS electricity profile; **1.10.6** for the behavior module engine; **1.10.7** for controlled hub discovery; **1.10.8** for generic MSS energy and legacy retirement; **1.10.9** for cover/garage modules and the profile notification fix; **2.0.0** for schema 4, engine 3.0 and the generated engine manifest; **2.1.0** activates the MSS energy pilot with engine 3.1 and schema 3 fallback; **2.2.0** adds the schema 4 family engine and the MSL610 pilot; **2.2.1** fixes tuning and override selection; **2.2.2** enables schema 4 profile preview; **2.3.0** aligns the profile engine with 3.3.0 and the correction plan. |
| Meross Local Pairer | 2.6.0           | HTTPS 2004 only; Android 7.0+.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| Home Assistant      | 2025.6          | Minimum 2025.6; tested with 2026.12.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |

<!-- END VERSION TABLE -->

> **Development and release versions:** `main` declares `5.2.2` and includes
> the hardening merged after 5.2.2. The latest published release is `5.2.3`;
> the next release will be prepared from `main`.

## Beta channel

Stable versions are published from `main`. Test versions are `X.Y.Z-beta.N`
**pre-releases** from the `dev` branch: to see and install them in HACS, enable
**“Show beta versions”**. Without that option, only stable versions are
offered. Full procedure: [docs/operations/RELEASING.md](docs/operations/RELEASING.md).

Technical documentation is indexed in [docs/README.md](docs/README.md)
(currently in French; the English translation is in progress).

## Before you start

| Your setup | Broker | This integration |
|---|---|---|
| Home Assistant OS or Supervised | install the **add-on** | install with HACS |
| Home Assistant Container | run the **Docker broker** ([guide](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/guides/DOCKER.md)) | install with HACS, configure manually |

Common prerequisites:

1. A broker is installed and running (add-on or Docker container).
2. A **local account** has been created in the broker (login and password).
   Do not use your official Meross account: this account is independent.
3. At least one Meross device (MRS100 or another family in the catalog) has
   been paired with **Meross Local Pairer**.
4. **HACS** is installed in Home Assistant.
5. Home Assistant 2025.6 or newer (tested with 2026.12).

## Install with HACS

Open **HACS → Integrations**, search for **Meross Local Cloud**, open the entry
and download the latest version, then restart Home Assistant.

If the entry does not appear (older HACS version or cache), add it as a custom
repository:

[![Open your Home Assistant instance and add this repository to HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mazkagaz&repository=meross-local-cloud&category=integration)

Click the badge above, or:

1. Open **HACS → Integrations**.
2. Open the **⋮ → Custom repositories** menu.
3. Add:
   - URL: `https://github.com/mazkagaz/meross-local-cloud`
   - Category: **Integration**
4. Open the **Meross Local Cloud** entry and download the latest version.
5. Restart Home Assistant.

HACS installs the integration, not the broker. On Home Assistant OS or
Supervised the broker is the add-on; on Home Assistant Container it is the
standalone Docker container.

## Home Assistant Container

The broker add-on needs the Supervisor. On **Home Assistant Container**, run
broker **1.5.0 or newer** as a standalone Docker container:
[Docker guide](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/guides/DOCKER.md).
The integration is installed with HACS as usual, then configured manually with
the broker host and the local account; HTTPS and MQTT default to 2004/2001.

## Add the integration

1. **Settings → Devices & services → Add integration**.
2. Search for **Meross Local Cloud**.
3. The wizard discovers the broker over mDNS and shows a single form:

| Field | Value |
|---|---|
| Meross Local Broker address | host or IP, without `https://` (pre-filled when detected) |
| HTTPS port | `2004` (detected or default) |
| MQTT port | `2001` (detected or default) |
| Local login | the broker's local account |
| Password | the local password |

Above the fields, a generic example is shown:
`Example: 192.168.1.10 — HTTPS 2004, MQTT 2001`.

- Broker detected: the fields are pre-filled and “Broker detected
  automatically” is shown in green.
- Broker not detected: the fields are empty and “Broker not detected” is shown
  in red, followed by the link
  **Install or check the Meross Local Broker add-on installation** to
  `https://github.com/mazkagaz/meross-local-broker#readme`.

4. Confirm. Devices already paired appear with their entities.

The broker must be **1.2.2 or newer** for ACK routing and the profile catalog;
**1.3.0** is required for the new families (power strips, sensors, garage
doors, purifier, MST, EM, MSXH0, HP110, MTS9). Its local CA is valid: it is
downloaded from `/ca.crt`, verified and pinned by the integration, then used
for HTTP and MQTT (hostname verification is included when the certificate
covers the configured address).

Unencrypted HTTP (port 2003) and the “ignore certificate validation” options
have been **removed**: every connection uses TLS with a valid CA. An old broker
(invalid CA) must be updated before configuring the integration.

The local login does not have to be an email address: a simple username is
enough. **Never use official Meross cloud credentials**; the integration only
contacts the local broker.

## Forgetting a device

- When the broker publishes `Appliance.Control.Unbind`, the device, its
  subdevices and its entities are removed from Home Assistant immediately.
- A device absent from all successful HTTP polls for **48 hours** triggers a
  “Device no longer paired” repair. Confirming it removes the device and its
  entities; if the device comes back, the repair is cancelled.
- Entries inherited from older versions are reconciled at startup and follow
  the same 48 h delay. To clean up immediately, delete the device in
  **Settings → Devices**.

## Profile backend

The broker publishes a signed catalog (Ed25519). At startup and whenever the
revision changes, the integration:

1. verifies the signature and loads the profiles;
2. queries each device (`System.All`/`Ability`);
3. matches the device to the most specific profile;
4. creates the entities and starts one scheduler per device.

A device without a profile creates no entities and triggers an **No profile
for …** repair. Fixing or adding the profile in the broker catalog is enough.
When the revision changes, the integration advertises the update: a persistent
notification appears and the profile `update` entity offers **Install**. The
installation remains manual so you can choose the moment; no automatic reload
is performed.
To prepare a profile, see the overrides/capture workflow in the broker
repository.

Local MQTT commands use a limit suitable for the local broker (1 message/s
sustained, burst of 5 over 5 s per device) instead of the cloud limit of 200
messages/hour.

## Integration options

In **Settings → Devices & services → Meross Local Cloud → Configure**:

- **Custom HTTP User-Agent**: leave empty unless you need a specific value.
  Changing it reloads the integration so it applies to all HTTP calls.

Diagnostics (**Settings → Devices & services → Meross Local Cloud → Download
diagnostics**) are redacted: credentials hidden, CA, server certificate,
devices, profile backend state (revision, signature, matched/unmatched
devices, errors) and scheduler counters. Logs pseudonymize UUIDs, MAC
addresses, IPs, emails and secrets, so they can be pasted into an issue without
manual masking.

## Entities created

| Entity | Purpose |
|---|---|
| `cover.*` | open, close, position |
| `number.*position*` | position slider, 0–100 % |
| `number.*open*` | opening duration (10–120 seconds) |
| `number.*close*` | closing duration (10–120 seconds) |
| `button.*start_calibration*` | start calibration |
| `button.*stop_calibration*` | interrupt calibration |
| `sensor.*calibration_status*` | `success`, `timeout`, `motor_blocked`, `failed_N` |

## Usage

- **Durations**: edit the `number` entities. The add-on persists the values
  and re-applies them after the shutter reconnects.
- **Position**: use the slider or the cover entity; both stay in sync.
- **Calibration**: start **Start calibration**. The scheduler refreshes
  `Adjust` after the command; the sensor then shows the status returned by the
  device (`success`, `timeout`, `motor_blocked`, `failed_N`).
- **Stop calibration**: interrupts the current movement.

## Update

HACS → Integrations → Meross Local Cloud → **Update**, then restart Home
Assistant. A new GitHub release is published for each version.

## Troubleshooting

| Problem | Check |
|---|---|
| HACS cannot find the repository | public repository, **Integration** category, published release |
| Devices missing after re-adding the Home Assistant integration entry | Removing the entry leaves devices paired and keeps their data on the broker. After re-adding it, check that Home Assistant can reach the same broker over HTTPS and MQTT, that you signed in with the local account that owns the devices, and that the broker's profile catalog includes profiles for them. |
| No device discovered | add-on running, device ONLINE, correct local account |
| HTTP connection error | broker address and HTTPS port `2004` (TLS required) |
| HTTPS certificate rejected | update the broker to 1.3.0 (valid CA) |
| MQTT error | `…:2001` address; broker 1.3.0 required |
| Entities missing | check the “device without profile” repair and the broker catalog |
| Device without profile | add or fix the profile in the catalog; notification then **Install** on the `update` entity |
| Ghost entities after forgetting | Unbind (≤ 60 s), 48 h repair, or delete the device manually |
| Calibration status stuck | check the add-on logs and the `Calibration status` sensor |

## Development tools

Profiles and golden frames rely on
[meross_lan](https://github.com/krahabb/meross_lan) (**MIT**): its vendored
`merossclient` (v6.0.2, pinned commit) provides the protocol and descriptors,
and its `emulator_traces/` traces are the reference for families without a
local capture. meross_lan is not a runtime dependency; it is used for design,
tests and profile validation. See `NOTICE`, `MODIFICATIONS.md` and
`vendor/merossclient/UPSTREAM.md`.

## Origin, license and history

Unofficial fork of
[albertogeniola/meross-homeassistant](https://github.com/albertogeniola/meross-homeassistant),
created by Alberto Geniola, under the **MIT license**. The original copyright
and license notice are kept in `LICENSE`, with a line for the fork changes.
See also `NOTICE`, `MODIFICATIONS.md` and `LEGAL.md`.

The project-wide history and version milestones are in the
[Meross Local Suite history](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/history/PROJECT-HISTORY.en.md).

This fork is neither affiliated with, approved by, nor sponsored by Meross or
the upstream author. Meross is a trademark of its respective owner.
