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
- en schéma 4 : abilities brutes/effectives, source, tentatives, latence,
  exceptions appliquées avec `reason`/`evidence`/`firmware`, modules et
  capabilities actifs, statut de couverture ;
- le hash de couverture vérifié et l’état de la signature.

## Règles

- Aucune donnée d’un appareil ou d’un profil ne doit être modifiable depuis les
  diagnostics.
- Les erreurs de catalogue ne doivent jamais exposer la clé privée de signature.
- Les réparations ne contiennent que nom, UUID et type d’appareil.

## Critères d’acceptation

- INT-SEC-001, INT-DIAG-001.
- Tests : `test_log_redaction.py`, `test_diagnostics.py`,
  `test_setup_tls.py`, `test_tls.py`.
