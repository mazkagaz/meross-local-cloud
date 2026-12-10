[English](MIGRATION-5.0.md) · **Français**

# Migration vers la 5.0 — brouillon M1

**Statut : brouillon de conception. Ne pas publier avant la release M1.**
**Portée : intégration 5.0, broker 2.0, moteur 3.0, schéma de profil 4.**

## Ce qui change

- le moteur passe en **3.0.0** et introduit le schéma de profil **4** ;
- le catalogue reste en `schema_version: 2` ;
- l’intégration **5.0.0** compile les profils schéma 3 et 4 ;
- le broker **2.0.0** sert les profils schéma 3 et 4 ;
- **M1 n’active aucun profil de production en schéma 4** : les entités
  existantes ne changent pas.

## Compatibilité

| Intégration | Broker | Résultat |
| --- | --- | --- |
| 5.0 | 2.0 | paire recommandée ; schéma 3 + 4 |
| 5.0 | 1.11 | legacy ; schéma 3 |
| 4.1.x | 2.0 | schéma 4 sauté ; schéma 3 continue |
| 4.1.x | 1.11 | comportement actuel |

Un profil schéma 4 porte `requires_engine: ">=3.0"`. Une intégration 4.1.x le
saute et continue avec les profils schéma 3.

## Ordre recommandé

1. sauvegarde complète Home Assistant ;
2. mise à jour de l’intégration en 5.0.0 ;
3. mise à jour du broker en 2.0.0 ;
4. vérifier les entités et les diagnostics ;
5. attendre les releases pilotes M2 avant d’activer des profils schéma 4.

En M1, aucune entité ne doit disparaître, changer de nom ou de `unique_id`.

## Retour arrière

- **M1** : réinstaller l’intégration 4.1.x et/ou le broker 1.11 ; aucune
  entité schéma 4 n’est active, donc aucune perte.
- **M2/M3** : revenir à un profil schéma 3 de repli ; les entités schéma 4
  deviennent indisponibles, elles ne sont pas supprimées automatiquement.
- La clé et le `unique_id` restent réservés.

## Dépannage

- Une notification « moteur 3.0 » sur une intégration 4.1.x est attendue.
- Un profil schéma 4 ignoré par une ancienne intégration est normal.
- Une ability vide ou un describe échoué produit une réparation
  « capacités non lues » ; utiliser **Réessayer** puis les diagnostics.
- Les exceptions sont des données signées de profil : ne pas les éditer dans
  l’UI HA. Pour un test, utiliser une surcharge de profil via Tuning.
- Les diagnostics exposent abilities, exceptions, modules, capabilities et
  couverture.

## Références

- [Compatibilité de release broker](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/specs/RELEASE-COMPATIBILITY.md)
- [Schéma de profil 4](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/specs/PROFILE-SCHEMA-4.md)
- [ADR-0004](design/ADR-0004-schema4-consumer.md)
