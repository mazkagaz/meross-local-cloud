# Meross Local Cloud — Roadmap

**Last verified:** 2026-12-03
**Current version:** 4.0.9

## Déjà livré

Cette section est une synthèse. L’historique exhaustif reste dans le changelog et les releases GitHub.

- C1 à C5 : réauthentification, découverte mDNS, CA/HTTPS et flux de configuration ;
- backend profils obligatoire D0 à D5 ;
- migration hors de `meross_iot` et runtime piloté par le catalogue broker ;
- entités natives, scheduler et rechargement ciblé ;
- support MRS100, dont rétroéclairage, cible et mouvement ;
- support MSS110 validé sur firmware réel ;
- compatibilité broker, pairer et HACS ;
- releases jusqu’à **4.0.9**.

Voir [le changelog](../CHANGELOG.md) et les [releases](https://github.com/mazkagaz/meross-local-cloud/releases).

Status values: `done`, `in-progress`, `planned`, `blocked`, `deferred`.

| Phase | Status | Scope | Validation / notes |
|---|---|---|---|
| D0–D4 — Profile backend | done | Broker profiles, device layer, scheduler, entities, config flow | Shipped in 4.x |
| D5 — Mandatory profile backend | done | Remove `meross_iot`, profile-only runtime, golden parity | Shipped in 4.0.9 |
| D5 hardware validation | in-progress | MRS100 reference, MSS110 and MSL610 validated, other families need testers | `docs/testing/D5-VALIDATION.md` is the checklist |
| HA 2026.11 validation | planned | Validate against the current Home Assistant release/harness | Not yet marked supported in README |
| MSS305 support | planned | Add profile/entities after the broker warm-up capture is validated | Depends on broker capture |
| MSS310 measurements | in-progress | Confirm power/voltage/current and energy behaviour with testers | Issue #45 |
| F-Droid / distribution | deferred | Pairer is handled in its own repository | Not applicable here |
| Test suite review | done | Complete audit of unit, functional, E2E and CI gates | [Report](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/testing/TEST-REVIEW.md) |

## Test review actions

| ID | Priority | Status | Scope | Validation / notes |
|---|---|---|---|---|
| T-C1 | P0 | done | Strengthen the feature-test gate | Module-to-test table enforced for integration code; path-only test-file check removed |
| T-C2 | P0 | done | Refresh `D5-VALIDATION.md` and the hardware validation matrix | Checklist refreshed for 4.0.9 / broker 1.8.1; MSS110 and MSL610 are validated |
| T-C3 | P1 | planned | Review the entity-platform coverage exclusions | `.coveragerc` omits cover/light/switch/sensor/etc. |
| T-C4 | P1 | planned | Add MSS305 tests when support lands | Issue #52 |
| T-C5 | P1 | planned | Validate MSS310 on real hardware | Issue #45 |
| T-C6 | P1 | planned | Run tests after merge on `main`, or add a merge queue | Tests currently run on PRs only |

## Rules

- Every pull request that changes behaviour must update this file.
- A pull request with no roadmap impact must contain the exact line `Roadmap: none` in its description.
- Release versions and tags are authoritative; this file describes intent and status.
- Do not mark a phase `done` without a linked validation test or PR.
