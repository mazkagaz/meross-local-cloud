# Spécification — backend profils

## Objectif

Construire les appareils et leurs entités uniquement depuis le catalogue signé
du broker et les descriptors MQTT.

## Catalogue

- Endpoints : `/v1/Device/profiles/rev`, `/profiles`, `/profiles/pubkey`.
- La révision et le nombre de profils sont lus avant le catalogue.
- Si `signature` est présent, la clé publique est récupérée et la signature
  Ed25519 vérifiée. Une signature absente est signalée `absent` ; une signature
  invalide met l’adapter en erreur et interdit la création d’entités.
- La révision surveillée toutes les 60 s ; un changement recharge l’entrée.
- Le catalogue reste en `schema_version: 2` ; le schéma 4 est un schéma de
  profil.
- Un profil schéma 4 porte `requires_engine: ">=3.0"`. L’intégration refuse un
  profil schéma 4 sans cette garde.
- Le moteur 3.0 compile le schéma 3 (legacy) et le schéma 4. Un profil ne
  mélange jamais les deux.

## Découverte et matching

- `devList` fournit l’UUID, le type, le sous-type et l’état en ligne.
- Le descriptor MQTT fournit le type, le firmware, les abilities, la MAC, les
  subdevices et les canaux découverts.
- Les payloads de sous-appareils sont routés par `id` ou par `subId` (MST).
- Les entités `channel: $channels` sont clonées pour chaque canal exposé ; leur
  `state.select` choisit l’élément de liste (ou l’objet unique historique) dont
  la clé vaut le canal. Moteur 2.3, refusé dans les templates de sous-appareils.
- `on_values` transforme une valeur brute en booléen (codes d’état GS559) ;
  le quirk `garage_door` interprète `open` pour les couvertures. Moteur 2.4.
- Le matching applique : MAC + sous-type, sous-type, type/abilities exacts,
  préfixe le plus long, puis `*`.
- Une ambiguïté est comptée ; un appareil sans profil est signalé par une
  réparation et ne crée aucune entité.

## Compilation schéma 4

- Un profil schéma 4 déclare ses identités dans `entities`, ses modules dans
  `modules`, ses exceptions dans `exceptions`.
- Le compilateur résout les groupes de capabilities :
  - `select` du profil force le candidat ;
  - `enabled: false` le retire ;
  - `priority` départage les candidats automatiques ;
  - une égalité de priorité est une erreur.
- Il assemble un `EntityPlan` avec provenance, détecte les collisions de
  champs/commandes/entités, puis produit l’`EntitySpec` existant.
- Une capability ne crée jamais d’entité ; un module ne crée que les entités
  qu’il déclare.
- Les identités (`key`, `platform`, `channel`, `legacy_classifiers`) viennent
  du profil et ne changent pas.
- Un profil schéma 3 continue à utiliser le compilateur legacy, figé.

### Modules optionnels

Un profil peut déclarer `optional: true` sur une entrée `modules` ;
l’optionnalité appartient au profil, pas à la définition du module. Garde :
moteur 3.4.0+, `profile.requires_engine: ">=3.4.0"`, périmètre v1 limité aux
modules à templates liés (`meross.toggle@3`, `meross.energy@3`).

- le module est actif si tous ses groupes de capabilities sélectionnent un
  candidat ; inactif si au moins un groupe n’en sélectionne aucun ;
- abilities inconnues (`abilities=None`) : module actif ;
- les erreurs de configuration restent bloquantes, même pour un module
  inactif ;
- module inactif : identités réservées sans compilation, absence de
  `compiled.modules`, de `module_behaviors` et du runtime, aucune entité ni
  énergie dérivée ; une exception `activate` sur ses entités est une erreur ;
- la référence normative est la section « Modules optionnels » de
  `PROFILE-SCHEMA-4` côté broker.

### Abilities et exceptions

- describe avec timeout 15 s, 3 tentatives (1/3/9 s, jitter), escalade 30 s
  pour l’appareil concerné, describes en parallèle borné ;
- états distincts : `abilities_ok`, `abilities_empty`, `abilities_failed`,
  `abilities_partial` ;
