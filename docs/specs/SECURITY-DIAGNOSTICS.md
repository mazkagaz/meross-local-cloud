# Spécification — sécurité et diagnostics

## Transport et secrets

- HTTPS obligatoire vers le broker ; vérification de chaîne et du nom d’hôte
  selon le certificat épinglé.
- Le token et la clé MQTT ne sont jamais journalisés en clair.
- Le broker ne stocke que le hash SHA-256 du token ; à la
  réauthentification, l’ancien token est révoqué (au mieux, avec
  signalement si l’échec) et le **mot de passe n’est jamais stocké** par
  l’intégration.
- Les journaux pseudonymisent UUID, MAC, IP, emails et secrets.
- L’user-agent personnalisé ne doit pas contenir de secret.

## Diagnostics

Le téléchargement des diagnostics contient :

- version de l’intégration ;
- endpoint HTTP/MQTT et options non sensibles ;
- identifiants de session stockés expurgés (`token`, `key`, `issued_on`,
  `user_email`, `user_id`) ; le mot de passe n’étant pas stocké, `password`
  est tout de même expurgé défensivement s’il apparaissait ;
- expiration du token de session (`session.expires_at`,
  `session.idle_expires_at` : ISO 8601 UTC, ou `null` si inconnu) ;
- CA, empreinte, validité, certificat serveur ;
- appareils issus de `devList` et état ONLINE/OFFLINE ;
- résumé du backend profils et compteurs ;
- en schéma 4 : brut caller/effectif, `abilities_unknown`, source, tentatives,
  latence, records d’exceptions avec `reason`/`evidence`/`firmware`/`applied`,
  `record_version` et `module_validation` conditionnel, modules compilés et
  quirks/capabilities non vides ;
- `profile_backend.catalog_signature` et
  `profile_backend.catalog_key_fingerprint` : statut de signature et empreinte
  de clé du catalogue, sans preuve de couverture sémantique ;
- couverture sémantique : non calculée ni vérifiée dans ce chemin ; le
  manifeste produit par le builder du runtime broker actuel est construit
  sans `coverage_hash`.
  Les champs additifs éventuellement recopiés dans
  `profile_backend.engine_manifest` ne constituent pas une validation. Le
  chantier C (A4/S4-7) reste ouvert ; la validation de forme et les gates
  locaux d’un rapport ne comparent pas ce rapport aux sources et ne prouvent
  pas la couverture ;

### Observabilité describe (B1 + B2)

Chaque appareil effectivement probé porte un objet `describe` lorsqu’un
rapport existe, au même niveau que `clock` et `profile`. Cet export additif est
indépendant du runtime compilé : un appareil failed ou non matché est donc
visible, et les champs A2 de `profile` restent inchangés. Sans rapport, la clé
`describe` est omise.

L’objet contient exactement cinq champs :

- `abilities_state` : `abilities_ok`, `abilities_empty` ou `abilities_failed` ;
  `empty` exige un mapping `ability` présent et vide, tandis qu’un mapping
  absent ou malformed donne `failed` ;
- `source` : `ability` si un mapping exploitable est présent, `null` sinon ;
- `attempts` : nombre d’appels `async_describe` de haut niveau dans le probe
  courant, reset à chaque probe — de un à quatre en B2, sans compter les trames
  internes System.All/System.Ability de `async_identify()` ;
- `latency_ms` : durée totale du workflow appareil mesurée avec une horloge
  monotone, retries et attentes de backoff/jitter inclus, en millisecondes
  entières ;
- `error_category` : toujours présent, `null` pour ok/empty et après un succès
  obtenu au retry ; en échec final, catégorie stable du dernier échec :
  `timeout`, `describe_error`, `ability_missing` ou `ability_invalid`.

Aucun payload MQTT brut ni texte d’exception n’est exporté. L’état failed est
une observation et ne change pas le matching : un échec de l’appel laisse
l’appareil hors du matching actuel, tandis qu’un descripteur retourné avec
ability absente/malformed conserve son traitement actuel.

Le rapport est réinitialisé à chaque nouveau probe et supprimé à l’arrêt, au
forget et à l’unbind. Au reconnect MQTT sans nouveau describe, la dernière
mesure est conservée : elle décrit la dernière tentative terminée, pas une
preuve de fraîcheur MQTT. Lors d’un rollback global pré-commit, les rapports
terminés restent disponibles comme dernières observations et les entrées
incomplètes sont supprimées ; le probe suivant les réinitialise. Un échec final
ne lance pas de retry individuel infini en arrière-plan : le rapport failed est
conservé jusqu’au prochain probe et le retry global de startup PR #96 reste
inchangé.

Le résumé `profile_backend` expose `generation_published`. Ce booléen signifie
que le commit de la génération est engagé, pas que tous les callbacks de
publication ont réussi. Après le commit, une erreur des étapes `ready`,
`catalog_watch` ou `changed` conserve la génération et ses ressources, laisse
l’adapter en `connected` dégradé avec la première catégorie stable
`publication degraded after commit: <step>; reload required`, et ne déclenche
ni rollback ni retry automatique : un reload de l’entrée est requis. Les
exceptions déjà contenues par les listeners `ready` conservent leur comportement
best-effort et ne renseignent pas `last_error`. Une erreur du rejeu de
sauvegarde est enregistrée comme dégradation `ready` mais ne supprime pas la
publication `_notify_ready()`.

