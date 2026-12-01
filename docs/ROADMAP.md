# Meross Local Cloud — Roadmap

**Last verified:** 2026-12-01  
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
| D5 hardware validation | in-progress | MRS100 reference, MSS110 validated, other families need testers | `docs/testing/D5-VALIDATION.md` is the checklist |
| HA 2026.11 validation | planned | Validate against the current Home Assistant release/harness | Not yet marked supported in README |
| MSS305 support | planned | Add profile/entities after the broker warm-up capture is validated | Depends on broker capture |
| MSS310 measurements | in-progress | Confirm power/voltage/current and energy behaviour with testers | Issue #45 |
| F-Droid / distribution | deferred | Pairer is handled in its own repository | Not applicable here |

## Rules

- Every pull request that changes behaviour must update this file.
- A pull request with no roadmap impact must contain the exact line `Roadmap: none` in its description.
- Release versions and tags are authoritative; this file describes intent and status.
- Do not mark a phase `done` without a linked validation test or PR.