- fallback digest, puis `allow_unknown_abilities` opt-in ;
- les exceptions signées du profil sont appliquées avant l’activation ;
- une ability vide ou un describe échoué ne doit pas être masqué par une
  exception.

### Diagnostics et couverture

- le diagnostic expose abilities brutes/effectives, source, tentatives,
  latence, exceptions appliquées, modules/capabilities actifs et statut de
  couverture ;
- le hash de couverture du manifeste est vérifié ;
- une exception inutilisée ou un namespace `unknown` est signalé, sans spam.

## Persistance d’état

- Les valeurs brutes du runtime sont sauvegardées dans le Store HA
  (`meross_local_cloud.runtime_state`), de façon différée et à l’arrêt propre.
- Les champs de `state` et de `movement` sont persistés (moteur 2.6), notamment
  `onoff` pour les lumières dont l’état ON/OFF vient de `ToggleX`.
- Elles sont restaurées au démarrage avant la création des entités, pour les
  appareils et sous-appareils dont le profil et la plateforme correspondent
  encore ; les valeurs non scalaires ou inconnues sont ignorées.
- La disponibilité n’est jamais restaurée : elle reste pilotée par le transport
  et le broker. Le cache P3 reste utilisé pour les données autoritatives du
  volet.

## Commandes dépendantes de l’état

- Le jeton `$brightness` (moteur 2.6) injecte la luminosité brute 0–100 de
  l’entité `light` dans un payload de commande. Il est refusé sur les autres
  plateformes.
- Une commande `set_color_temp` qui utilise `$brightness` exige une luminosité
  connue dans l’état ou fournie dans l’appel Home Assistant. Sinon l’entité
  lève `HomeAssistantError` sans envoyer de `SET`.

## Runtime et scheduler

- Un `DeviceRuntime` par appareil, un `DeviceScheduler` par appareil.
- Le scheduler regroupe les GET dans `Appliance.Control.Multiple`, applique un
  rate-limit et un backoff en échec.
- Les namespaces `sensor_fast` sont interrogés toutes les 5 s même quand ils
  déclarent `PUSH` ; `control`, `state` et `constant` restent
  one-shot, et une reconnexion réarme le plan.
- Les timestamps des messages appareil sont observés pour les diagnostics
  (`offset_s`, état de dérive, timestamp utilisable) ; la synchronisation
  active reste exclusivement côté broker.
- Les pushes sont routés vers le runtime ; un ACK sollicité n’est jamais
  dispatché deux fois.
- Les commandes passent par le transport puis rafraîchissent le namespace.

## États dégradés

| Cas | Comportement |
|---|---|
| HTTP broker indisponible | `ConfigEntryNotReady`, retry |
| token invalide | `ConfigEntryAuthFailed` |
| token expiré en cours de route (poll) | `ConfigEntryAuthFailed` → réauth ; polling HTTP arrêté, MQTT continue (commandes, état, availability) |
| token expiré au setup/reload | entrée non chargée, MQTT ne démarre pas → coupure totale jusqu’à réauth |
| expiration du token < 60 j | issue réparable `token_expiry_` (avertissement) ; son flow démarre la réauth ; supprimée après renouvellement (> 60 j) |
| endpoint `/v1/Auth/session` absent (ancien broker) | expiration inconnue : aucune alerte, poll `devList` intact |
| HA éteint/injoignable > 7 j | token idle-expiré → réauth au retour |
| catalogue indisponible | adapter en `error`, aucune entité |
| signature invalide | catalogue refusé |
| MQTT indisponible | adapter en `error` ou entités indisponibles |
| appareil hors ligne | entités indisponibles, retour automatique |
| nouveau device | reload automatique de l’entrée |
| reconnexion MQTT | rafale `devList` à 0/5/15/30 s, invalidation P3, refresh schedulers |

## Critères d’acceptation

- INT-CAT-001, INT-MATCH-001, INT-RUNTIME-001, INT-SCHED-001.
- Tests unitaires et fonctionnels correspondants dans
  [TRACEABILITY](../testing/TRACEABILITY.md).
