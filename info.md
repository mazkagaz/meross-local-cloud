**English** · [Français](info.fr.md)

# Meross Local Cloud — local broker (fork)

![Meross Local Cloud](branding/meross-local-cloud-banner.jpeg)

> **4.0.0 changes the Home Assistant domain** from `meross_cloud` to
> `meross_local_cloud`. See the
> [migration guide](docs/MIGRATION-4.0.md).

Unofficial Home Assistant integration to control Meross devices paired to a
**local broker**, without the Meross cloud in daily use. Only local mode is
supported: no official cloud credentials are used.

<!-- BEGIN SUPPORT SUMMARY -->

**Device support at a glance** — see the [supported-device matrix](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/SUPPORT.md) for details and issue links.

| Family                   | Profile + tests | Hardware                    |
| ------------------------ | --------------- | --------------------------- |
| MRS100 (roller shutters) | Yes             | Reference — validated       |
| MSS110 (plugs)           | Yes             | Validated (firmware 2.2.4)  |
| MSL610 (light)           | Yes             | Validated                   |
| MSS310 (plugs)           | Yes             | In progress                 |
| MSXH0 (diffuser)         | Yes             | Validated (firmware 3.1.5)  |
| MSS305 (plugs)           | Yes             | Validated (firmware 8.3.15) |
| MSS425f (power strip)    | Yes             | Validated (firmware 4.2.3)  |
| MSS510X (plugs)          | Yes             | Reported working            |
| MSG100 (garage doors)    | Yes             | Reported working            |
| Other catalog families   | Yes             | Not validated               |

42 shipped profiles across the catalog.

<!-- END SUPPORT SUMMARY -->

## Quick install

1. First install the
   [Meross Local Broker](https://github.com/mazkagaz/meross-local-broker) add-on.
2. Pair the device with
   [Meross Local Pairer](https://github.com/mazkagaz/meross-local-pairer).
3. In HACS: **Integrations → ⋮ → Custom repositories**, add
   `https://github.com/mazkagaz/meross-local-cloud` with category **Integration**.
4. Download the integration and restart Home Assistant.
5. **Settings → Devices & services → Add integration → Meross Local Cloud**,
   then enter:
   - broker address: host or IP (pre-filled when the broker is discovered);
   - HTTPS: `2004`, MQTT: `2001`;
   - the add-on's **local login** (a username is enough, it does not have to be
     an email address).

Do not use official Meross cloud credentials: the integration only contacts the
local broker. Broker **1.2.1** and TLS are required.

## What the fork brings

- a backend fully driven by the broker's device profiles, without `meross_iot`;
- a signed profile catalog, a central scheduler and per-device availability;
- `number` entities for open/close durations, a Position slider, calibration
  buttons and a calibration status sensor;
- switches and lights show their real state right after startup (no more
  `off`/`unknown` while the device is already on);
- repairs for missing, unbound or profile-less devices.

The detailed procedure, entities and troubleshooting are in the
[README](https://github.com/mazkagaz/meross-local-cloud#readme).

## License

MIT. Unofficial fork of
[albertogeniola/meross-homeassistant](https://github.com/albertogeniola/meross-homeassistant);
attribution kept in `LICENSE`, `NOTICE` and `MODIFICATIONS.md`.
