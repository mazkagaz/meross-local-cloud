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
- Pour un groupe, la précédence est `enabled`/`select`, résolution dans le
  registre, admission commune, validation des options, puis priorité et
  détection d’égalité. Une candidate exclue avant l’admission ou refusée à
  l’admission ne reçoit pas les contrôles suivants. Les différences des
  compositions directes sur `enabled`, `select`, les options et les priorités
  restent un suivi ouvert ;
- l’admission commune porte sur le prédicat d’une capability résolue
  effectivement évaluée, pas sur l’uniformisation des algorithmes de
  sélection ou de l’agrégation de `compiled.errors`.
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
moteur 3.4.0+, `profile.requires_engine: ">=3.4.0"`. Le mécanisme d’admission
technique accepte les modules à templates liés, notamment `meross.thermostat@3` ;
le périmètre v1 de **gouvernance d’usage production** reste limité à
`meross.toggle@3` et `meross.energy@3`. Une fixture thermostat synthétique
exerce le mécanisme sans étendre ce périmètre de gouvernance.

- le module est actif si tous ses groupes de capabilities sélectionnent un
  candidat ; inactif si au moins un groupe n’en sélectionne aucun ;
- pour les profils émis par le compilateur, `abilities_unknown` enregistre
  `abilities=None`. En schéma 4, `None` court-circuite les filtres
  d’admission basés sur `observed_caps` et/ou `requires_abilities` dans
  `_candidate_capability`, `_module_capabilities` et `_select_capability`, y
  compris le veto `abilities.ignore` basé sur `requires_abilities`. Il ne
  court-circuite ni les vetos `ignored_namespaces` ni les `requires` legacy
  sur l’effectif. Les contrôles de sélection, options et priorités peuvent
  encore différer entre chemins direct et groupé : c’est une sémantique de
  compilation, pas un fallback runtime ;
- les erreurs de configuration restent bloquantes, même pour un module
  inactif, pour toute candidate effectivement évaluée. Une simple absence
  sans ignore explicite reste silencieuse ; une candidate non résolue, exclue
  par `enabled`/`select` ou non atteinte par un early return ne reçoit aucune
  évaluation ajoutée ;
- module inactif : identités réservées sans compilation, absence de
  `compiled.modules`, de `module_behaviors` et du runtime, aucune entité ni
  énergie dérivée ; une exception `activate` sur ses entités est une erreur ;
- la référence normative est la section « Modules optionnels » de
  `PROFILE-SCHEMA-4` côté broker.

### Abilities et exceptions

- D2-A livre le moteur **3.5.0**. `observed_caps` est alimenté uniquement par
  un `namespaces.observe` dont la contrainte firmware est valide et matche,
  portant un `activate` textuel et dont le namespace n’est pas ignoré. Les
  records `abilities.add`/`ignore`, même avec `activate`, ne sont plus une
  source d’admission ; leur traitement d’activation de module existant est
  inchangé ;
- `ignored_abilities` contient les cibles de tous les `abilities.ignore`
  matchés, présente ou non dans le brut. L’ordre `add` puis `ignore` est
  conservé. Pour une capability résolue, l’admission applique dans l’ordre :
  veto d’un namespace ignoré requis avec erreur, y compris en `unknown` ;
  acceptation optimiste en `unknown` ; veto d’une ability requise
  explicitement ignorée avec erreur lorsque les abilities sont connues ;
  acceptation d’une capability observée ; sinon acceptation si toutes les
  `requires_abilities` sont effectives. Les catégories stables sont
  `"<capability>: ignored namespace '<namespace>' is required"` et
  `"<capability>: explicitly ignored ability '<ability>' is required"` ;
- l’erreur ability-ignore est émise pour toute candidate effectivement
  évaluée, même si une autre candidate est sélectionnée ou si le module
  optionnel est déjà/devient inactif. Les early returns ne sont pas modifiés
  et aucune passe exhaustive n’est ajoutée : l’ensemble dynamique des
  candidates évaluées et `compiled.errors` peut donc différer selon les formes
  et les ordres. Seuls le prédicat d’admission direct/groupé est unifié ;
