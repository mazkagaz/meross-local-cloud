# Spécification — configuration et réparations

## Configuration

- Découverte mDNS du broker, formulaire unique hôte/HTTPS 2004/MQTT 2001.
- HTTPS obligatoire ; CA récupérée depuis `/ca.crt`, vérifiée et épinglée.
- Login local ; réauthentification sur token invalide.
- Options : uniquement l’user-agent HTTP personnalisé. Un changement recharge
  l’intégration pour l’appliquer aux clients HTTP.

## Token de session HTTP

- Durée de vie absolue : **180 jours** à l’émission (`signIn`) ; les tokens
  existants conservent leur expiration d’origine (pas de migration).
- Expiration idle : **7 jours** sans utilisation. HA allumé ⇒ le poll
  (120 s) maintient le token actif ; c’est l’expiration absolue qui borne.
- Alerte : à chaque poll, `POST /v1/Auth/session` expose `session_expires_at`
  (ISO 8601 UTC) ; à **60 jours ou moins** de l’expiration, une issue
  réparable `token_expiry_<entry_id>` (avertissement) est créée — une seule
  par entrée. Son flow démarre la réauthentification.
- Renouvellement = réauthentification par mot de passe : nouveau token
  (180 j), puis révocation de l’ancien via `POST /v1/Profile/logout` sur
  l’ancien endpoint (jamais bloquant ; échec réseau/5xx → notification
  invitant à « Révoquer toutes les sessions » dans l’UI admin du broker ;
  1022 ignoré silencieusement).
- Après renouvellement (> 60 j restants), l.issue est supprimée au poll
  suivant. Endpoint `/v1/Auth/session` absent (ancien broker) ⇒ expiration
  inconnue : aucune alerte, aucune erreur, poll intact.
- HA éteint/injoignable > 7 j ⇒ token idle-expiré ⇒ réauth au retour.

## Suivi des appareils

- Chaque `devList` réussi met à jour la liste connue.
- Une absence continue de 48 h crée une réparation de retrait.
- Le retour de l’appareil efface la réparation.
- Un échec HTTP ne compte pas comme absence.
- Un push `Appliance.Control.Unbind` supprime immédiatement l’appareil, ses
  subdevices, ses entités et son runtime.

## Appareil sans profil

- Aucune entité n’est créée.
- Une réparation non corrigeable `unsupported_device` expose nom, UUID et type.
- L’ajout du profil et le changement de révision du catalogue effacent la
  réparation.

## Schéma 4, abilities et dépréciation

- `abilities_failed` ou `abilities_empty` persistant : la réparation
  « capacités non lues » est une proposition hors B3, **non livrée**. Son cycle
  de vie, ses boutons **Réessayer** / **Ouvrir un rapport** et ses tests relèvent
  d’un chantier produit séparé (D8) ;
- `allow_unknown_abilities` est différé (D5) : aucune réparation « support
  partiel » n’est activée. Tout futur déclencheur et cycle de vie devront être
  spécifiés séparément.

Les notes `MIGRATION-5.0.md` et `MIGRATION-5.0.fr.md` décrivent la guidance
historique de la 5.0.0 ; pour l’état actuel des repairs abilities, le présent
document fait foi. Leur éventuelle correction éditoriale sera traitée
séparément, avec les deux langues et le manifest de traductions.

- Une exception normale ne crée pas de réparation.
- Une entité désactivée ou retirée reste `unavailable` ; le repair propose
  **Supprimer maintenant** ou **Conserver**.
- À l’expiration de la fenêtre de dépréciation, le repair réapparaît.
- Aucune suppression automatique ; le user déclenche le nettoyage.
- La clé et le `unique_id` restent réservés.

## Diagnostics

- L’état de l’adapter expose : état, révision, nombre de profils, appareils
  associés/non associés, erreurs de compilation, compteurs runtime/scheduler,
  signature et empreinte de clé.
- En schéma 4, il expose aussi : état des abilities, records d’exceptions,
  modules compilés et quirks/capabilities non vides ; l’intégration ne
  calcule ni ne vérifie de couverture sémantique, le chantier C (A4/S4-7)
  restant ouvert.

## Critères d’acceptation

- INT-CFG-001, INT-REPAIR-001.
- Tests : `test_config_flow.py`, `test_missing_devices.py`,
  `test_repairs.py`, `test_token_expiry.py`,
  `test_d5_hardening_functional.py`.
