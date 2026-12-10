**English** · [Français](MIGRATION-5.0.fr.md)

# Migrating to 5.0 — M1 draft

**Status: design draft. Do not publish before the M1 release.**
**Scope: integration 5.0, broker 2.0, engine 3.0, profile schema 4.**

## What changes

- the engine moves to **3.0.0** and introduces profile schema **4**;
- the catalog keeps `schema_version: 2`;
- integration **5.0.0** compiles schema 3 and 4 profiles;
- broker **2.0.0** serves schema 3 and 4 profiles;
- **M1 activates no production schema 4 profile**: existing entities do not
  change.

## Compatibility

| Integration | Broker | Result |
| --- | --- | --- |
| 5.0 | 2.0 | recommended pair; schema 3 + 4 |
| 5.0 | 1.11 | legacy; schema 3 |
| 4.1.x | 2.0 | schema 4 skipped; schema 3 continues |
| 4.1.x | 1.11 | current behavior |

A schema 4 profile carries `requires_engine: ">=3.0"`. A 4.1.x integration
skips it and continues with schema 3 profiles.

## Recommended order

1. take a full Home Assistant backup;
2. update the integration to 5.0.0;
3. update the broker to 2.0.0;
4. check entities and diagnostics;
5. wait for M2 pilot releases before enabling schema 4 profiles.

In M1, no entity should disappear, be renamed or change its `unique_id`.

## Rollback

- **M1**: reinstall integration 4.1.x and/or broker 1.11; no schema 4 entity is
  active, so nothing is lost.
- **M2/M3**: return to a schema 3 fallback profile; schema 4 entities become
  unavailable and are not deleted automatically.
- The key and `unique_id` remain reserved.

## Troubleshooting

- An “engine 3.0” notification on a 4.1.x integration is expected.
- A schema 4 profile skipped by an older integration is normal.
- An empty ability or a failed describe creates a “capabilities not read”
  repair; use **Retry**, then diagnostics.
- Exceptions are signed profile data: do not edit them in the HA UI. For a
  test, use a profile override through Tuning.
- Diagnostics expose abilities, exceptions, modules, capabilities and
  coverage.

## References

- [Broker release compatibility](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/specs/RELEASE-COMPATIBILITY.md)
- [Profile schema 4](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/specs/PROFILE-SCHEMA-4.md)
- [ADR-0004](design/ADR-0004-schema4-consumer.md)