- la grammaire de `exceptions.*.firmware` est fail-closed et limitée à ce
  champ, sans changer `requires_engine` ni `min_engine`. Seuls les six
  whitespace ASCII espace, tabulation, LF, CR, tabulation verticale et saut de
  page servent de strip/séparateurs. `None`, vide ou `*` après strip ASCII est
  absent et matche sans lire le firmware device. Les clauses acceptent
  `>=`, `<=`, `==`, `>`, `<` ou l’égalité sans opérateur, sans espace entre
  opérateur et version ; le token commence par un chiffre et est validé par
  `packaging.Version`. Les clauses sont combinées par ET et consommées
  intégralement ; `=` simple et tout trailing garbage sont rejetés ;
- pour une entrée structurellement valide, une spec firmware invalide produit
  `applied: false` et `"<path>: invalid firmware constraint"`, sans recopier
  la spec ou le firmware brut. La structure est validée avant la spec, puis le
  firmware device : une spec valide avec device absent/malformed est une
  simple non-correspondance sans erreur de profil. Les index des paths sont
  ceux des listes YAML d’origine et l’ordre abilities puis namespaces, actions
  puis entrées YAML est conservé ;
- D2-B records V2 est livré dans le moteur **3.6.0 avec `record_version: 2`,
  sans second bump** et ACT-03-R2 est aligné : un module déclaré mais inactif
  reste une erreur, y compris pour une entité optionnelle absente. Restent
  ouverts : durcissement JSON/redaction D4, arbitrage produit de
  l’interaction `unknown` × `abilities.ignore`, options/priorités des
  compositions directes, agrégation des erreurs/early returns et chantier
  C couverture/hash. Aucun nouvel usage production de `activate:` n’est
  autorisé ; les exceptions de sous-appareils sont rejetées par le moteur
  3.6.0 ;
- B2 livré : le retry est limité à `TimeoutError`, directement ou dans la
  chaîne explicite `__cause__` avec garde de cycle ; `__context__` n’est pas
  suivi par défaut. Les autres erreurs, les descripteurs empty/missing/malformed
  et `CancelledError` ne déclenchent aucun retry ;
- chaque appareil reçoit au maximum quatre appels de haut niveau, avec timeouts
  15/30/30/30 s et attentes 1/3/9 s multipliées par un jitter injectable de
  0,8 à 1,2 (±20 %) ; le timeout couvre la succession complète System.All +
  System.Ability via `async_identify(timeout=...)` ;
- la déduplication conserve la première occurrence de chaque UUID avant le
  calcul du budget et la création des workers ; les appareils hors ligne ou sans
  attribut `online` restent inclus. Quatre workflows appareil au maximum,
  backoff inclus, et tentatives strictement séquentielles pour un même UUID ;
- le budget describe vaut `ceil(N_uniques / 4) × 120,6 s` ; N=0 ne crée aucun
  worker ni contexte `asyncio.timeout(0)`. Les enveloppes pré-describe et
  post-describe sont indépendantes, 20 s chacune. Seule l’expiration constatée
  par `asyncio.timeout.expired()` produit une catégorie d’enveloppe ; un
  `TimeoutError` levé par l’opération dans un contexte non expiré reste une
  erreur `timeout` ordinaire, sans fausse catégorie de budget ;
- états livrés : `abilities_ok`, `abilities_empty`, `abilities_failed` ;
- B3 arbitré (D1–D10, 2026-12-31) : la référence est la décision C
  « exceptions signées + diagnostics ». Le describe cloud est propriétaire du
  fait runtime ; la persistance broker de `System.Ability` reste une observation
  distincte, avec ses consommateurs matching broker actuels. `abilities_partial` n’est pas acté sans prédicat
  mesurable et consommateur ; aucun fallback `payload.all.digest`/`control`
  n’alimente le matching ou l’activation ; `allow_unknown_abilities` est différé
  faute de consommateur et de preuve. Toute observabilité du split
  System.All/System.Ability fera l’objet d’une spec additive et versionnée
  séparée, sans matching ;
