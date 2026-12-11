#!/bin/sh
set -e

# Sans SECRET_KEY (fichier .env), une clé aléatoire est générée ici, une seule fois, pour que
# les deux workers gunicorn signent les jetons avec la même clé. Elle change à chaque
# démarrage du conteneur : les utilisateurs doivent alors se reconnecter.
if [ -z "${SECRET_KEY:-}" ]; then
    SECRET_KEY=$(python -c 'import secrets; print(secrets.token_hex(32))')
    export SECRET_KEY
    echo "SECRET_KEY is not set: using a random key, sessions end when the container restarts"
fi

# crée ou met à niveau le schéma, puis sert l'API
flask --app api init-db

# Pas de journal d'accès gunicorn : nginx journalise déjà chaque requête avec la vraie IP
# du client, un second journal créerait des doublons dans Wazuh avec l'IP de nginx.
# --no-control-socket : la socket de contrôle de gunicorn (inutile ici) se crée dans le
# dossier personnel, que l'utilisateur système n'a pas.
exec gunicorn --bind 0.0.0.0:8000 --workers 2 --no-control-socket 'api:create_app()'
