# ADR-0004 — Intégration 5.0 et schéma 4

## Statut

Accepté pour la conception — intégration 5.0, moteur 3.0.

## Contexte

Le broker introduit le schéma 4 : modules d’entités, capabilities partagées,
exceptions signées et quirks module-scoped. L’intégration doit compiler les
profils schéma 3 et 4, conserver les identités Home Assistant et fonctionner
avec un broker 1.11 en legacy comme avec un broker 2.0.

Décisions broker :

- [ADR 003](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/architecture/ADR-003-capability-modules.md)
- [ADR 004](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/architecture/ADR-004-schema4-compatibility.md)

## Décision

- L’intégration embarque le moteur 3.0 et compile :
  - le schéma 3 via le chemin legacy figé ;
  - le schéma 4 via les modules et capabilities.
- Le catalogue reste en `schema_version: 2` ; le schéma 4 est un schéma de
  profil.
- Tout profil schéma 4 porte `requires_engine: ">=3.0"` ; l’intégration refuse
  un profil schéma 4 sans cette garde.
- Le profil possède l’identité (`key`, `platform`, `channel`,
  `legacy_classifiers`) ; le module possède le comportement ; la capability
  fournit les champs et commandes.
- Le compilateur assemble un `EntityPlan`, puis l’`EntitySpec` existant.
- Les `unique_id` ne changent pas.
- L’intégration 5.0 accepte :
  - broker 1.11 en schéma 3 ;
  - broker 2.0 en schéma 3 et 4.
- L’intégration 4.1.x saute les profils schéma 4 et continue avec le schéma 3.
- Les diagnostics exposent abilities, exceptions, modules, capabilities et
  couverture.
- M1 n’active aucun profil de production en schéma 4.

## Conséquences

- le compilateur doit garder deux chemins, avec primitives partagées ;
- les tests de compatibilité ancien/nouveau sont bloquants ;
- les goldens entités/commandes/`unique_id` sont obligatoires ;
- un downgrade M1 ne perd aucune entité ;
- un downgrade M2/M3 revient à un profil schéma 3 de repli ;
- aucune suppression automatique d’entité ;
- les pins de release pointent vers des commits broker.

## Alternatives rejetées

- **Attendre un broker 2.0 obligatoire** : casse les installations 4.1.x.
- **Compiler le schéma 4 sans garde** : un ancien moteur crée des entités sans
  comportement.
- **Changer le schéma du catalogue** : les anciennes intégrations rejettent
  tout le catalogue.
- **Supprimer les entités au downgrade** : perte d’historique et d’identité.

## Références

- [Backend profils](../specs/BACKEND-PROFILE.md)
- [Entités et identité](../specs/ENTITIES-IDENTITY.md)
- [Contrats broker](../specs/CONTRACTS.md)
- [Publication](../operations/RELEASING.md)
