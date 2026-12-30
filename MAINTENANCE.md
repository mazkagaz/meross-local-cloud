# Maintenance — Meross Local Cloud

Dernière revue : **2026-12-05**

## Politique de support

- **PR** : la CI teste la version de Home Assistant épinglée dans
  `tests/requirements_test.txt`.
- **Compatibilité** : un workflow planifié teste chaque semaine la dernière
  version de Home Assistant supportée par le dernier
  `pytest-homeassistant` stable.
- **Minimum déclaré** : Home Assistant `2025.6`. Cette version minimale doit
  être couverte par un job dédié lors de la phase 1 de maintenance ; jusque-là,
  elle n’est pas une garantie testée.
- **Intégration broker** : la CI vérifie les contrats contre un commit broker
  épinglé. Le pin doit être mis à jour à chaque release broker.

## Rythme

| Fréquence | Action |
|---|---|
| Chaque PR | tests unitaires, fonctionnels, HACS, Hassfest, traductions, couverture ≥ 85 % |
| Hebdomadaire | compatibilité dernière HA stable + audit de sécurité runtime |
| Mensuel | revue des PR Dependabot, versions mineures et correctifs ; vérifier que pytest et paho-mqtt restent fournis par le harness HA |
| Trimestriel | revue HA/Python, matrice de support, dépendances EOL |
| Annuel | revue d’architecture et de sécurité plus profonde |

## Automatisations

- `Dependabot` : dépendances Python de test et GitHub Actions, PR groupées.
- `maintenance.yaml` : compatibilité avec la dernière HA supportée et audit `pip-audit` de la dépendance runtime.
- `docs/operations/RELEASING.md` : procédure de release.

## Checklist de release

- [ ] La CI de la branche est verte.
- [ ] Le gate pré-tag `pretag.yaml` est vert sur le SHA exact à taguer (dispatch `workflow_dispatch` avec `version` + `sha`), et aucun commit ne s'est intercalé sur `main` avant le `git tag`.
- [ ] Le manifest et le tag vont porter la même version.
- [ ] `CHANGELOG.md` contient l’entrée de version.
- [ ] La section de changelog et le corps de release sont en anglais.
- [ ] Le README EN/FR et `docs/translations.json` sont à jour.
- [ ] Les pins broker/intégration sont cohérents avec les versions publiées.
- [ ] Les images broker et le tag d’intégration sont testés.
- [ ] Aucun bump de version n’est poussé avant le commit final de release.
- [ ] Le commentaire d’issue ou de release décrit cause, correctif et version.

## Règles de conception

- Toute nouvelle famille d’appareil doit avoir un test unitaire ou golden frame
  et, si possible, un test fonctionnel sur le bus simulé.
- Tout correctif de compatibilité HA doit être couvert par un test ou par le
  workflow de compatibilité planifié.
- Les changements risqués passent par un flag ou un mode progressif.
- Les dépendances restent épinglées ; les montées majeures sont des PR dédiées.
- Un audit ponctuel ne remplace pas un gate CI : chaque constat doit devenir un
  test, un contrôle ou une checklist.

## Incidents connus

### 2026-12-21 — Échec du job hebdo « Latest supported Home Assistant »

- **Run** : [50801043764](https://github.com/mazkagaz/meross-local-cloud/actions/runs/50801043764)
  (schedule, commit 684d92f) — 1008 erreurs au setup, exit 1.
- **Cause** : incompatibilité upstream dans le harness de test, sans lien avec le code
  de l’intégration. `pip install --upgrade pytest-homeassistant` a tiré
  pytest-homeassistant 2026.12.3 → homeassistant 2026.12.3 → habluetooth 10.0.1
  (publié le 21/12). habluetooth 10 a renommé `habluetooth.util.recover_adapter` en
  `recover_adapter_with_result`, mais le fixture `mock_bluetooth_adapters` de
  pytest-homeassistant 2026.12.3 patche encore l’ancien nom
  (`pytest_homeassistant/plugins.py:2258`) → `AttributeError` au setup de chaque test.
- **Impact** : aucun sur la CI des PR (pin `pytest-homeassistant==2026.12.2` inchangé,
  CI verte). Job `pip-audit` passé. Aucune PR de pin ouverte (étapes skippées).
- **Correctif upstream** : déjà mergé sur home-assistant/core dev
  ([PR #199287](https://github.com/home-assistant/core/pull/199287), 21/12) ;
  en attente de publication sur PyPI. Le run du 28/12 échouera encore si aucune
  release n’est publiée d’ici là ; il passera ensuite sans action de notre part.
