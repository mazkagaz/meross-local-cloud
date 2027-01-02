# Meross Local Cloud — Roadmap

**Last verified:** 2027-01-02
**Current published release:** 5.5.2
**Development line (`main`):** 5.5.2

## Déjà livré

Cette section est une synthèse. L’historique exhaustif reste dans le changelog et les releases GitHub.

- C1 à C5 : réauthentification, découverte mDNS, CA/HTTPS et flux de configuration ;
- backend profils obligatoire D0 à D5 ;
- migration hors de `meross_iot` et runtime piloté par le catalogue broker ;
- entités natives, scheduler et rechargement ciblé ;
- support MRS100, dont rétroéclairage, cible et mouvement ;
- support MSS110 validé sur firmware réel ;
- compatibilité broker, pairer et HACS ;
- alignement de compatibilité et du pin CI sur le broker **2.1.0** ;
- validation du harness Home Assistant 2026.12 (`pytest-homeassistant`) ;
- MSS305 validé matériellement (firmware 8.3.15, broker 1.9.2) ;
- releases jusqu’à **5.1.0** ; socle M1 (schéma 4, engine 3.0) livré sans activation production ;
- pilote M2 livré en 5.1.0 : moteur 3.1, énergie MSS et profils MSS110/MSS305/MSS310 en schéma 4, avec repli schéma 3.

