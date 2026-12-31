# Matrice de traçabilité — intégration

Exigences → spécification → décision → code → tests.

| ID | Exigence | Spécification | ADR | Code | Tests unitaires / intégration | Fonctionnel / manuel |
|---|---|---|---|---|---|---|
| INT-AUTH-001 | Login HTTPS, token, réauthentification | BACKEND-PROFILE | ADR-0003 | `__init__.py`, `broker_http.py`, `config_flow.py` | `test_d5_auth.py`, `test_broker_http.py`, `test_coordinator_discovery.py`, `test_config_flow.py` | F1 |
| INT-CAT-001 | Catalogue signé, révision, reload | BACKEND-PROFILE | ADR-0001 | `broker_adapter.py`, `broker_profiles.py` | `test_broker_profiles_adapter.py` | F6 |
| INT-MATCH-001 | Matching type/MAC/abilities/ambiguïtés | BACKEND-PROFILE | ADR-0001 | `profiles/match.py`, `profiles/registry.py` | `test_profile_match.py`, `test_profile_registry.py` | F3 |
| INT-RUNTIME-001 | Chemins, échelles, dispatch, erreurs | BACKEND-PROFILE | ADR-0001 | `profiles/paths.py`, `profiles/compiler.py`, `profiles/runtime.py` | `test_profile_paths.py`, `test_profile_compiler.py`, `test_profile_runtime.py`, `test_profile_engine_purity.py` | F3, F7 |
| INT-RUNTIME-002 | Canaux dynamiques et sélection par clé | BACKEND-PROFILE | ADR-0001 | `profiles/compiler.py`, `profiles/runtime.py`, `broker_adapter.py` | `test_profile_compiler.py`, `test_profile_runtime.py`, `test_profile_parity.py`, `test_broker_adapter_availability.py` | F3 |
| INT-RUNTIME-003 | Mapping booléen (`on_values`), State objet/liste, quirk garage | BACKEND-PROFILE | ADR-0001 | `profiles/compiler.py`, `profiles/runtime.py`, `profile_entities.py` | `test_profile_compiler.py`, `test_profile_runtime.py`, `test_profile_parity.py`, `test_profile_entities.py` | F3 |
| INT-SCHED-001 | Batching, lazy refresh, ACK unique, backoff | BACKEND-PROFILE | ADR-0003 | `scheduler.py`, `broker_transport.py` | `test_scheduler.py`, `test_broker_d1.py` | F4, F5 |
| INT-ENT-001 | Mapping des plateformes et commandes | ENTITIES-IDENTITY | ADR-0001 | `profile_entities.py` | `test_profile_entities.py`, `test_profile_parity.py` | F3 |
| INT-ENT-002 | Couleur dépendante de la luminosité (`$brightness`) | BACKEND-PROFILE | ADR-0001 | `profile_entities.py`, `profiles/paths.py`, `profiles/compiler.py` | `test_profile_entities.py`, `test_profile_compiler.py`, `test_profile_paths.py`, `functional/test_simulated_families_functional.py` | validation MSL610 |
| INT-ID-001 | IDs historiques et migration bêta | ENTITIES-IDENTITY | ADR-0002 | `common.py`, `profile_entities.py`, `__init__.py` | `test_d5_invariants.py`, `test_d5_migration.py`, `test_profile_entities.py` | F2, validation 3.0 |
| INT-STATE-001 | Persistance générique des valeurs brutes du runtime | BACKEND-PROFILE | ADR-0003 | `runtime_store.py`, `broker_adapter.py` | `test_runtime_store.py`, `test_broker_adapter_availability.py` | F2 |
| INT-AVAIL-001 | devList, Online, transport, rafale de reconnexion | ENTITIES-IDENTITY | ADR-0003 | `broker_adapter.py`, `broker_transport.py` | `test_broker_adapter_availability.py`, `test_broker_reconnect.py`, `test_d5_hardening_functional.py` | F2, F7 |
| INT-REPAIR-001 | Absence 48 h, Unbind, sans profil | CONFIG-REPAIRS | ADR-0003 | `missing_devices.py`, `repairs.py`, `broker_adapter.py` | `test_missing_devices.py`, `test_repairs.py`, `test_d5_hardening_functional.py` | F7 |
| INT-CFG-001 | Config flow, options, reload | CONFIG-REPAIRS | — | `config_flow.py`, `__init__.py` | `test_config_flow.py` | F1 |
| INT-DIAG-001 | Diagnostics expurgés et résumé profils | SECURITY-DIAGNOSTICS | — | `diagnostics.py` | `test_diagnostics.py` | F1 |
| INT-SEC-001 | TLS, redaction, secrets | SECURITY-DIAGNOSTICS | — | `tls.py`, `log_redaction.py`, `broker_http.py` | `test_setup_tls.py`, `test_tls.py`, `test_log_redaction.py` | F7 |
| INT-CONTRACT-001 | Contrats broker sans dérive | CONTRACTS | — | `broker_devices.py`, `broker_profiles.py`, `broker_config.py` | `test_contracts.py` | F6 |
| INT-FUNC-001 | Familles réelles sur bus MQTT | BACKEND-PROFILE | ADR-0001 | profils + adapter | `tests/functional/*` | F3, F4, F5 |
| INT-REL-001 | Bêta et rollback | D5-VALIDATION | ADR-0001 | métadonnées, docs | `test_d5_invariants.py` | manuel |
| INT-S4-001 | Compilation schéma 3/4, identités stables | BACKEND-PROFILE | ADR-0004 | `profiles/compiler.py`, `profiles/registry.py` | `test_profile_registry.py`, `test_profile_compiler.py` | F6 |
| INT-S4-002 | Garde `requires_engine` et skip ancien moteur | BACKEND-PROFILE | ADR-0004 | `profiles/registry.py` | `test_profile_registry.py`, `test_broker_profiles_adapter.py` | F6 |
| INT-S4-003 | Compatibilité broker 1.11/2.0 et intégration 5.0 | CONTRACTS | ADR-0004 | `broker_profiles.py`, docs | `test_contracts.py`, `test_broker_profiles_adapter.py` | F6, F8 |
| INT-S4-004 | Diagnostics abilities/exceptions ; couverture sémantique non livrée (chantier C) | SECURITY-DIAGNOSTICS | ADR-0004 | `diagnostics.py`, `broker_adapter.py` | `test_diagnostics.py` | F1 |
| INT-S4-005 | Repairs abilities (**propositions D8 non livrées, hors B3**) et dépréciation | CONFIG-REPAIRS | ADR-0004 | `repairs.py`, `missing_devices.py` | `test_repairs.py` | F7 |