- D6/D7 livrés dans le périmètre **O3 amendé** : les exceptions signées du
  profil restent appliquées avant l’activation et le matching type-only est
  inchangé. « Ne pas masquer » signifie visibilité du `profile` compilé et de
  `describe`, pas interdiction d’activation par exception. La preuve HA
  end-to-end couvre `async_start → describe → matching → compilation →
  RuntimeContext/ready → async_add_entities → diagnostics` : empty/missing/
  invalid matched conservent brut, effectif et `abilities_unknown` visibles ;
  timeout/describe_error ne créent ni runtime, ni entité HA, ni `profile` ;
- le brut de `adapter.descriptors` pour un descripteur non matché n’est **pas
  exporté dans cet incrément**. Ce gap reste ouvert pour un cadrage
  sécurité/spécification séparé ; les diagnostics ne lisent pas
  `adapter.descriptors` ;

### Records d’exception V2 — D2-B livré

- Le compilateur schéma 4 émet les neuf clés historiques `kind`, `target`,
  `action`, `firmware`, `evidence`, `activate`, `entities`, `reason` et
  `applied`, auxquelles s’ajoutent `record_version: 2` et, conditionnellement,
  `module_validation`. Il n’émet jamais `used_by`. Pour ces records, `applied`
  est exactement le résultat booléen du filtrage firmware : matched = `true` ;
  spec valide non matchée, firmware absent ou device malformé = `false` sans
  nouvelle erreur ; spec invalide = `false` avec l’erreur stable existante.
  `reason`/`evidence` restent la provenance d’entrée et la validation tardive
  ne modifie aucun champ racine. Repairs, namespaces tardifs et recompilation
  restent hors B3 (D8) ;
- `module_validation` contient exactement `status`, `reason` et `entities`.
  Les statuts sont `error`, `partial`, `noop` et `valid` ; les raisons sont
  `null`, `module_not_declared`, `invalid_entities`, `entity_not_declared`,
  `entity_not_active` et `optional_entity_absent`. Les statuts d’entité sont
  `present`, `not_declared`, `not_active` et `optional_absent`. `error`
  conserve la première catégorie d’erreur dans l’ordre d’entrée en ignorant
  les no-ops, ainsi que tous les messages ; `partial` combine au moins une
  entité `present` et une `optional_absent` sans erreur ; `noop` ne contient
  que des `optional_absent` ; `valid` a `reason: null`. Une erreur module ou
  des `entities` invalides produit `entities: []`. Ordre et doublons sont
  conservés. `present` signifie déjà compilé avant le helper, jamais activé
  par l’exception, et `valid` est local, pas une garantie de validité globale ;
- la classification stricte partagée est : clé absente ou entier exact `1` =
  `legacy` ; entier exact `2` = `v2` ; `None`, booléens, floats, texte et toute
  autre valeur = `unknown`. Les consommateurs doivent utiliser ce discriminant,
  pas `== 2` seul ni la présence de `module_validation`. Un `unknown` éligible
  produit `exception activate '<module>': unsupported record_version` ; sur un
  chemin skippé, il ne produit aucune erreur. `CompiledProfile.__post_init__`
  ne classifie, ne migre et ne normalise rien ;
- la garantie de normalisation est limitée aux records V2 émis par le
  compilateur et aux records manuels V2 helper-traités **conformes**. Le helper
  classifie et copie tous les records avant toute validation ou affectation du
  tuple ; sur les copies V2 il retire `used_by` et tout `module_validation`
  préexistant, puis applique les gardes. Un skip ne recrée pas
  `module_validation`. Legacy absent/`1` conserve l’ancien chemin superficiel
  et ses mutations `applied`/`reason`/`used_by` ; unknown préserve ses champs.
  Pour un record manuel, `applied` absent utilise le défaut `True` sans
  synthétiser la clé et les autres valeurs conservent leur vérité Python ; une
  forme racine non conforme reste hors garantie ;