Voir [le changelog](../CHANGELOG.md) et les [releases](https://github.com/mazkagaz/meross-local-cloud/releases).

Status values: `done`, `in-progress`, `planned`, `blocked`, `deferred`.

| Phase | Status | Scope | Validation / notes |
|---|---|---|---|
| D0–D4 — Profile backend | done | Broker profiles, device layer, scheduler, entities, config flow | Shipped in 4.x |
| D5 — Mandatory profile backend | done | Remove `meross_iot`, profile-only runtime, golden parity | Shipped in 4.0.9 |
| D5 hardware validation | in-progress | MRS100 reference, MSS110, MSL610 and MSS305 validated, other families need testers | `docs/testing/D5-VALIDATION.md` is the checklist |
| HA 2026.12 validation | done | Validate against the current Home Assistant release/harness | `pytest-homeassistant 2026.12.0` / HA 2026.12.0; 649 tests passed, coverage 87.80 % |
| MSS305 support | done | Profile/entities, polling and derived energy | Validated on real hardware 2026-12-04, firmware 8.3.15, broker 1.9.2; issue #52 closed |
| MSS310 measurements | in-progress | Polling, derived energy and hardware validation | Issue #45; implementation tracked by PT-I1…PT-I4 |
| F-Droid / distribution | deferred | Pairer is handled in its own repository | Not applicable here |
| Test suite review | done | Complete audit of unit, functional, E2E and CI gates | [Report](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/testing/TEST-REVIEW.md) |
| Profile telemetry | in-progress | Content policy, clock diagnostics, generic energy | [Architecture](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/design/PROFILE-TELEMETRY.md); tracked by PT-I1…PT-I4 |
| BM-5 — Modules volets et garage | done | Modules `meross.cover` et `meross.garage` livrés et dormants ; lumière retirée de BM-5 | Aucun profil de production activé ; tests unitaires et fonctionnels ; activation reportée à C-S4-4 |
| Session token re-auth UX | done | Surface broker token expiry, alert 2 months before expiry, and provide a renewal flow to avoid unexpected re-auth | [issue #319](https://github.com/mazkagaz/meross-local-broker/issues/319) |

## Schema 4 — consommation et compatibilité

Canonical broker decisions: [ADR 003](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/architecture/ADR-003-capability-modules.md),
[ADR 004](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/architecture/ADR-004-schema4-compatibility.md) and
[RELEASE-COMPATIBILITY](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/specs/RELEASE-COMPATIBILITY.md).

| ID | Priority | Status | Scope | Validation / notes |
| --- | --- | --- | --- | --- |
| C-S4-0 | P1 | done | ADR-0004, docs consommateur et fixtures unique_id | Livré avant/avec 5.0.0 |
| C-S4-1 | P0 | done | Moteur 3.0, compilation schéma 3/4, intégration 5.0 | M1 livré en 5.0.0 : capabilities, compilateur pilote, engine 3.0 et manifeste ; aucune activation production |
| C-S4-2 | P0 | in-progress | Matrice ancien/nouveau broker, pins, identités | Pins alignés (ci.yaml/release.yaml via broker_contracts_pin.py) ; identités couvertes par les tests de parité schéma 3/4 (MSS et familles M3) et le vérificateur unique_id ; automatisation de la matrice intégration × broker reste à faire (spike de faisabilité dédié) |
| C-S4-3 | P1 | in-progress | Diagnostics exceptions, abilities et couverture | Export diagnostics des abilities/exceptions compilées par appareil livré (A2-lite) ; split brut/effectif livré (A2-full) : champ `CompiledProfile.effective_abilities` + `abilities_unknown`, contexte module runtime aligné sur l'effectif, export diagnostics additif ; exposition des modules, quirks et capabilities compilés livrée, y compris les entités de sous-appareils (hub), avec fixtures de test des cinq familles M3 (light, cover, garage, thermostat, hub) portant des exceptions ; observabilité describe additive livrée (B1) : objet `describe` par appareil avec `abilities_ok/empty/failed`, source, attempts, latency_ms et catégorie d’erreur stable, y compris failed/non matché, reset au probe et cleanup stop/forget/unbind, dernière valeur conservée au reconnect sans nouveau describe, matching inchangé ; retry/timing/parallélisme livrés (B2) : 4 appels maximum par appareil (timeouts 15/30/30/30 s), backoff 1/3/9 s avec jitter ±20 %, 4 workers maximum, déduplication par première occurrence d’UUID et appareils hors ligne inclus ; enveloppes pré/post-describe indépendantes de 20 s et budget describe borné, timeout propagé à System.All + System.Ability, rapports avec tentatives de haut niveau et latence backoff inclus, gardes de persistance/pré-publication et état dégradé après commit documentés ; B3 : arbitrages D1–D10 actés le 2026-12-31, sans implémentation dans D10 — décision C (exceptions signées + diagnostics), describe cloud propriétaire du fait runtime de référence et persistance broker distincte avec ses consommateurs matching actuels ; `abilities_partial` non acté sans prédicat mesurable et consommateur, aucun fallback digest/`control` pour le matching ou l’activation, `allow_unknown_abilities` différé ; repairs, namespaces tardifs et recompilation hors B3 ; D6/D7 livrés dans le périmètre O3 amendé : preuve HA end-to-end jusqu’aux entités et diagnostics, visibilité du profil compilé et de `describe` sans interdiction d’activation par exception signée, commentaires D7 sur le brut caller/effectif/unknown et `exception.applied` ; D9 broker livré par [broker #334](https://github.com/mazkagaz/meross-local-broker/pull/334), synchronisation sur le merge cloud `67dfa56` ; export du brut d’un descripteur non matché différé en attente d’un cadrage sécurité, sans lecture de `adapter.descriptors` dans les diagnostics ; D2-A moteur **3.5.0** livré : admission commune du prédicat direct/groupé, `observed_caps` limité aux observes valides/matchés avec `activate` textuel hors namespace ignoré, veto des abilities explicitement ignorées avec erreurs stables pour toute candidate évaluée y compris non gagnante ou dans un module optionnel inactif, grammaire firmware ASCII fail-closed avec erreur stable et `applied: false`, sans changement des early returns ni de `_apply_module_activations()` ; rejet technique des `subdevices[].exceptions` livré en moteur **3.6.0** : présence de la clé rejetée dans les templates v4 avec erreur stable avant `requires`, seul le template fautif ignoré, index builder locaux/racine documentés et politique de création du runtime cloud inchangée ; D2-B records V2 livré en **3.6.0 + `record_version: 2`, sans second bump** : forme et classification stricte legacy/v2/unknown, `applied` firmware-only pour les records émis, `module_validation` structuré, `used_by` omis sur les chemins V2 garantis, détachement JSON-like avec propagation des erreurs de copie ; ACT-03-R2 aligné : module inactif = erreur même pour une entité optionnelle absente, sans activation réelle, filtrage ou nouvel usage production de `activate:` ; restent ouverts D4 durcissement JSON/redaction, l’arbitrage produit `unknown` × `abilities.ignore`, les options/priorités des compositions directes et l’agrégation des erreurs/early returns, ainsi que le chantier C couverture/hash (A4/S4-7), `abilities_partial`, `allow_unknown_abilities`, le fallback digest, `match.abilities.none`, mss210, les specs d’observabilité bornée et les variantes sur capture/preuve |
| C-S4-4 | P1 | done | Pilotes M2 : toggle/onoff + energy, profils MSS | Livré en 5.1.0 ; [plan M2](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/design/M2-PLAN.md) ; MSS110/MSS305/MSS310, parité et repli schéma 3 |
| C-S4-5 | P1 | done | Migration 5.0 et notes de release | [MIGRATION-5.0](MIGRATION-5.0.fr.md) publiée ; notes anglaises et rollback M1 |
| C-S4-6 | P1 | done | Familles M3 : lumière, volet, thermostat, garage et hub | Livré en 5.2.0 : moteur 3.2, MSL610 actif, MRS100 en fixtures, thermostat/garage/hub dormants ; [plan M3](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/design/M3-PLAN.md) |

**Report des documents de version D2-A — 2027-01-02.** Les README, SUPPORT,
`docs/versions.yaml`, CHANGELOG et tables de traduction concernés sont
classifiés `main` ou release publiée avant toute réécriture. Leur alignement
est reporté à la première PR de préparation de release suivant le merge broker
D2-A, et avant tout tag associé. Aucun générateur CI ne détecte cette
obsolescence ; aucune version applicative n’est déduite du seul bump moteur.

### Compatibility gates

- catalogue en `schema_version: 2` ;
- tout profil schéma 4 porte `requires_engine >=3.0` ;
- l’intégration 5.0 compile le schéma 3 ;
- l’intégration 4.1.x saute le schéma 4 ;
- aucun `unique_id` ni entité validée ne change ;
- M1 sans activation production ;
- downgrade sans suppression automatique.

## Test review actions

| ID | Priority | Status | Scope | Validation / notes |
|---|---|---|---|---|
| T-C1 | P0 | done | Strengthen the feature-test gate | Module-to-test table enforced for integration code; path-only test-file check removed |
| T-C2 | P0 | done | Refresh `D5-VALIDATION.md` and the hardware validation matrix | Checklist refreshed for 4.0.9 / broker 1.8.1; MSS110 and MSL610 are validated |
| T-C3 | P1 | done | Review the entity-platform coverage exclusions | Platform exclusions removed; thin setup wrappers covered; total coverage 87.83 % (gate 85 %) |
| T-C4 | P1 | done | Add MSS305 tests when support lands | MSS305 profile, fixture, functional and parity tests added; hardware validated 2026-12-04 |
| T-C5 | P1 | in-progress | Validate MSS310 on real hardware | Profile/energy tests added; hardware validation remains PT-I4 |
| T-C6 | P1 | done | Run tests after merge on `main`, or add a merge queue | Covered by PR checks plus `main` protection (`strict`, admins enforced, no force push); the tested PR merge tree is the landed tree |

## Profile telemetry and MSS3xx

Canonical architecture: [PROFILE-TELEMETRY](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/design/PROFILE-TELEMETRY.md).
Test matrix: [PROFILE-TELEMETRY-MATRIX](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/testing/PROFILE-TELEMETRY-MATRIX.md).

Integration responsibilities:

- consume the broker profile `content` policy; no device-specific code;
- poll `sensor_fast` namespaces periodically;
- track device timestamps and expose clock diagnostics, while the broker performs active sync;
- derive total/day/hour energy from power and persist it by stable device identity;
- keep totals across restart, reload, update and reinstall; purge on device removal from Home Assistant;
- validate MSS310 and MSS305 through generic profile tests.

| ID | Priority | Status | Scope | Validation / notes |
|---|---|---|---|---|
| PT-I1 | P0 | done | Consume profile `content` and polling policy | Compiler maps content to polling; scheduler repeats `sensor_fast` every 5 s; no model-specific branches; unit and functional tests |
| PT-I2 | P0 | done | Clock diagnostics and timestamp tracking | Smoothed drift and usable timestamp exposed; fallback to receipt time; no active sync duplicated |
| PT-I3 | P0 | done | Generic energy accumulator and persistence | Total/day/hour, trapezoidal integration, gap handling; stable device identity snapshot/restore and removal purge |
| PT-I4 | P0 | in-progress | MSS310/MSS305 validation | MSS305 validated 2026-12-04 on firmware 8.3.15; MSS310 hardware validation remains pending |

## Rules

- Every pull request that changes behaviour must update this file.
- A pull request with no roadmap impact must contain the exact line `Roadmap: none` in its description.
- Release versions and tags are authoritative; this file describes intent and status.
- Do not mark a phase `done` without a linked validation test or PR.
