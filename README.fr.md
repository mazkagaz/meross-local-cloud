[English](README.md) · **Français**

# Meross Local Cloud — intégration Home Assistant pour broker local

> **Mise à jour depuis la 3.x** : la 4.0.0 change le domaine Home Assistant de
> `meross_cloud` en `meross_local_cloud`. Supprimer l’ancienne entrée et
> réinstaller l’intégration ; suivre le
> [guide de migration](docs/MIGRATION-4.0.fr.md).

![Meross Local Cloud](branding/meross-local-cloud-banner.jpeg)

Intégration **non officielle** pour Home Assistant, distribuée via HACS. Elle
pilote les appareils Meross appairés à un broker local, sans passer par le cloud
Meross pour l'usage quotidien. Elle ne propose que le mode local : aucun
identifiant du cloud officiel n'est demandé ni utilisé.

Depuis la 3.0, l'intégration est **pilotée par les profils d'appareils** du
broker. Elle ne dépend plus de `meross_iot` : un profil décrit les namespaces,
les chemins de payload, les entités et les commandes, et le broker publie le
catalogue signé. Ajouter une famille d'appareils ne demande donc plus de
release de l'intégration, seulement un profil côté broker.

Familles actuellement décrites : MRS100, **MSS110**, MSS310, multiprises MSS425/MSP844,
MSH300 avec sous-appareils MS100/MS130/MTS100/MS200/MS400/GS559/MST,
MTS200/MTS300/MTS9, MS600, lumières MSL, prises MSS, variateur MSS5,
diffuseurs MOD/MSXH0, purificateur MAP100, compteurs EM/EM06, garages MSG/RSG
et HP110.