- le détachement garanti couvre les valeurs JSON-like (dict/list/tuple et
  scalaires), sans `MappingProxyType`. Les dicts stockés restent mutables : les
  consommateurs ne doivent pas modifier directement `CompiledProfile`. Hors de
  ce domaine, une erreur de `deepcopy` propage le même type et le même message
  à la création, au helper et aux diagnostics, sans repli silencieux ; le
  helper ne laisse aucune erreur ou remplacement partiel du tuple et les
  diagnostics ne retournent aucun payload ;
- `ENGINE_VERSION` reste **3.6.0** : le discriminant de lecture est
  `record_version`, pas la seule version du moteur, et aucune migration de cache
  disque n’est prévue. D2-B n’active aucun module, ne filtre aucune entité et
  n’autorise aucun nouvel usage production de `activate:`.

### Sous-appareils — rejet technique en 3.6.0

- toute présence de la clé exacte `exceptions` dans un template
  `subdevices[]` de schéma 4 est rejetée, y compris `{}`, `null` ou une
  valeur malformée, avec l’erreur stable
  `"<profile_id>: subdevice[<index>].exceptions is not supported"`. Le garde
  est placé après le contrôle `dict` et avant `requires` et les autres
  early-continue ; seul le template fautif est ignoré ;
- un `Mapping` non-`dict` conserve `malformed template`. L’index racine est
  celui de la liste YAML ; chaque appel builder utilise son index local, avec
  émission des modules puis de la racine. Les chaînes identiques ne sont pas
  dédupliquées. Les exceptions racine, les clés `x-…` et le legacy direct
  conservent leur comportement ;
- `broker_adapter.py` est inchangé : sur un ancien catalogue ou une entrée
  directe, le cloud peut créer un runtime avec les entités racine et les
  templates sains tout en exposant l’erreur dans `compile_errors`. Ce n’est
  pas un skip de runtime. Le refus amont broker et la resynchronisation du
  moteur partagé sont traités dans le cycle broker séparé ;
- D2-B a été livré ensuite dans le même moteur **3.6.0**, sans second bump ;
  son contrat de records est décrit ci-dessus. Il ne change ni le rejet des
  exceptions de sous-appareils, ni `requires_engine`, ni le schéma JSON.

### Diagnostics et suivi du chantier C

- le diagnostic expose le brut caller et l’effectif, `abilities_unknown` pour
  les profils émis par le compilateur (les constructions manuelles/mocks peuvent
  fixer le flag indépendamment), les records d’exceptions avec `record_version`,
  la sémantique `applied`/`module_validation` ci-dessus, les modules compilés
  et le rapport `describe` (source,
  tentatives, latence). Les entités/sous-appareils sont un export parcimonieux
  de quirks/capabilities non vides, pas un inventaire complet ; aucune lecture
  de `adapter.descriptors` n’est ajoutée ;
- le résumé `profile_backend` expose `catalog_signature` (statut de
  vérification) et `catalog_key_fingerprint` (empreinte de la clé) ; ces
  champs ne prouvent pas une couverture sémantique ;
- le manifeste produit par le builder du runtime broker actuel est construit
  sans `coverage_hash` ; aucun hash de couverture n’est calculé ou vérifié
  dans ce chemin. Le calcul, la
  vérification et les gates de couverture sémantique restent le chantier C
  ouvert (A4/S4-7), dont la cible est documentée côté broker dans
  `COVERAGE-MATRIX.md` ;
- une exception inutilisée ou un namespace `unknown` est signalé, sans spam.

## Persistance d’état

- Les valeurs brutes du runtime sont sauvegardées dans le Store HA
  (`meross_local_cloud.runtime_state`), de façon différée et à l’arrêt propre,
  uniquement pour une génération dont le commit est engagé. Aucune écriture
  Store n’a lieu pour une génération tentative, y compris lors d’un `async_stop`
  ou d’une sauvegarde différée ; le drapeau est revérifié après `SAVE_DELAY`.
  Les demandes pré-commit sont coalescées puis rejouées une seule fois après le
  commit, sans perte ni double rejeu. À l’arrêt, la save différée est annulée et
  attendue avant tout autre cleanup et avant la décision de persistance. Les
  drapeaux `stopping` et `generation_abandoned` interdisent également toute
  nouvelle demande et toute écriture différée pendant le cleanup, y compris
  depuis un listener ; une erreur de rejeu post-commit est isolée et ne supprime
  pas `_notify_ready()`.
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