### Frontière abilities et exceptions (D6/D7)

Le payload A2/D6/D7 est préservé additivement. `profile` n’est présent que
lorsqu’un runtime compilé existe ; les diagnostics ne lisent pas
`adapter.descriptors` et n’ajoutent aucune clé de descripteur brut. Le brut
d’un descripteur stocké mais non matché reste donc non exporté dans cet
incrément : ce gap est explicitement différé, non résolu.

Pour les profils émis par le compilateur, `abilities_unknown` enregistre que le
compilateur a reçu `abilities=None`. Les constructions manuelles et mocks
peuvent fixer ce champ indépendamment ; `__post_init__` ne garantit pas leurs
types. Le brut est une entrée caller figée avant exceptions, pas nécessairement
un fait device-reported. L’effectif est l’ensemble utilisé après exceptions.

**Records V2 (D2-B).** Les records émis par le compilateur contiennent les neuf
clés historiques, `record_version: 2` et conditionnellement
`module_validation`, jamais `used_by`. Pour ces records, `applied` est uniquement
le résultat du filtrage firmware ; `reason`/`evidence` restent la provenance
d’entrée et la validation tardive ne modifie pas les champs racine.
`module_validation` contient exactement `status`, `reason` et `entities`, avec
les statuts `error`/`partial`/`noop`/`valid` et les statuts d’entité
`present`/`not_declared`/`not_active`/`optional_absent`. Son agrégation, ses
raisons et ses limites sont normées dans `BACKEND-PROFILE.md` : il décrit une
validation locale, ni un support matériel, ni une activation effective, ni la
validité globale du profil.

Les consommateurs classifient strictement le record : clé absente ou entier
exact `1` = legacy, entier exact `2` = V2, toute autre valeur = unknown. Ils ne
doivent utiliser ni `== 2` seul ni la présence de `module_validation` comme
discriminant. `ENGINE_VERSION` reste **3.6.0**, sans second bump ; le
discriminant de lecture est `record_version` et aucune migration de cache n’est
prévue. ACT-03-R2 est aligné : un module inactif reste une erreur, y compris
pour une entité optionnelle absente, sans activation réelle ni filtrage.

L’export diagnostics est observationnel et préserve le contenu. Pour un record
manuel V2 exporté directement, un `used_by` ou un `module_validation`
préexistant est donc conservé : sa présence ne prouve ni producteur ni
conformité. La garantie de normalisation couvre seulement les V2 compilés et
les manuels V2 helper-traités conformes ; pour un export direct, legacy,
unknown ou une forme racine non conforme, l’absence de `module_validation` ne
permet aucune inférence. Les V2 sont copiés en profondeur, tandis que
legacy/unknown conservent l’export superficiel `dict(record)` et son aliasing de
compatibilité. Ce détachement couvre les valeurs JSON-like ; il ne rend pas les
dicts stockés immuables et aucune mutation depuis le payload n’est autorisée.
Une erreur de `deepcopy` propage le même type/message et aucun payload n’est
retourné. D4 reste ouvert : aucune projection JSON ou redaction value-aware
n’est ajoutée ici.

Les exports `entities`/`subdevices` restent parcimonieux : seuls les
quirks/capabilities non vides sont présents, ce qui ne constitue pas un
inventaire complet des entités.

Le suivi sécurité séparé devra définir le domaine des items, la sérialisabilité
JSON, la redaction et la sémantique de présence avant tout nouvel export. Le
tri actuel de l’adapter ne valide pas les items comme namespaces textuels et
`async_redact_data()` ne redacterait pas les scalaires d’une liste ; aucune
redaction value-aware, projection JSON ou grammaire de namespace n’est improvisée
dans cet incrément. La preuve HA end-to-end et ses limites sont documentées
dans `BACKEND-PROFILE.md`.

D6/D7 sont livrés dans le périmètre **O3 amendé** : visibilité du `profile`
compilé et de `describe`, sans interdiction d’activation par exception signée
ni changement de matching.

`abilities_partial`, le fallback digest et `allow_unknown_abilities` ont été
arbitrés dans B3 (D1–D10) : le sous-objet `describe` reste limité aux cinq
champs et aux trois états documentés ci-dessus ; aucun fallback
`payload.all.digest` ou `control` n’alimente le matching ou l’activation, et
`allow_unknown_abilities` est différé. Le describe cloud est propriétaire du
fait runtime de référence ; la persistance broker conserve ses consommateurs
matching actuels. Toute observabilité additionnelle du split
System.All/System.Ability fera l’objet d’une spec additive et versionnée
séparée, sans matching. Les détails sont dans `BACKEND-PROFILE.md`.
Le retry/timing/parallélisme B2 est livré et sa politique chiffrée est détaillée
dans `BACKEND-PROFILE.md`.

## Règles

- Aucune donnée d’un appareil ou d’un profil ne doit être modifiée depuis les
  diagnostics. Le détachement V2 et l’aliasing superficiel legacy/unknown ne
  sont pas une autorisation de mutation du payload ou de `CompiledProfile`.
- Les erreurs de catalogue ne doivent jamais exposer la clé privée de signature.
- Les réparations ne contiennent que nom, UUID et type d’appareil.

## Critères d’acceptation

- INT-SEC-001, INT-DIAG-001.
- Tests : `test_log_redaction.py`, `test_diagnostics.py`,
  `test_setup_tls.py`, `test_tls.py`.
