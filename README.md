[![CI](https://github.com/CubicPotato/Cyberlab/actions/workflows/ci.yml/badge.svg)](https://github.com/CubicPotato/Cyberlab/actions/workflows/ci.yml) [![Python](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)

**CyberLab** — Environnement Docker pédagogique pour tests de sécurité et monitoring

Ce dépôt contient une collection de services Docker destinés à construire un laboratoire d'exercices (CyberLab) :

- Une API Flask (service `app`) : comptes avec rôles (`user` / `admin`), jetons d'accès, catalogue de produits avec recherche, notes privées et administration des comptes. Chaque événement de sécurité (connexion, accès refusé, changement de rôle...) est journalisé pour Wazuh.
- Une page web (« CyberLab Shop ») qui utilise toute l'API, servie par un reverse-proxy `nginx` qui transmet `/api/` vers l'API.
- Un service `db` PostgreSQL dont le schéma et les données de démonstration sont créés par l'API.
- Un conteneur `kali` (image Kali Linux) pour simuler une machine d'attaque, enfermé dans le réseau isolé `star_wars` (ni Internet, ni réseau local), accessible en SSH depuis un autre poste.
- Un dossier `monitoring/` proposant un déploiement Wazuh (stack de surveillance) en mode single-node, avec des décodeurs et des règles de détection propres au laboratoire.

Ce README présente l'architecture, l'installation (en local ou sur un serveur), l'utilisation et les tests du projet.

## Table des matières
- [Architecture](#architecture)
- [Prérequis](#prérequis)
- [Démarrage rapide (Docker)](#démarrage-rapide-docker)
- [Déploiement sur un serveur](#déploiement-sur-un-serveur)
- [Monitoring (Wazuh)](#monitoring-wazuh)
- [Règles de détection](#règles-de-détection)
- [Mode vulnérable (failles volontaires)](#mode-vulnérable-failles-volontaires)
- [Utiliser la machine Kali](#utiliser-la-machine-kali)
- [Endpoints API](#endpoints-api)
- [Développement local (API)](#développement-local-api)
- [Tests](#tests)
- [Intégration continue](#intégration-continue)
- [Sécurité et limites connues](#sécurité-et-limites-connues)
- [Structure du dépôt](#structure-du-dépôt)
- [Pistes d'amélioration](#pistes-damélioration)

## Architecture

Le fichier de composition principal est [compose.yaml](compose.yaml). Il définit 4 services (`app`, `nginx`, `db`, `kali`), 2 réseaux et 3 volumes.

| Service | Réseau(x) | Port publié sur l'hôte | Rôle |
|---------|-----------|------------------------|------|
| `nginx` | `monitoring_network`, `star_wars` (attack) | `127.0.0.1:8080 → 80` | Seul point d'entrée web : sert la page et proxifie `/api/` vers `app:8000` |
| `app`   | `monitoring_network` | aucun | API Flask servie par `gunicorn`, écoute sur `8000` en interne |
| `db`    | `monitoring_network` | aucun | PostgreSQL 18, écoute sur `5432` en interne |
| `kali`  | `star_wars` (attack) uniquement | aucun (SSH via `docker exec`) | Machine d'attaque : ne voit que `nginx`, ni Internet ni le réseau local |

| Réseau | Nom Docker | Contenu |
|--------|------------|---------|
| `monitoring` | `monitoring_network` | `nginx`, `app`, `db` et la stack Wazuh (voir [Monitoring](#monitoring-wazuh)) |
| `attack` | `star_wars` | `kali` et `nginx`. Réseau **interne** : rien n'en sort (voir [Isolement de Kali](#isolement-de-kali)) |

| Volume | Usage |
|--------|-------|
| `postgres_data` | Données PostgreSQL |
| `kali_home` | Dossier `/root` de Kali (scripts, historique, clé d'hôte SSH), conservé quand le conteneur est recréé |
| `nginx_logs` (`cyberlab_nginx_logs`) | Logs nginx |

Les ports de l'API (`8000`) et de PostgreSQL (`5432`) ne sont **volontairement pas publiés** sur l'hôte : l'API n'est joignable qu'à travers `nginx`, et la base uniquement depuis le réseau interne. Cela garantit que le seul chemin d'attaque depuis Kali passe par `nginx`, là où le trafic est journalisé et surveillé par Wazuh.

Les ports publiés (`nginx` et ceux de la stack Wazuh) sont liés par défaut à `127.0.0.1` : sur un serveur, rien n'est exposé sur Internet et on y accède par un tunnel SSH (voir [Déploiement sur un serveur](#déploiement-sur-un-serveur)). Les variables `NGINX_BIND` et `DASHBOARD_BIND` permettent de changer ce comportement. Kali n'a aucun port publié.

Diagramme d'architecture (Mermaid)

```mermaid
graph LR

    subgraph attack["attack network"]
        KALI[Kali container]
        NGNX["nginx"]
    end

    subgraph internal["monitoring network"]
        NGNX2["nginx"]
        APP["App"]
        site["index"]
        API["Flask"]
        DB["PostgreSQL"]
        MON["Wazuh"]
    end

    KALI -->|Attaque| NGNX
    NGNX -. Même conteneur .- NGNX2
    NGNX2 -->|Reverse proxy| APP
    APP ---| HTML | site
    site --> | NEGOCIATION | API
    API --> | REPONSE | site
    API -->|SQL| DB
    DB --> |CHECK| API

    MON -->|Monitoring| NGNX2
    MON -->|Événements de sécurité| API
    KALI -. bloqué .-x OUT["Internet, box, réseau local"]

    style internal fill:#457FD6,stroke:#1565c0,stroke-width:4px,color:#000
    style attack fill:#AD2B3E,stroke:#b71c1c,stroke-width:4px,color:#000
    linkStyle 1 stroke:red,stroke-width:3px,stroke-dasharray: 8 4
```

## Prérequis
- Docker / Docker Compose v2 (Docker Desktop sous Windows/macOS, Docker Engine sous Linux)
- (Optionnel) Python 3.12 pour exécuter l'API ou les tests en local sans conteneurs
- Pour Wazuh : au moins 4 Go de RAM disponibles pour Docker ; 8 Go conseillés pour l'ensemble du laboratoire

## Démarrage rapide (Docker)

1. Copier le fichier d'environnement exemple et ajuster les variables si besoin, en particulier `SECRET_KEY` (à générer avec `openssl rand -hex 32`). Laissée vide, une clé aléatoire est générée à chaque démarrage du conteneur `app` : les jetons ne peuvent pas être forgés, mais les utilisateurs doivent se reconnecter après chaque redémarrage.

```
cp .env.example .env
```

2. Construire et lancer l'ensemble du laboratoire (depuis la racine du dépôt) :

```
docker compose up --build -d
```

3. Accès :
- Application : `http://localhost:8080` (compte par défaut : `admin` / `12345`, modifiable avec `ADMIN_PASSWORD`)
- API : `http://localhost:8080/api/...` (via `nginx`)

Au démarrage, le conteneur `app` exécute `flask --app api init-db` avant de lancer `gunicorn` :

- création des tables `users`, `notes` et `products` ;
- création du compte `admin` s'il n'existe pas, avec le mot de passe `ADMIN_PASSWORD`. Un compte `admin` existant n'est jamais modifié : il garde son mot de passe et son rôle ;
- données de démonstration : un catalogue de produits et deux comptes `alice` et `bob` avec quelques notes (leurs mots de passe sont aléatoires) ;
- mise à niveau automatique d'une base créée par l'ancienne version du projet : ajout de la colonne `role` (l'ancien compte `admin` devient administrateur) et hachage des mots de passe stockés en clair.

Pour arrêter et supprimer les conteneurs :

```
docker compose down          # conserve les données PostgreSQL et le dossier /root de Kali
docker compose down -v       # supprime aussi les volumes (la base sera recréée au prochain démarrage)
```

## Déploiement sur un serveur

L'objectif : faire tourner le laboratoire et Wazuh sur un serveur Linux, puis, depuis son propre PC, ouvrir un shell sur Kali, utiliser l'application et suivre les alertes dans le dashboard Wazuh. Rien n'est exposé sur Internet : tout passe par le SSH du serveur.

### 1. Sur le serveur

```
git clone https://github.com/CubicPotato/Cyberlab.git
cd Cyberlab
cp .env.example .env
```

Dans `.env`, renseigner au moins :

- `SECRET_KEY` : résultat de `openssl rand -hex 32` ;
- `POSTGRES_PASSWORD` et `ADMIN_PASSWORD` ;
- `KALI_SSH_PUBKEY` : la clé **publique** du PC depuis lequel tu te connecteras, entre guillemets (contenu de `~/.ssh/id_ed25519.pub`, voir l'étape 2).

Puis lancer le laboratoire, **avant** Wazuh (Wazuh se branche sur le réseau créé par le laboratoire) :

```
docker compose up --build -d

# Wazuh (voir la section Monitoring pour le détail et la génération des certificats)
echo "vm.max_map_count=262144" | sudo tee /etc/sysctl.d/99-wazuh.conf
sudo sysctl --system
cd monitoring
cp .env.example .env          # changer les mots de passe
cd single-node && docker compose -f generate-indexer-certs.yml run --rm generator && cd ..
docker compose -f docker-compose.monitoring.yml up --pull always -d
```

### 2. Sur le PC

Créer une clé SSH si besoin (`ssh-keygen -t ed25519`), puis ajouter ceci dans `~/.ssh/config` (`C:\Users\<toi>\.ssh\config` sous Windows) :

```
Host cyberlab
    HostName 203.0.113.10              # adresse du serveur
    User moi                           # ton utilisateur sur le serveur
    LocalForward 8080 127.0.0.1:8080   # application
    LocalForward 8443 127.0.0.1:443    # dashboard Wazuh

Host cyberlab-kali
    User root
    ProxyCommand ssh -o ClearAllForwardings=yes cyberlab docker exec -i cyberlab-kali nc 127.0.0.1 22
    HostKeyAlias cyberlab-kali
```

Utilisation :

- `ssh cyberlab` ouvre une session sur le serveur et les tunnels ; tant qu'elle reste ouverte : application sur `http://localhost:8080`, dashboard Wazuh sur `https://localhost:8443` ;
- `ssh cyberlab-kali` ouvre un shell root sur Kali. Kali n'ayant aucun port réseau, la connexion SSH passe par `docker exec` sur le serveur : il faut que ton utilisateur du serveur puisse lancer `docker` sans `sudo` (groupe `docker`). Cette entrée fonctionne aussi avec l'extension Remote-SSH de VS Code.

À la première connexion, `ssh` affiche l'empreinte de la clé d'hôte de Kali. Pour la comparer, elle est écrite au démarrage dans les logs du conteneur :

```
ssh cyberlab "docker logs cyberlab-kali 2>&1 | grep SHA256"
```

Cette clé est créée au premier démarrage et rangée dans le volume `kali_home` : elle ne change ni quand le conteneur est recréé, ni quand l'image est reconstruite. Elle ne change qu'après suppression du volume (`docker compose down -v`) ; il faut alors oublier l'ancienne avec `ssh-keygen -R cyberlab-kali`.

Sans clé dans `KALI_SSH_PUBKEY`, le SSH de Kali est désactivé ; on peut toujours passer par le serveur : `ssh -t cyberlab docker exec -it cyberlab-kali bash`.

> Pour exposer directement un service (par exemple `NGINX_BIND=0.0.0.0`), attention : les ports publiés par Docker contournent les règles `ufw` de l'hôte. Le SSH de Kali n'accepte que les clés, jamais les mots de passe, et n'écoute que sur `127.0.0.1` à l'intérieur du conteneur.

## Monitoring (Wazuh)

Le dossier [monitoring/](monitoring) contient une stack Wazuh 4.14.3 séparée (manager, indexer, dashboard et un agent).

**Ordre de démarrage :** la stack Wazuh se branche sur le réseau `monitoring_network` déclaré comme `external`. Ce réseau est créé par le [compose.yaml](compose.yaml) principal : **il faut donc lancer le laboratoire principal avant Wazuh**.

1. (Linux uniquement) Augmenter `vm.max_map_count`, nécessaire à l'indexer (voir [Déploiement sur un serveur](#1-sur-le-serveur) pour le rendre permanent) :

```
sudo sysctl -w vm.max_map_count=262144
```

2. Préparer les variables d'environnement :

```
cd monitoring
cp .env.example .env
```

3. Générer les certificats TLS (une seule fois). Ils sont écrits dans `monitoring/single-node/config/wazuh_indexer_ssl_certs/` et ne sont pas versionnés (`*.pem` / `*.key` sont dans le `.gitignore`) :

```
cd single-node
docker compose -f generate-indexer-certs.yml run --rm generator
cd ..
```

4. Lancer la stack :

```
docker compose -f docker-compose.monitoring.yml up --pull always -d
```

5. Ouvrir le dashboard : `https://localhost` (port 443, certificat auto-signé ; `https://localhost:8443` à travers le tunnel SSH). Les identifiants sont ceux de `INDEXER_USERNAME` / `INDEXER_PASSWORD` dans `monitoring/.env`. Le premier démarrage prend environ une minute.

Les ports de la stack (dashboard 443, indexer 9200, manager 1514, 1515, 514/udp et 55000) sont liés à `127.0.0.1` : l'agent communique avec le manager par le réseau Docker et n'en a pas besoin. `DASHBOARD_BIND` / `DASHBOARD_PORT` (dans `monitoring/.env`) changent l'adresse et le port du dashboard.

**Fonctionnement :** l'agent Wazuh lit les logs JSON des conteneurs Docker (`/var/lib/docker/containers/*/*-json.log`) et écoute les événements Docker (`docker-listener`). Le [compose.yaml](compose.yaml) impose le pilote de logs `json-file` à `app` et `nginx`, avec rotation (3 fichiers de 10 Mo), quel que soit le pilote par défaut du démon Docker : avec le pilote `local` (format binaire), Wazuh ne verrait aucun de leurs logs. Deux décodeurs personnalisés ([local_decoder.xml](monitoring/wazuh-manager/decoders/local_decoder.xml)) analysent ces lignes :

- `web-accesslog-docker` extrait l'IP source, la méthode, l'URL et le code de retour des logs d'accès nginx. Les règles web natives de Wazuh s'appliquent donc au trafic du laboratoire ;
- `cyberlab-api` extrait les champs des événements de sécurité écrits par l'API (voir [Journal de sécurité](#journal-de-sécurité)).

Les règles du laboratoire sont dans [local_rules.xml](monitoring/wazuh-manager/rules/local_rules.xml) et décrites dans la section suivante. Après une modification des décodeurs ou des règles, redémarrer le manager :

```
docker compose -f docker-compose.monitoring.yml restart wazuh.manager
```

Pour vérifier toute la chaîne nginx → agent → manager, une requête vers `/wazuh-chain-test-987656` doit lever l'alerte de test 100102 (niveau 10) :

```
curl http://localhost:8080/wazuh-chain-test-987656
```

> L'agent monte `docker.sock`, `/etc` et `/var/log` de l'hôte en lecture seule. Ces chemins correspondent à un hôte Linux. Sous Docker Desktop (Windows/macOS), ils désignent la VM Linux de Docker Desktop, pas le système hôte.

## Règles de détection

Dans le dashboard, les alertes du laboratoire se retrouvent dans *Threat Hunting* (ou *Discover* sur l'index `wazuh-alerts-*`) avec le filtre `rule.groups: cyberlab`. Le manager n'enregistre que les alertes de niveau 3 ou plus.

### Règles CyberLab

| Règle | Niveau | Déclencheur |
|-------|--------|-------------|
| 100102 | 10 | Requête vers `/wazuh-chain-test-987656` (test de la chaîne) |
| 100110 | 6 | Requête nginx dont le User-Agent est celui d'un outil de scan (scripts HTTP de nmap, sqlmap, Nikto, gobuster, feroxbuster, ffuf, wfuzz, Hydra, WhatWeb...) |
| 100111 | 10 | 20 requêtes de ce type en 60 s depuis la même IP : scan en cours |
| 100112 | 7 | Recherche de fichiers sensibles ou d'interfaces classiques (`/.env`, `/.git/`, `/wp-admin`, `/phpmyadmin`, `*.bak`, `*.sql`...) |
| 100201 | 3 | Connexion réussie à l'API |
| 100202 | 5 | Échec de connexion sur `/api/login` |
| 100203 | 5 | Identifiants HTTP Basic ou jeton invalide (signature fausse) refusés sur une route protégée. Un jeton simplement expiré (`token_expired`) ne déclenche pas d'alerte |
| 100204 | 10 | 8 échecs d'authentification en 60 s depuis la même IP : bruteforce (MITRE T1110) |
| 100205 | 13 | Connexion réussie depuis une IP qui vient de déclencher 100204 : compte probablement compromis |
| 100210 | 6 | Accès refusé : route d'administration appelée par un non-admin, ou note d'un autre utilisateur |
| 100211 | 10 | 5 accès refusés en 120 s depuis la même IP : énumération ou tentative d'élévation de privilèges |
| 100220 | 3 | Création d'un compte |
| 100221 | 8 | 5 comptes créés en 120 s depuis la même IP |
| 100222 | 10 | Changement de rôle d'un compte (MITRE T1098) |
| 100223 | 8 | Suppression d'un compte |
| 100224 | 4 | Ajout ou suppression d'un produit du catalogue |

### Règles natives de Wazuh utiles

| Règle | Niveau | Déclencheur |
|-------|--------|-------------|
| 31101 | 5 | Réponse 4xx de nginx (dont les 404 : nginx renvoie un vrai 404 pour un chemin inconnu) |
| 31151 | 10 | 14 réponses 4xx en 90 s depuis la même IP : énumération de répertoires |
| 31103 / 31106 | 7 / 6 | Injection SQL dans l'URL ; 31106 si le serveur a répondu 200 |
| 31104 | 6 | Attaque web courante dans l'URL (traversée de répertoires `../`, octets nuls...) |
| 31105 | 6 | XSS dans l'URL |

### Ce que voit Wazuh

| Activité depuis Kali | Alertes attendues |
|----------------------|-------------------|
| Scan du serveur web avec les scripts HTTP de nmap ou un scanner web | 100110, puis 100111 |
| Énumération de répertoires avec une liste de mots | 31101, puis 31151 ; 100110 / 100111 si l'outil est reconnu ; 100112 sur les chemins sensibles |
| Série de mots de passe sur `/api/login` | 100202, puis 100204 ; 100205 si une tentative finit par réussir |
| Avec un compte `user` : appels aux routes `/api/admin/...` ou lecture des notes des autres | 100210, puis 100211 |
| Création de comptes à la chaîne | 100220, puis 100221 |
| Injection dans le paramètre `?q=` de la recherche | 31103 / 31106 |
| Avec un compte admin : promotion ou suppression de comptes | 100222, 100223 |

> nginx ne journalise pas les corps de requête : une charge envoyée dans le JSON d'un `POST` n'est pas analysée par les règles web. Elle n'apparaît qu'à travers les événements de l'API (échec de connexion, accès refusé...). Les paramètres d'URL, eux, sont analysés.

Vérification rapide depuis Kali (après l'avoir rejoint en SSH ou avec `docker exec`) :

```
# alerte 100204 (bruteforce) au 8e échec
for i in $(seq 1 8); do
  curl -s -o /dev/null -X POST -H "Content-Type: application/json" \
       -d '{"login":"admin","password":"wrong"}' http://nginx/api/login
done
```

Les décodeurs et les règles se testent aussi sans générer de trafic, avec `wazuh-logtest` (voir [Tests](#tests)).

## Mode vulnérable (failles volontaires)

Par défaut, l'application est **durcie** : c'est un lab de *détection*, pas d'exploitation (voir
[Sécurité et limites connues](#sécurité-et-limites-connues)). Pour l'entraînement à l'attaque, des
**failles volontaires** s'ouvrent une par une via des variables d'environnement, **toutes
désactivées par défaut**. À n'utiliser que dans ce lab isolé, jamais sur un vrai service.

Activer une faille : mettre son drapeau à `1` dans le `.env`, puis reconstruire les services
concernés :

```
docker compose up -d --build app nginx
```

Au démarrage, l'API journalise un avertissement listant les failles actives
(`CyberLab en MODE VULNÉRABLE (lab) — failles actives : ...`).

| Drapeau (`.env`) | Faille | Où | Exploitation | Détection attendue |
|---|---|---|---|---|
| `VULN_SQLI` | Injection SQL sur la recherche | `GET /api/products?q=` | `sqlmap -u "http://<cible>/api/products?q=x" --batch` | 31103 / 31106 |
| `VULN_IDOR` | Référence directe non contrôlée : notes d'autrui | `GET`/`DELETE /api/notes/<id>` | énumération des id avec un compte `user` | — |
| `VULN_PRIVESC` | Mass assignment : rôle lu dans le corps de l'inscription | `POST /api/register` avec `{"login","password","role":"admin"}` | compte admin créé directement | 100222 |
| `VULN_WEAK_CREDS` | Compte à mot de passe faible | compte `demo` / `password123` | `hydra` + rockyou sur `POST /api/login` | 100204 puis **100205** |
| `VULN_EXPOSED_FILES` | Fichiers sensibles leurres servis par nginx | `/.env`, `/.git/HEAD`, `/.git/config`, `/backup.sql` | `gobuster`/`feroxbuster` puis lecture | 100112 |

Précisions :

- **`VULN_WEAK_CREDS`** : le compte faible est (ré)appliqué à chaque `init-db` (au démarrage du
  conteneur `app`), donc changer le drapeau prend effet au prochain `up` sans recréer la base. Login
  et mot de passe configurables via `VULN_WEAK_LOGIN` / `VULN_WEAK_PASSWORD`.
- **`VULN_PRIVESC`** : une inscription en `admin` émet aussi un événement `role_changed`, pour que
  Wazuh la détecte (règle 100222).
- **`VULN_EXPOSED_FILES`** : les fichiers sont des **leurres** (aucune vraie valeur), écrits dans
  `/srv/leak` par `nginx/40-cyberlab-leak.sh` au démarrage du conteneur ; drapeau à `0`, les cibles
  n'existent pas et nginx renvoie 404.
- Revenir au mode durci : remettre les drapeaux à `0` et `docker compose up -d --build app nginx`
  (le compte `demo` éventuellement créé subsiste jusqu'à une recréation de la base, `down -v`).

## Utiliser la machine Kali

Le conteneur `cyberlab-kali` n'est relié qu'au réseau `star_wars` : il ne peut joindre que `nginx` (voir [Isolement de Kali](#isolement-de-kali)). Il dispose de `curl`, `nmap`, `netcat`, `dig`, `ping`, etc.

Accès :

- depuis l'hôte : `docker exec -it cyberlab-kali bash` ;
- en SSH, avec une clé publique déclarée dans `KALI_SSH_PUBKEY` : `ssh cyberlab-kali` depuis un autre PC (voir [Déploiement sur un serveur](#2-sur-le-pc)). Sur le serveur lui-même : `ssh -o ProxyCommand="docker exec -i cyberlab-kali nc 127.0.0.1 22" -o HostKeyAlias=cyberlab-kali root@cyberlab-kali`. L'authentification par mot de passe est désactivée.

```
# depuis Kali :
nmap nginx
curl http://nginx/
curl -X POST -H "Content-Type: application/json" -d '{"login":"admin","password":"12345"}' http://nginx/api/login
curl http://nginx/api/products?q=clavier
```

Le dossier `/root` est conservé dans le volume `kali_home`. Kali n'ayant pas accès à Internet, `apt install` ne fonctionne pas dans le conteneur : les outils supplémentaires s'ajoutent dans [kali/dockerfile](kali/dockerfile), puis `docker compose up -d --build kali` (la construction de l'image, elle, a accès à Internet).

### Isolement de Kali

Kali doit rester enfermée dans `star_wars` : elle ne peut parler qu'à `nginx`, jamais à Internet, à la box, au réseau local ou aux autres réseaux Docker (`app`, `db` et Wazuh restent hors de portée). Deux verrous indépendants le garantissent :

1. **Aucune route vers l'extérieur.** `star_wars` est un réseau interne (`internal: true` dans [compose.yaml](compose.yaml)) : Docker ne lui donne ni passerelle, ni NAT, ni résolution DNS des noms externes. Kali n'a pas la capacité `NET_ADMIN` et ne peut donc pas s'ajouter de route, ni changer d'adresse.
2. **Le pare-feu de l'hôte bloque.** Pour un réseau interne, Docker pose sur l'hôte des règles qui jettent tout paquet cherchant à sortir de `star_wars`. Même si Kali arrivait à se donner une route, ses paquets n'iraient pas plus loin.

Kali garde `NET_RAW`, qui suffit à `nmap` (y compris les scans SYN) et à `ping`. Elle ne tourne **pas** en mode `privileged`. Les capacités de fichier des outils sont retirées à la construction de l'image : `nmap` demande `cap_net_admin` et refuserait sinon de démarrer (« Operation not permitted »). Ce retrait couvre aussi les outils ajoutés plus tard dans [kali/dockerfile](kali/dockerfile).

Kali n'a donc aucun port publié : le SSH passe par `docker exec` (voir plus haut). Ne pas ajouter d'autre réseau ni de `ports:` au service `kali`, ce qui casserait cet isolement.

Pour le vérifier sur le serveur, depuis Kali :

```
ip route                          # une seule route, celle de star_wars ; pas de "default"
ping -c 2 -W 2 1.1.1.1            # échec : Network is unreachable
getent hosts example.com          # aucune réponse : pas de DNS externe
curl -m 5 http://192.168.1.1      # adresse de la box ou d'une machine du réseau local : échec
curl -s -o /dev/null -w '%{http_code}\n' http://nginx/   # 200 : le laboratoire reste joignable
```

## Endpoints API

Les routes protégées acceptent l'authentification HTTP Basic ou un jeton : `Authorization: Bearer <jeton>`. Le jeton est renvoyé par `/api/login`, signé avec `SECRET_KEY` et valable `TOKEN_TTL` secondes (1 h par défaut). Les erreurs sont toujours au format `{"error": "..."}`.

| Méthode | Route | Accès | Description |
|---------|-------|-------|-------------|
| GET | `/api/health` | public | État de l'API et de la base : `{"status": "ok", "database": "ok"}` (503 si la base est injoignable) |
| POST | `/api/login` | public | `{"login", "password"}` → `{"login", "role", "token", "expires_in"}` ; 401 si refusé, 400 si un champ manque |
| POST | `/api/register` | public | `{"login", "password"}` → compte `user` (201) ; login de 3 à 32 caractères `[A-Za-z0-9_.-]`, mot de passe de 8 caractères minimum ; 409 si le login est pris |
| GET | `/api/me` | connecté | `{"login", "role"}` |
| GET | `/api/products?q=` | public | Catalogue (100 résultats maximum), recherche dans le nom et la description |
| GET | `/api/products/<id>` | public | Un produit |
| POST | `/api/products` | admin | `{"name", "description", "price", "stock"}` → produit créé (201) |
| DELETE | `/api/products/<id>` | admin | Supprime un produit (204) |
| GET | `/api/notes` | connecté | Notes de l'utilisateur connecté |
| POST | `/api/notes` | connecté | `{"title", "content"}` → note créée (201) |
| GET / DELETE | `/api/notes/<id>` | propriétaire ou admin | Lit ou supprime une note ; 404 pour la note d'un autre utilisateur (la tentative est journalisée) |
| GET | `/api/admin/users` | admin | Comptes et nombre de notes de chacun |
| PATCH | `/api/admin/users/<id>` | admin | `{"role": "user" \| "admin"}` ; un admin ne peut pas changer son propre rôle |
| DELETE | `/api/admin/users/<id>` | admin | Supprime un compte et ses notes ; un admin ne peut pas se supprimer lui-même |

Exemples `curl` :

```
# connexion, puis appel avec le jeton
TOKEN=$(curl -s -X POST -H "Content-Type: application/json" -d '{"login":"admin","password":"12345"}' http://localhost:8080/api/login | python3 -c "import json,sys; print(json.load(sys.stdin)['token'])")
curl -H "Authorization: Bearer $TOKEN" http://localhost:8080/api/admin/users

# HTTP Basic
curl -u admin:12345 http://localhost:8080/api/me
```

### Journal de sécurité

L'API écrit chaque événement de sécurité sur sa sortie standard, sur une ligne au format fixe lu par le décodeur Wazuh `cyberlab-api` ([app/api/security_log.py](app/api/security_log.py)) :

```
cyberlab-api event=login_failure srcip=172.20.0.3 user=admin method=POST path=/api/login status=401 target=-
```

Événements : `login_success`, `login_failure`, `auth_failure`, `token_expired`, `access_denied`, `user_registered`, `role_changed`, `user_deleted`, `product_created`, `product_deleted`. L'IP source est l'en-tête `X-Real-IP` posé par nginx. Les valeurs venant du client sont encodées (`%20`, `%22`...) pour ne jamais casser le format. Pour suivre ces événements en direct : `docker compose logs -f app`.

## Développement local (API)

L'API Flask se trouve dans [app/api/](app/api) :

- [\_\_init\_\_.py](app/api/__init__.py) : création de l'application, configuration, commande `init-db` ;
- [routes/](app/api/routes) : une route par fichier thématique (`account`, `products`, `notes`, `admin`, `health`) ;
- [auth.py](app/api/auth.py) : authentification Basic / jeton et contrôle du rôle admin ;
- [models.py](app/api/models.py), [seed.py](app/api/seed.py) : modèles, schéma et données de démonstration ;
- [security_log.py](app/api/security_log.py) : journal des événements de sécurité.

Elle construit son URL de connexion PostgreSQL à partir des variables `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` et `DB_NAME`, et lit aussi `SECRET_KEY`, `TOKEN_TTL` et `ADMIN_PASSWORD`. Elle refuse de démarrer sans `SECRET_KEY`, sauf en mode debug (`flask --debug run`), où elle utilise une clé de développement connue. Un fichier `.env` est chargé automatiquement (`python-dotenv`), mais les variables déjà définies dans le shell restent prioritaires.

Comme le port `5432` n'est pas publié, une API lancée hors Docker ne peut pas joindre la base du compose. Pour le développement, créer un fichier `compose.override.yaml` (lu automatiquement par `docker compose`) qui publie la base **uniquement sur la boucle locale** :

```yaml
services:
  db:
    ports:
      - "127.0.0.1:5432:5432"
```

Puis, depuis la racine du dépôt :

```
python -m venv .venv
source .venv/bin/activate    # PowerShell: .venv\Scripts\Activate.ps1
pip install -r app/requirements-dev.txt

docker compose up -d db

export DB_USER=postgres
export DB_PASSWORD=password
export DB_HOST=localhost      # et non "db", qui n'existe que dans le réseau Docker
export DB_PORT=5432
export DB_NAME=postgres
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")

python -m flask --app app.api init-db
python -m flask --app app.api run --host 0.0.0.0 --port 8000
```

## Tests

### API

Les tests se trouvent dans [app/tests/](app/tests) et utilisent `unittest`. La classe de base [helpers.py](app/tests/helpers.py) permet d'exécuter les mêmes tests selon deux modes, choisis par la variable `TEST_TARGET` :

| Mode | `TEST_TARGET` | Base de données | Cible |
|------|---------------|-----------------|-------|
| local (par défaut) | `local` ou non défini | SQLite en mémoire, initialisée par `init_db` avec l'utilisateur `admin` / `12345` | Client de test Flask, sans réseau ni Docker |
| prod | `prod` | Celle de l'API visée, initialisée par `flask --app api init-db` | Requêtes HTTP vers `PROD_BASE_URL` (par défaut `http://localhost:8080`) |

Exécution (depuis la racine du dépôt, après `pip install -r app/requirements-dev.txt`) :

```
# mode local : rien d'autre à lancer
python -m unittest discover -s app/tests

# mode prod : contre le laboratoire lancé avec Docker
TEST_TARGET=prod PROD_BASE_URL=http://localhost:8080 python -m unittest discover -s app/tests
```

En mode prod, les tests créent des comptes au nom unique (`test_...`, `notes_...`) et les suppriment à la fin. Ils provoquent aussi de vraies alertes Wazuh (échecs de connexion, accès refusés). Si `ADMIN_PASSWORD` a été changé, le définir aussi pour les tests. Les tests du format de journal ([test_security_log.py](app/tests/test_security_log.py)) et du démarrage ([test_startup.py](app/tests/test_startup.py) : clé obligatoire, initialisation et migration de la base) ne tournent qu'en mode local.

### Décodeurs et règles Wazuh

[test_rules.py](monitoring/wazuh-manager/tests/test_rules.py) fabrique des lignes de log identiques à celles qu'écrit Docker, les envoie à `wazuh-logtest` dans le conteneur du manager et vérifie la règle déclenchée par chacune (scénarios de bruteforce, d'énumération, de scan...). Avec la stack monitoring lancée :

```
python monitoring/wazuh-manager/tests/test_rules.py                    # conteneur monitoring-wazuh.manager-1
python monitoring/wazuh-manager/tests/test_rules.py <nom-du-conteneur>
```

## Intégration continue

Le workflow [.github/workflows/ci.yml](.github/workflows/ci.yml) s'exécute à chaque push ou pull request sur `main` / `master` et contient deux jobs.

`test` :

1. installe les dépendances de [app/requirements-dev.txt](app/requirements-dev.txt) ;
2. exécute les tests en mode **local** (SQLite) ;
3. initialise un service PostgreSQL 18 avec `flask --app app.api init-db` ;
4. lance l'API avec `gunicorn` et attend que `/api/health` réponde ;
5. exécute les tests en mode **prod** (`PROD_BASE_URL=http://127.0.0.1:8000`).

`wazuh-rules` : démarre un conteneur `wazuh/wazuh-manager:4.14.3` avec les décodeurs et règles du dépôt, puis exécute [test_rules.py](monitoring/wazuh-manager/tests/test_rules.py).

## Sécurité et limites connues

L'application cible est un terrain d'entraînement et **n'est pas conçue pour un usage réel**. Elle ne doit pas être exposée hors du laboratoire :

- le compte `admin` a par défaut le mot de passe `12345` (`ADMIN_PASSWORD`) ;
- `nginx` ne sert pas de HTTPS : en dehors du serveur, passer par le tunnel SSH ;
- l'API ne limite pas le nombre de tentatives de connexion : la détection est confiée à Wazuh ;
- les identifiants des fichiers `.env.example` (PostgreSQL et Wazuh) sont des valeurs par défaut à changer.

Mesures en place :

- mots de passe hachés (scrypt, `werkzeug.security`), comparaison à temps constant y compris pour un login inexistant ;
- requêtes SQL construites par l'ORM (SQLAlchemy), validation des entrées, rôle jamais lu dans une inscription ;
- la note d'un autre utilisateur répond 404, comme une note inexistante ;
- l'API tourne avec `gunicorn`, sous un utilisateur non-root ;
- l'API refuse de démarrer sans `SECRET_KEY` ; l'image Docker en génère une aléatoire quand `.env` n'en fournit pas ;
- tous les ports publiés sont liés à `127.0.0.1` par défaut ; l'API et la base ne sont joignables que depuis `monitoring_network` ;
- Kali est enfermée dans le réseau interne `star_wars` (ni Internet, ni réseau local), sans `NET_ADMIN` ni port publié ; son SSH n'accepte que les clés.

## Structure du dépôt
- [compose.yaml](compose.yaml) — composition principale (`app`, `nginx`, `db`, `kali`)
- [.env.example](.env.example) — variables d'environnement du laboratoire
- [app/](app) — application
	- [Dockerfile](app/Dockerfile), [entrypoint.sh](app/entrypoint.sh) (clé de signature, `init-db`, `gunicorn`)
	- [requirements.txt](app/requirements.txt), [requirements-dev.txt](app/requirements-dev.txt) (ajoute `requests` pour les tests)
	- [api/](app/api) — application Flask (routes, modèles, authentification, journal de sécurité)
	- [site/](app/site) — page web (HTML + JS), servie par `nginx`
	- [tests/](app/tests) — tests de l'API
- [db/init/](db/init) — configuration PostgreSQL ([my-postgres.conf](db/init/my-postgres.conf))
- [nginx/](nginx) — configuration et Dockerfile du reverse-proxy
- [kali/](kali) — Dockerfile et script de démarrage (SSH) de la machine d'attaque
- [monitoring/](monitoring) — stack Wazuh
	- [docker-compose.monitoring.yml](monitoring/docker-compose.monitoring.yml) — manager, indexer, dashboard, agent
	- [single-node/](monitoring/single-node) — configuration Wazuh et génération des certificats
	- [wazuh-agent/](monitoring/wazuh-agent) — image et configuration de l'agent
	- [wazuh-manager/](monitoring/wazuh-manager) — décodeurs, règles personnalisées et leurs tests
- [.github/workflows/ci.yml](.github/workflows/ci.yml) — intégration continue

## Pistes d'amélioration
- **Réponse active** : bloquer automatiquement l'IP source dans nginx après un bruteforce (100204) ou un scan (100111), avec une réponse active Wazuh.
- **Logs nginx** : passer à un format JSON (user-agent, temps de réponse, taille) décodé champ par champ, au lieu de chercher le user-agent dans la ligne brute.
- **HTTPS** : ajouter un certificat à `nginx`.
- **Dashboard** : créer une visualisation Wazuh dédiée aux groupes `cyberlab`.
- **Notifications** : envoyer les alertes de niveau 10 et plus par e-mail ou webhook (intégrations Wazuh).