Note D1 : pour `INT-S4-004`, les colonnes code/tests et F1 couvrent uniquement
les diagnostics livrés. Ils ne prouvent ni `coverage_hash` ni la couverture
sémantique. Le chantier C (A4/S4-7) reste ouvert : les gates locaux sur
rapport fourni existent, mais aucun gate C n’est branché sur un rapport
réel en CI ou en preflight.

Note D8 : pour `INT-S4-005`, le volet repairs abilities n’est pas couvert par
les colonnes code/tests actuelles et devra être spécifié et testé dans un
chantier séparé. La partie dépréciation et les autres lignes sont inchangées
par D10.

## Profile telemetry

The canonical matrix is maintained in the broker repository:
[PROFILE-TELEMETRY-MATRIX](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/testing/PROFILE-TELEMETRY-MATRIX.md).

| ID | Requirement | Code | Tests |
|---|---|---|---|
| INT-PROF-002 | `content` controls polling policy | `profiles/compiler.py`, `scheduler.py` | `test_profile_compiler.py`, `test_scheduler.py` |
| INT-CLK-001 | Observe device clock without active sync | `clock_diagnostics.py`, `broker_transport.py`, `diagnostics.py` | `test_clock_diagnostics.py`, `test_diagnostics.py`, `test_scheduler_ack_functional.py` |
| INT-ENERGY-001 | Generic energy accumulation | `profiles/models.py`, `profiles/runtime.py` | `test_profile_runtime.py`, `test_energy_functional.py` |
| INT-PERSIST-002 | Energy persistence and removal purge | `runtime_store.py`, `broker_adapter.py`, `repairs.py` | `test_runtime_store.py`, `test_broker_adapter_availability.py`, `test_repairs.py` |
| INT-PROF-003 | MSS310/MSS305 profile parity and functional coverage | profiles and fixtures | `test_profile_compiler.py`, `test_profile_parity.py`, `test_mqtt_bus_functional.py` |

## Couverture fonctionnelle

| Scénario | Tests |
|---|---|
| F2 identité/disponibilité | `functional/test_d5_cutover_functional.py` |
| F3 MRS100 | `functional/test_mrs100_functional.py` |
| F3 MSS110, MSS310, MSP425, hub MS100/130/MTS100/MS200/MS400/GS559, garage, MST100, EM06, MTS200/300/MTS9, MS600, MAP100, MSXH0, HP110, lumière/MSL610, diffuseur | `functional/test_mqtt_bus_functional.py`, `functional/test_simulated_families_functional.py` |
| F4/F5 scheduler et ACK | `functional/test_scheduler_ack_functional.py` |
| F7 hardening et réparations | `functional/test_d5_hardening_functional.py` |

## Couverture non automatisée

| Élément | Validation |
|---|---|
| Familles réelles (MRS100 de référence, autres familles via testeurs bénévoles) | checklist `D5-VALIDATION.md` + issues GitHub |
| Automatisations historiques | vérification manuelle après installation |
| Rollback HACS vers 2.4.6 | procédure manuelle |
| Familles non couvertes par le catalogue | réparation « appareil sans profil » |
