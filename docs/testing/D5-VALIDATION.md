# Validation D5 — Meross Local Cloud 4.0.9 (historique)

**Dernière mise à jour :** 2026-12-04

Cette checklist valide le backend profils obligatoire (D5) sur une installation
réelle, avec la version stable `4.0.9` et un broker `1.8.1` ou plus récent.

> La 4.1.1 doit encore être revalidée sur les autres familles avant d’être
> déclarée validée sur matériel. Le MSS305 est validé depuis le 2026-12-04
> (broker 1.9.2, firmware 8.3.15) ; le MSS310 reste en cours (issue #45).
>
> Le schéma 4 ne modifie pas cette checklist matérielle. Les fixtures de
> compilation par appareil sont suivies côté broker :
> [DEVICE-FIXTURES](https://github.com/mazkagaz/meross-local-broker/blob/main/docs/testing/DEVICE-FIXTURES.md).

## Prérequis

- Sauvegarde complète Home Assistant (Paramètres → Système → Sauvegardes).
- Broker **1.8.1** installé et démarré (`1.3.0` reste le minimum).
- Les appareils de production attendus sont appairés et en ligne. La référence
  de validation compte **6 appareils**.
- Accès aux diagnostics de l'intégration et aux journaux Home Assistant.
- Home Assistant **2026.10** pour la passe de référence ; la validation
  **2026.11** est encore à planifier.

Ne pas modifier le broker ni les profils pendant la première passe : on valide
d'abord l'état publié du catalogue.

## Installation

1. HACS → Intégrations → Meross Local Cloud → installer la version
   **4.0.9**.
2. Redémarrer Home Assistant.
3. Paramètres → Appareils et services → Meross Local Cloud : vérifier que
   l'entrée existante est chargée sans reconfiguration.
4. Télécharger les diagnostics et vérifier :
   - `version.integration == 4.0.9` ;
   - `profile_backend.state == connected` ;
   - `catalog_signature == valid` ;
   - `devices_matched` égal au nombre d'appareils attendus ;
   - `devices_unmatched == 0` ou réparations « Aucun profil » expliquées ;
   - `compile_errors` vide ;
   - `runtime_errors` sans erreur nouvelle ;
   - `scheduler_polls` et `scheduler_batches` augmentent ;
   - aucun paquet ni import `meross_iot` n'est chargé.

## Matrice fonctionnelle

Pour chaque ligne : état correct, commande SET, mise à jour PUSH, puis
indisponibilité et retour.

| Famille | Vérifications minimales | OK |
|---|---|---|
| MRS100 (volets) | position, ouvrir/fermer/stop, durée open/close, boutons de calibration, statut, cible `target_position` | ☐ |
| MSS110 (prises) | switch on/off, état après bouton physique | ☑ (firmware 2.2.4) |
| MSL610 (lampe) | on/off, luminosité, température de couleur, capacité lumineuse | ☑ (validée) |
| MSS310 (prises) | switch on/off, puissance, tension, courant | ☐ (en cours, issue #45) |
| MSS305 (prises) | switch on/off, puissance, tension, courant | ☑ (validé le 2026-12-04, broker 1.9.2, firmware 8.3.15, issue #52) |
| MSH300 + MS100/MS130 | hub en ligne, température/humidité, batterie si exposée, `via_device` correct | ☐ |
| MSH300 + MTS100/MS200/MS400/GS559/MST | sous-appareils découverts, commandes et états cohérents | ☐ |
| MTS200 / MTS300 / MTS9 | température ambiante, consigne, mode chauffage/off | ☐ |
| MSL120 et autres lumières MSL | on/off, luminosité, RGB, température de couleur selon le modèle | ☐ |
| MSS425/MSP844 et prises MSS | multiprise, canaux, switch on/off | ☐ |
| MSS5 (variateur) | luminosité et état | ☐ |
| MOD / MSXH0 / MAP100 | diffusion, lumière ou mode selon le modèle | ☐ |
| EM / EM06 (compteurs) | puissance, tension, courant, énergie | ☐ |
| MSG / RSG (garage) | ouverture, fermeture, état, états transitoires | ☐ |
| MS600 (présence) | présence et luminosité | ☐ |
| HP110 | alimentation et lumière | ☐ |

Notes MRS100 : le catalogue publié par le broker **1.8.1** décrit les trames
réelles. Si une valeur ou un statut ne remonte pas, le noter ; le tuning fin se
fait par overrides dans `/data/device_profiles`.

Les familles non cochées sont validées par des testeurs sur matériel réel :
ouvrir une issue avec le modèle, le firmware et les fonctions observées.

## Cas dégradés

| Scénario | Résultat attendu | OK |
|---|---|---|
| Appareil hors ligne | entités indisponibles, pas de traceback, retour automatique en ligne | ☐ |
| Redémarrage du broker | entités indisponibles puis disponibles, aucun doublon | ☐ |
| Redémarrage de Home Assistant | mêmes `entity_id`, mêmes états, aucun appareil recréé | ☐ |
| Reload de l'intégration | aucune entité dupliquée, IDs stables | ☐ |
| Appareil sans profil | aucune entité + réparation « Aucun profil pour … » | ☐ |
| Ajout du profil manquant | la réparation disparaît au reload automatique | ☐ |
| Catalogue indisponible | intégration en erreur/retry, pas d'entités fantômes | ☐ |
| Signature invalide | catalogue refusé, erreur visible dans les diagnostics | ☐ |
| Changement de CA du broker | avertissement non bloquant, anciennes et nouvelles empreintes visibles | ☐ |
| Unbind d'un appareil | appareil, subdevices et entités supprimés immédiatement | ☐ |
| Changement de révision du catalogue | reload automatique, compteurs et IDs cohérents | ☐ |

## Contrôles de non-régression

- [ ] Une seule connexion MQTT côté intégration (pas de double abonnement).
- [ ] Les ACK `GETACK`/`SETACK` ne sont consommés qu'une fois.
- [ ] Le scheduler regroupe les GET et ne duplique pas les SET.
- [ ] Aucun import ni paquet `meross_iot` dans Home Assistant.
- [ ] `paho-mqtt>=2.1.0` installé par l'intégration.
- [ ] Les automatisations utilisant les volets fonctionnent sans modification.
- [ ] Les entités et `entity_id` historiques sont conservés.

## Retour arrière

1. HACS → Meross Local Cloud → menu → **Reinstaller** la version stable
   **2.4.6** pour quitter D5.
2. Redémarrer Home Assistant.
3. Vérifier que les entités et automatisations historiques fonctionnent.
4. Ne supprimer ni l'entrée de configuration ni les appareils du registre.

En cas de régression limitée à une version 4.x, réinstaller la version stable
précédente **4.0.8** avant d'envisager un retour à 2.4.6.

Conserver les diagnostics et les journaux de la passe pour l'analyse.

## Validation finale

- [ ] Les appareils attendus sont pilotables et suivis.
- [ ] Aucun doublon d'entité ou d'appareil.
- [ ] Automatisations et tableaux de bord inchangés.
- [ ] Aucun cas dégradé bloquant.
- [ ] Décision : conserver **4.0.9**, corriger, ou revenir en arrière.
