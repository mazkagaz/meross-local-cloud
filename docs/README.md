# Documentation de l’intégration

## Organisation

- `architecture/` — vue des composants, flux et invariants.
- `specs/` — comportements normatifs : backend profils, entités, réparations,
  contrats, sécurité.
- `design/` — décisions d’architecture (ADR) et bilan de conception D5.
- `testing/` — stratégie, validation manuelle et matrice de traçabilité.
- `operations/` — branches, versions, publication et retour arrière.

## Index

### Architecture

- [Vue d’ensemble](architecture/OVERVIEW.md)

### Spécifications

- [Backend profils](specs/BACKEND-PROFILE.md)
- [Entités et identité](specs/ENTITIES-IDENTITY.md)
- [Configuration et réparations](specs/CONFIG-REPAIRS.md)
- [Sécurité et diagnostics](specs/SECURITY-DIAGNOSTICS.md)
- [Contrats broker](specs/CONTRACTS.md)
- [Schéma 4 — référence canonique broker](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/specs/PROFILE-SCHEMA-4.md)

### Conception

- [Décisions D5 et ADR](design/D5-DECISIONS.md)
- [Profils, télémétrie, horloge et énergie](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/design/PROFILE-TELEMETRY.md)
- [ADR-0001 — Backend profils obligatoire](design/ADR-0001-profile-only.md)
- [ADR-0002 — Identité historique](design/ADR-0002-historical-identity.md)
- [ADR-0003 — Transport et disponibilité](design/ADR-0003-transport-availability.md)
- [ADR-0004 — Intégration 5.0 et schéma 4](design/ADR-0004-schema4-consumer.md)

### Tests

- [Stratégie de test](testing/STRATEGY.md)
- [Test E2E Docker (HA Container + broker autonome)](testing/DOCKER-E2E.md)
- [Matrice de traçabilité](testing/TRACEABILITY.md)
- [Validation D5 — 4.0.9](testing/D5-VALIDATION.md)

### Exploitation

- [Branches, versions et publication](operations/RELEASING.md)
- [Contrôles avant push](operations/PREFLIGHT.md)

### Migration

- [Migration vers la 4.0.0 — changement de domaine](MIGRATION-4.0.fr.md)
- [Migration vers la 5.0 — brouillon M1](MIGRATION-5.0.fr.md) · [English](MIGRATION-5.0.md)

### Traductions

- [Politique de traduction](TRANSLATIONS.md)
- [Glossaire français / anglais](TRANSLATION-GLOSSARY.md)

Les documents techniques restent en français pour l’instant ; les pages
d’entrée (`README`, `info`) sont publiées en anglais avec une version
française en `*.fr.md`.
