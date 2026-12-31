# Stratégie de test

## Niveaux

| Niveau | Portée | Emplacement |
|---|---|---|
| Unitaire | chemins, matching, compiler, runtime, scheduler, entités | `tests/test_profile_*.py`, `tests/test_broker_*.py` |
| Contrat | schémas et fixtures broker ↔ intégration | `tests/test_contracts.py`, `tests/contracts/` |
| Intégration HA | config flow, coordinator, diagnostics, réparations | `tests/test_*.py` |
| Fonctionnel H2 | bus MQTT en mémoire + simulateurs | `tests/functional/` |
| E2E Docker | HA Container réel + broker autonome, flux de configuration réel | `../meross-local-broker/tests/docker/` |
| Matériel | toutes les familles du catalogue (MRS100 de référence, autres via testeurs) | `docs/testing/D5-VALIDATION.md` |

## Exécution

```bash
make test                 # suite complète
make test-fast            # unitaires + intégration
make test-functional      # scénarios H2
make test-contracts       # contrats
```

La CI exécute les suites rapides, les fonctionnels puis la suite complète, et
publie les rapports JUnit.

Le test E2E Docker se lance manuellement (Docker requis) :
`CLOUD_ROOT=… HA_PYTHON=… bash ../meross-local-broker/tests/docker/run.sh`.
Voir `docs/testing/DOCKER-E2E.md`.

## Schéma 4

- compilation schéma 3 legacy et schéma 4 ;
- garde `requires_engine >=3.0` et skip par un ancien moteur ;
- matrice broker 1.11/2.0 × intégration 5.0/4.1.x ;
- goldens entités/commandes/`unique_id` par appareil ;
- diagnostics abilities/exceptions ; couverture sémantique non livrée,
  chantier C ouvert (A4/S4-7) ;
- dépréciation (inchangée par D10) ;
- repairs `abilities_failed/empty` : propositions hors B3, **non livrées**, à
  spécifier et tester dans un chantier produit séparé (D8) ;
- downgrade M1 sans perte, M2/M3 avec profil schéma 3 de repli.

Référence broker :
[SCHEMA4-COMPATIBILITY](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/testing/SCHEMA4-COMPATIBILITY.md).

## Parité de migration schéma 4

Tout profil v4 qui remplace un profil v3 validé doit passer le test de parité
broker/cloud avant activation production : mêmes entités, commandes,
classifiers et `unique_id`. Voir
[SCHEMA4-MIGRATION-PARITY](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/testing/SCHEMA4-MIGRATION-PARITY.md).

## Règles

- Chaque fonctionnalité couvre le cas standard et au moins un cas dégradé
  (timeout, erreur HTTP, signature invalide, appareil absent, payload malformé).
- Toute évolution de configuration ou de migration est testée.
- Les scénarios fonctionnels portent les IDs `F1`–`F8` lorsqu’ils existent.
- Les tests supprimés avec le legacy sont remplacés par la couverture profil
  équivalente, référencée dans la matrice.
- Le seuil CI est **85 %** de couverture globale ; toutes les plateformes
  d’entités sont incluses dans la mesure, seuls `vendor/` est exclu.

## Hygiène

- Pas de mock du broker HTTP pour les tests de contrat.
- Les tests fonctionnels passent par le bus MQTT et les descriptors réels.
- Les identifiants, tokens et secrets de test ne doivent pas ressembler à des
  secrets de production.
- Les tests doivent rester indépendants de l’ordre d’exécution.


## Tests PR et `main`

Les suites sont exécutées sur les PR, pas une seconde fois sur chaque merge de
`main`. `main` est protégé par `strict`, `enforce_admins`, l’interdiction du
force push et un check requis `CI`. Une PR doit donc être à jour avec `main`
avant fusion ; l’arbre testé par la PR est celui qui atterrit dans `main`.

Cette stratégie ne doit pas être dupliquée tant que :

- toutes les modifications passent par une PR ;
- `strict` et `enforce_admins` restent activés ;
- les fusions ne sont pas regroupées hors PR ;
- le check requis reste l’agrégateur `CI`.

Si ces garanties changent, réévaluer un smoke post-merge ou une merge queue.