- pour le MRS100 : entités `number` pour les durées d'ouverture/fermeture,
  boutons **Start calibration** / **Stop calibration**, capteur
  **Calibration status**, et icône du cover pilotée par le mouvement
  (flèches pendant le déplacement, états ouvert/fermé/partiel à l'arrêt) ;
- suppression fiable des appareils oubliés (Unbind), réparation des appareils
  absents depuis 48 h et réparation « appareil sans profil ».

## Appareils supportés

<!-- BEGIN SUPPORT SUMMARY -->

**Support des appareils en un coup d’œil** — voir la [matrice des appareils supportés](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/SUPPORT.fr.md) pour les détails et les issues.

| Famille                      | Profil + tests | Matériel réel            |
| ---------------------------- | -------------- | ------------------------ |
| MRS100 (volets)              | Yes            | Référence — validé       |
| MSS110 (prises)              | Yes            | Validé (firmware 2.2.4)  |
| MSL610 (lumière)             | Yes            | Validé                   |
| MSS310 (prises)              | Yes            | En cours                 |
| MSXH0 (diffuseur)            | Yes            | En cours                 |
| MSS305 (prises)              | Yes            | Validé (firmware 8.3.15) |
| MSS510X (prises)             | Yes            | Rapporté fonctionnel     |
| MSG100 (portes de garage)    | Yes            | Rapporté fonctionnel     |
| Autres familles du catalogue | Yes            | Non validé               |

40 profils livrés dans le catalogue.

<!-- END SUPPORT SUMMARY -->

L'intégration est pilotée par les profils du broker : elle prend en charge les
familles du catalogue. Voir la
[matrice des appareils supportés](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/SUPPORT.fr.md)
pour l'état matériel et les liens vers les issues.

**Version stable 4.1.7**, compatible avec le broker **1.3.0 ou plus récent**
(1.10.9 recommandé ; 1.4.6 pour les icônes MRS100, 1.4.8 pour Position et les
durées en champ de saisie, **1.7.0 pour ToggleX MSS110/MSS310**, **1.7.10 pour
le rétroéclairage MRS100**, **1.9.2 pour les règles d'heure actives**,
**1.9.3 pour le secret Local Agent persistant**, **1.10.0 pour Debian trixie et les services non-root**, **1.10.2 pour la sérialisation TLS du Local Agent**, **1.10.1 pour les logs courants complets**, **1.10.8 pour l’énergie MSS générique et le retrait legacy**, **1.10.9 pour les modules volets/garage et le correctif de notification de profil**) et le pairer **2.5.1**.

## Les trois briques du montage

| Brique | Rôle | Dépôt |
|---|---|---|
| **Meross Local Broker** | add-on : broker MQTT + API locale | [mazkagaz/meross-local-broker](https://github.com/mazkagaz/meross-local-broker) |
| **Meross Local Cloud** | cette intégration Home Assistant (HACS) | [mazkagaz/meross-local-cloud](https://github.com/mazkagaz/meross-local-cloud) |
| **Meross Local Pairer** | application Android d'appairage | [mazkagaz/meross-local-pairer](https://github.com/mazkagaz/meross-local-pairer) |

```
MRS100 ──MQTT/TLS──> add-on Meross Local Broker ──API/MQTT──> cette intégration
                            ^
                            │ appairage initial
                       Meross Local Pairer (Android)
```

## Compatibilité des versions

<!-- BEGIN VERSION TABLE -->

| Brique              | Version actuelle | Remarques                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| ------------------- | ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Meross Local Cloud  | 5.3.0            | Moteur de profils **3.2.0** et socle schéma 4 ; **5.1.0** active le pilote énergie MSS ; **5.2.0** ajoute le moteur des familles schéma 4 et le pilote MSL610 avec repli schéma 3 ; **5.2.1** corrige le tuning et la sélection des overrides ; **5.3.0** aligne le moteur de profils 3.3.0 et le plan de correction ; **4.1.7** reste la ligne schéma 3.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Meross Local Broker | 2.3.0            | Minimum 1.2.1 (1.3.0 pour l'intégration) ; **1.4.8+** pour Position MRS100 ; **1.5.0+** pour HA Container ; **1.9.2** pour les règles d'heure actives ; **1.9.3** pour le secret Local Agent persistant ; **1.10.2** pour la sérialisation TLS du Local Agent ; **1.10.3** pour le MSXH0 et le cycle de vie des captures ; **1.10.4** pour le schéma des capacités de profil ; **1.10.5** pour le profil MSS à électricité optionnelle ; **1.10.6** pour le moteur des modules de comportement ; **1.10.7** pour la découverte contrôlée des hubs ; **1.10.8** pour l’énergie MSS générique et le retrait legacy ; **1.10.9** pour les modules volets/garage et le correctif de notification de profil ; **2.0.0** pour le schéma 4, l’engine 3.0 et le manifeste moteur généré ; **2.1.0** active le pilote énergie MSS avec l’engine 3.1 et le repli schéma 3 ; **2.2.0** ajoute le moteur des familles schéma 4 et le pilote MSL610 ; **2.2.1** corrige le tuning et la sélection des overrides ; **2.2.2** active l’aperçu des profils schéma 4 ; **2.3.0** aligne le moteur de profils sur 3.3.0 et le plan de correction. |
| Meross Local Pairer | 2.6.0            | HTTPS 2004 uniquement ; Android 7.0+.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| Home Assistant      | 2025.6           | Minimum 2025.6 ; testé avec 2026.12.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |

<!-- END VERSION TABLE -->

> **Version de développement et version publiée :** `main` déclare `5.2.2`
> et contient les durcissements fusionnés après 5.2.2. La dernière release
> publiée est `5.2.3` ; la prochaine release sera préparée depuis `main`.

## Canal de test (bêta)

Les versions stables sont publiées depuis `main`. Les versions de test sont
des **préversions** `X.Y.Z-beta.N` issues de la branche `dev` : pour les
voir et les installer dans HACS, activer **« Afficher les versions bêta »**.
Sans cette option, seules les versions stables sont proposées. Procédure
complète : [docs/operations/RELEASING.md](docs/operations/RELEASING.md).
La documentation technique est indexée dans [docs/README.md](docs/README.md).

## Avant de commencer

| Votre installation | Broker | Cette intégration |
|---|---|---|
| Home Assistant OS ou Supervised | installer l'**add-on** | installer avec HACS |
| Home Assistant Container | lancer le **broker Docker** ([guide](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/guides/DOCKER.fr.md)) | installer avec HACS, configurer manuellement |

Prérequis communs :

1. Un broker est installé et démarré (add-on ou conteneur Docker).
2. Un **compte local** a été créé dans le broker (login et mot de passe).
   N'utilisez pas votre compte Meross officiel : ce compte est indépendant.
3. Au moins un appareil Meross (MRS100 ou autre famille du catalogue) a
   été appairé avec **Meross Local Pairer**.
4. **HACS** est installé dans Home Assistant.
5. Home Assistant 2025.6 ou plus récent (testé avec 2026.12).

## Installation avec HACS

Ouvrir **HACS → Intégrations**, rechercher **Meross Local Cloud**, ouvrir la
fiche et télécharger la dernière version, puis redémarrer Home Assistant.

Si la fiche n'apparaît pas (ancienne version de HACS ou cache), ajouter le
dépôt en dépôt personnalisé :

[![Ouvrir votre instance Home Assistant et ajouter ce dépôt à HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mazkagaz&repository=meross-local-cloud&category=integration)

Cliquer sur le badge ci-dessus, ou :

1. Ouvrir **HACS → Intégrations**.
2. Menu **⋮ → Dépôts personnalisés**.
3. Ajouter :
   - URL : `https://github.com/mazkagaz/meross-local-cloud`
   - Catégorie : **Integration**
4. Ouvrir la fiche **Meross Local Cloud**, télécharger la dernière version.
5. Redémarrer Home Assistant.

HACS installe l'intégration, pas le broker. Sous Home Assistant OS ou
Supervised, le broker est l'add-on ; sous Home Assistant Container, c'est le
conteneur Docker autonome.

## Home Assistant Container

L'add-on broker a besoin du Supervisor. Sous **Home Assistant Container**,
faire tourner le broker **1.5.0 ou plus récent** comme conteneur Docker
autonome :
[guide Docker](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/guides/DOCKER.fr.md).
L'intégration s'installe avec HACS comme d'habitude, puis se configure
manuellement avec l'adresse du broker et le compte local ; les ports HTTPS et
MQTT valent 2004/2001 par défaut.

## Ajouter l'intégration

1. **Paramètres → Appareils et services → Ajouter une intégration**.
2. Chercher **Meross Local Cloud**.
3. L'assistant découvre le broker en mDNS et affiche un formulaire unique :

| Champ | Valeur |
|---|---|
| Meross Local Broker address | hôte ou IP, sans `https://` (prérempli si détecté) |
| HTTPS port | `2004` (détecté ou valeur par défaut) |
| MQTT port | `2001` (détecté ou valeur par défaut) |
| Local login | le compte local du broker |
| Password | le mot de passe local |

Au-dessus des champs, un exemple générique est affiché :
`Exemple : 192.168.1.10 — HTTPS 2004, MQTT 2001`.

- Broker détecté : les champs sont préremplis et la mention
  « Broker détecté automatiquement » est affichée en vert.
- Broker non détecté : les champs sont vides et le message « Broker non
  détecté » s'affiche en rouge, suivi du lien
  **Installer ou vérifier l'installation de l'add-on Meross Local Broker**
  vers `https://github.com/mazkagaz/meross-local-broker#readme`.

4. Valider. Les appareils déjà appairés apparaissent avec leurs entités.

Le broker doit être en **1.2.2 ou plus récent** pour le routage ACK et le
catalogue de profils ; **1.3.0** est requis pour les nouvelles familles
(multiprises, capteurs, garage, purificateur, MST, EM, MSXH0, HP110, MTS9).
Sa CA locale est valide : elle est téléchargée depuis `/ca.crt`, vérifiée et
épinglée par l'intégration, puis
utilisée pour HTTP et MQTT (vérification du nom d'hôte incluse lorsque le
certificat couvre l'adresse configurée).

Le HTTP non chiffré (port 2003) et les options « ignorer la validation du
certificat » ont été **supprimés** : toute connexion passe par TLS avec une CA
valide. Un broker ancien (CA invalide) doit être mis à jour avant de configurer
l'intégration.

Le login local n'est pas obligatoirement une adresse email : un simple nom
d'utilisateur suffit. **N'utilisez jamais les identifiants du cloud Meross
officiel** ; l'intégration ne contacte que le broker local.

## Oubli d'un appareil

- Quand le broker publie `Appliance.Control.Unbind`, l'appareil, ses
  sous-appareils et ses entités sont supprimés de Home Assistant immédiatement.
- Un appareil absent de tous les polls HTTP réussis pendant **48 heures**
  déclenche une réparation « Appareil plus appairé ». La confirmer supprime
  l'appareil et ses entités ; un retour de l'appareil annule la réparation.
- Les entrées héritées d'anciennes versions sont réconciliées au démarrage et
  suivent le même délai de 48 h. Pour nettoyer immédiatement, supprimer
  l'appareil dans **Paramètres → Appareils**.

## Backend profils

Le broker publie un catalogue signé (Ed25519). Au démarrage et à chaque
changement de révision, l'intégration :

1. vérifie la signature et charge les profils ;
2. interroge chaque appareil (`System.All`/`Ability`) ;
3. associe l'appareil au profil le plus précis ;
4. crée les entités et démarre un scheduler par appareil.

Un appareil sans profil ne crée aucune entité et déclenche une réparation
**Aucun profil pour …**. Corriger ou ajouter le profil dans le catalogue du
broker suffit. Lorsque la révision change, l'intégration signale la mise à
jour : une notification persistante apparaît et l'entité `update` du profil
propose **Installer**. L'installation reste manuelle afin de choisir le
moment ; aucun rechargement automatique n'est effectué.
Pour préparer un profil, voir le workflow overrides/capture du dépôt broker.

Les commandes MQTT locales utilisent une limite adaptée au broker local
(1 message/s soutenu, burst de 5 sur 5 s par appareil) au lieu de la limite
cloud de 200 messages/heure.

## Options de l'intégration

Dans **Paramètres → Appareils et services → Meross Local Cloud → Configurer** :

- **Custom HTTP User-Agent** : laisser vide sauf besoin particulier. Un
  changement recharge l'intégration pour s'appliquer à tous les appels HTTP.

Les diagnostics (**Paramètres → Appareils et services → Meross Local Cloud →
Télécharger les diagnostics**) sont expurgés : identifiants masqués, CA,
certificat serveur, appareils, état du backend profils (révision, signature,
appareils associés/non associés, erreurs) et compteurs du scheduler. Les
journaux pseudonymisent UUID, MAC, IP, emails et secrets, pour pouvoir être
collés dans une issue sans masquage manuel.

## Entités créées

| Entité | Usage |
|---|---|
| `cover.*` | ouvrir, fermer, position |
| `number.*open*` | durée d'ouverture (10 à 120 secondes) |
| `number.*close*` | durée de fermeture (10 à 120 secondes) |
| `button.*start_calibration*` | démarrer la calibration |
| `button.*stop_calibration*` | interrompre la calibration |
| `sensor.*calibration_status*` | `success`, `timeout`, `motor_blocked`, `failed_N` |

## Utilisation

- **Durées** : modifier les entités `number`. L'add-on persiste les valeurs et
  les réapplique après une reconnexion du volet.
- **Calibration** : lancer **Start calibration**. Le scheduler rafraîchit
  `Adjust` après la commande ; le capteur affiche ensuite le statut renvoyé par
  l’appareil (`success`, `timeout`, `motor_blocked`, `failed_N`).
- **Stop calibration** : interrompt le mouvement en cours.

## Mise à jour

HACS → Intégrations → Meross Local Cloud → **Mettre à jour**, puis redémarrer
Home Assistant. Une nouvelle release GitHub est publiée pour chaque version.

## Dépannage

| Problème | Vérifier |
|---|---|
| HACS ne trouve pas le dépôt | dépôt public, catégorie **Integration**, release publiée |
| Appareils absents après le réajout de l’entrée d’intégration dans Home Assistant | La suppression de l’entrée conserve l’appairage des appareils et leurs données sur le broker. Après le réajout, vérifiez que Home Assistant peut joindre le même broker en HTTPS et en MQTT, que vous êtes connecté avec le compte local auquel les appareils sont rattachés et que le catalogue de profils du broker contient les profils correspondants. |
| Aucun appareil découvert | add-on démarré, appareil ONLINE, compte local correct |
| Erreur de connexion HTTP | adresse du broker et port HTTPS `2004` (TLS obligatoire) |
| Certificat HTTPS refusé | mettre à jour le broker en 1.3.0 (CA valide) |
| Erreur MQTT | adresse `…:2001` ; broker 1.3.0 requis |
| Entités absentes | vérifier la réparation « appareil sans profil » et le catalogue broker |
| Appareil sans profil | ajouter ou corriger le profil dans le catalogue ; notification puis **Installer** sur l'entité `update` |
| Entités fantômes après un oubli | Unbind (≤ 60 s), réparation 48 h, ou suppression manuelle de l'appareil |
| Statut de calibration bloqué | vérifier les logs de l'add-on et le capteur `Calibration status` |

## Outils de développement

Les profils et les trames dorées s'appuient sur
[meross_lan](https://github.com/krahabb/meross_lan) (**MIT**) : son client
`merossclient` vendorisé (v6.0.2, commit épinglé) fournit le protocole et les
descripteurs, et ses traces `emulator_traces/` servent de référence pour les
familles sans capture locale. meross_lan n'est pas une dépendance runtime ;
il est utilisé pour la conception, les tests et la validation des profils.
Voir `NOTICE`, `MODIFICATIONS.md` et `vendor/merossclient/UPSTREAM.md`.

## Origine, licence et historique

Fork non officiel de
[albertogeniola/meross-homeassistant](https://github.com/albertogeniola/meross-homeassistant),
créé par Alberto Geniola, sous **licence MIT**. Le copyright d'origine et la
notice de licence sont conservés dans `LICENSE`, avec une ligne pour les
modifications du fork. Voir aussi `NOTICE`, `MODIFICATIONS.md` et `LEGAL.md`.

L’historique transversal et les jalons de version sont dans
[l’historique de la suite Meross Local](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/history/PROJECT-HISTORY.md).

Ce fork n'est ni affilié, ni approuvé, ni sponsorisé par Meross ou l'auteur
upstream. Meross est une marque de son propriétaire respectif.