## Génération, commit et publication

- Les phases pré-describe, describe et post-describe ont des enveloppes
  indépendantes. Les appels `_sync_unsupported_issues()`, `_start_schedulers()`
  et `_async_sync_profile_updates()` restent pré-commit et hors de l’enveloppe
  post-describe mesurée. Leur échec produit un rollback mémoire et le retry
  global PR #96, jamais le chemin dégradé post-commit. Le rollback positionne
  `state="error"` (ou `stopped` pour un stop) avant son premier `await` ;
- le rollback D11-A est limité à la mémoire de l’adapter : notifications, MQTT,
  unbind, issues et callbacks peuvent laisser des résidus externes documentés,
  sans atomicité externe revendiquée. Les rapports describe terminés survivent
  au rollback global ordinaire comme dernières observations ; les entrées
  incomplètes sont retirées et aucun résultat n’est fabriqué pour un worker
  interrompu. `_start_in_progress`, pris sans `await` à l’entrée d'`async_start()`
  et relâché dans `finally`, sérialise tout le cycle public de probe, rollback et
  commit ; `start_background()` et `_launch_start()` respectent la même garde.
  `_active_start_task` permet à `async_stop()` d’annuler et d’attendre aussi un
  `async_start()` direct non porté par `_task`. Des contrôles après les phases et
  dans `_commit_generation()` refusent toute continuation quand `stopping` ou
  `generation_abandoned` est vrai, même si la cancellation est avalée. Une garde
  de rollback refuse aussi les appels pendant le cleanup et le drapeau publié est
  revérifié après l’`await` : un probe déjà autorisé ne peut pas committer pendant
  le rollback d’un autre cycle, et un rollback commencé avant un commit ne peut
  jamais effacer la génération nouvellement publiée ;
- `_async_probe()` sort de son contexte de timeout post-describe avant ces
  effets pré-commit. Son retour est suivi directement par le commit synchrone,
  sans `await` ni sortie de contexte résiduelle. Les tâches scheduler et
  notification créées dans ce segment ne s’exécutent qu’avec
  `_generation_published=True` ;
- `_generation_published` est propre à chaque instance, faux à la construction,
  et signifie « commit engagé », pas « tous les callbacks ont réussi ». Une fois
  engagé, il n’est jamais repassé à faux : le rollback après commit est interdit,
  et ni un stop ni un appel refusé ne le réinitialisent ; seul un nouvel adapter
  créé par le reload de l’entrée repart à faux. Les gardes
  couvrent `start_background`, `async_start`, `_launch_start` et le callback de
  retry avant toute mutation ou création de tâche ;
- après le commit, les exceptions de listeners déjà contenues par
  `_notify_ready()`/`_notify_changed()` restent best-effort. Toute autre erreur
  d’une étape `ready`, `catalog_watch` ou `changed` préserve la génération et
  les ressources, continue les étapes suivantes best-effort, conserve la
  première catégorie stable et laisse `state="connected"` explicitement dégradé
  avec `last_error="publication degraded after commit: <step>; reload required"`.
  Il n’y a ni rollback, ni retry automatique, ni `state="error"` terminal après
  commit : un reload de l’entrée est requis.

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
| timeout pré-describe, describe ou post-describe | rollback mémoire pré-commit, nettoyage des tâches/transport et retry global PR #96 |
| erreur de publication après commit | génération conservée, `connected` dégradé avec catégorie stable, aucun retry automatique ; reload requis |
| appareil hors ligne | entités indisponibles, retour automatique |
| nouveau device | reload automatique de l’entrée |
| reconnexion MQTT | rafale `devList` à 0/5/15/30 s, invalidation P3, refresh schedulers |

## Critères d’acceptation

- INT-CAT-001, INT-MATCH-001, INT-RUNTIME-001, INT-SCHED-001.
- Tests unitaires et fonctionnels correspondants dans
  [TRACEABILITY](../testing/TRACEABILITY.md).
