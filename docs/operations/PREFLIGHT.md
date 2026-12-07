# Contrôles avant push

Le cloud dépend des profils broker et doit rester aligné sur un commit broker
précis. Le preflight vérifie cet alignement avant le push, au lieu d’attendre
la CI.

## Installation, une fois par clone

```bash
python3 tools/install_hooks.py
```

Le hook `pre-push` exécute `tools/preflight.py`.

## Ce que le preflight vérifie

- hashes de traduction des pages README/info ;
- égalité octet pour octet entre les fixtures cloud et les profils broker ;
- présence des profils courants dans le commit broker épinglé par les
  workflows.

## Fixtures ou pin désynchronisés

Après une modification de profil broker :

```bash
python3 tools/preflight.py --sync-fixtures
```

Puis mettre à jour le pin dans `.github/workflows/ci.yaml` et
`.github/workflows/release.yaml` avec le commit broker final. Le preflight
échoue tant que les fixtures ou le pin ne correspondent pas.

## Documentation

Après la régénération des résumés de support depuis le broker :

```bash
python3 tools/preflight.py --fix-docs
```

Le preflight réécrit `docs/translations.json`, à committer avec les pages
générées.

## Raccourcis

```bash
python3 tools/preflight.py                 # vérification complète
python3 tools/preflight.py --sync-fixtures # copier les profils broker
python3 tools/preflight.py --fix-docs      # rafraîchir les hashes de traduction
```
