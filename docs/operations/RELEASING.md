# Branches, versions et canal bêta

Checklist de release : [MAINTENANCE.md](../../MAINTENANCE.md).

## Branches

- `main` : **livraisons publiques**. Aucun commit direct ; on y fusionne
  `dev` après validation.
- `dev` : intégration et tests. CI identique à `main`.
- La CI (`Tests`) tourne sur les deux branches et leurs pull requests.

## Versions

Le `manifest.json` doit **toujours** correspondre au tag publié :
le workflow de release refuse un tag dont la version diffère.

| Canal | Version | Tag | Release GitHub |
| ----- | ------- | --- | -------------- |
| stable | `5.0.0` | `v5.0.0` | normale |
| test | `3.0.0-beta.4` | `v3.0.0-beta.4` | **pre-release** |

## Schéma 4 — releases 5.0 / 2.0 / 3.0

Le schéma 4 se livre par étapes, sans big bang :

| Étape | Intégration | Broker | Moteur | Contenu |
| --- | --- | --- | --- | --- |
| M1 socle | 5.0.0 | 2.0.0 | 3.0.0 | schéma, manifestes, outils ; aucune activation production |
| M2 pilote | 5.1.0 | 2.1.0 | 3.0 | toggle/onoff + energy, MSS/MSS310 |
| M3 familles | 5.2.0 | 2.2.0 | 3.x | light, thermostat, hub, cover, garage |
| M4 legacy | 6.0.0 | 3.0.0 | 4.0 | retrait du schéma 3 |

Règles M1 :

- le catalogue reste en `schema_version: 2` ;
- tout profil schéma 4 porte `requires_engine >=3.0` ;
- le broker 2.0 sert les profils schéma 3 et 4 ;
- l’intégration 5.0 compile le schéma 3 ;
- aucune activation de production en schéma 4 ;
- pins croisés sur des commits, pas des branches ;
- CI croisée et parité avant tag ;
- tag intégration 5.0.0, puis broker 2.0.0.

Compatibilité : l’intégration 5.0 accepte un broker 1.11 en schéma 3 ;
l’intégration 4.1.x saute les profils schéma 4. Un downgrade M1 ne perd aucune
entité ; un downgrade M2/M3 revient à un profil schéma 3 de repli.

Référence :
[RELEASE-COMPATIBILITY](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/specs/RELEASE-COMPATIBILITY.md).

## Publier une version de test

1. Sur `dev`, bumper `manifest.json` en `X.Y.Z-beta.N` (semver).
2. Commit, puis taguer et pousser :

```bash
git tag v3.0.0-beta.4
git push origin v3.0.0-beta.4
```

3. Le workflow `Release` vérifie manifest ↔ tag et crée une **pre-release**.
4. Dans HACS, activer **« Afficher les versions bêta »** pour voir et
   installer cette version. Sans cette option, les utilisateurs ne voient que
   les releases stables.

## Publier une version stable

1. Fusionner `dev` dans `main` après validation.
2. Bumper `manifest.json` en `X.Y.Z` stable (commit final).
3. Taguer et pousser depuis `main` :

```bash
git tag v3.0.0
git push origin v3.0.0
```

4. Le workflow valide la version, reprend la section correspondante de
   `CHANGELOG.md` comme corps de release et publie la release normale.

Avant de publier une version qui renvoie vers une fonctionnalité broker
(par exemple **4.0.4** et le mode Docker), publier d’abord la version broker
correspondante (**1.5.0**) : le README de l’intégration pointe vers son guide
sur `main`.

## Retour arrière

Dans HACS, réinstaller la dernière version stable, ou désactiver les bêtas.
Aucune release n’est supprimée.

## Broker (add-on)

Le magasin d’add-ons n’a pas de canal bêta équivalent à HACS : une version
présente dans le dépôt suivi est proposée aux utilisateurs. Les releases
stables du broker se font uniquement depuis `main` ; sa CI teste `main` et
`dev`.

L’intégration 3.1 exige un broker **1.2.2** ou plus récent (catalogue signé,
endpoints profils, routage ACK) ; **1.3.0** fournit le catalogue complet. Avant
de publier une version, vérifier que le broker installé expose bien ces
endpoints.
