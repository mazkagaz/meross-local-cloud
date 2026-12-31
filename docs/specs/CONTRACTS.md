# Contrats broker

L’intégration consomme les contrats API versionnés du dépôt broker.

- Version : **1**.
- Objets : `signIn`, `devList`, `profiles/rev`, `profiles`, `profiles/pubkey`,
  `rollerShutterConfig`.
- Copie locale : `tests/contracts/*.json` et `tests/contracts/fixtures/*.json`.
- Test de dérive : `tests/test_contracts.py` compare les fichiers au checkout
  broker épinglé dans la CI.

Référence normative :
[broker/docs/specs/API-CONTRACTS.md](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/specs/API-CONTRACTS.md).

## Schéma 4

- Le contrat API reste en version **1**.
- Le catalogue reste en `schema_version: 2` ; les profils schéma 4 sont
  additifs et portent `requires_engine: ">=3.0"`.
- Le manifeste moteur expose modules et capabilities ; leurs entrées
  portent un `contract_hash`. Le catalogue, manifeste inclus, est signé
  Ed25519. Le paramètre optionnel `coverage_hash` n’est pas renseigné par le
  builder du runtime broker actuel ; les champs additifs reçus et recopiés ne
  sont pas pour autant validés. La signature prouve l’intégrité du payload
  signé, pas la couverture sémantique. Le calcul et la vérification de couverture
  restent la cible du chantier C (A4/S4-7) ;
- Une intégration 4.1.x saute les profils schéma 4 et continue avec le
  schéma 3.
- Aucun endpoint nouveau n’est requis en M1.
- Les fixtures de contrat doivent rester identiques dans les deux dépôts.

## Règle de changement

Tout changement cassant exige une nouvelle version de contrat et une release
coordonnée des deux dépôts. Les ajouts compatibles restent optionnels.

## Critère d’acceptation

- INT-CONTRACT-001 : schémas et fixtures identiques, validation des réponses
  simulées.
