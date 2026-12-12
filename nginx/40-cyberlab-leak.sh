#!/bin/sh
# FAILLE VOLONTAIRE (lab CyberLab) : expose des fichiers sensibles leurres quand
# VULN_EXPOSED_FILES est actif. Les fichiers sont servis par des "location" dediees
# de default.conf (alias vers /srv/leak/*). Absents -> 404 (comportement durci).
# L'entrypoint officiel de l'image nginx execute ce script avant de lancer nginx.
set -e
LEAK_DIR=/srv/leak

case "$(printf '%s' "${VULN_EXPOSED_FILES:-}" | tr 'A-Z' 'a-z')" in
  1|true|yes|on)
    mkdir -p "$LEAK_DIR"
    cat > "$LEAK_DIR/dotenv" <<'EOF'
# .env (LEURRE de lab - aucune vraie valeur)
SECRET_KEY=3f9c1e7a0b2d4f6a8c0e2a4c6e8a0c2e4f6a8c0e2a4c6e8a0c2e4f6a8c0e2a4c
POSTGRES_USER=postgres
POSTGRES_PASSWORD=S3cr3t-Lab-Passw0rd!
ADMIN_PASSWORD=admin123
EOF
    cat > "$LEAK_DIR/backup.sql" <<'EOF'
-- backup.sql (LEURRE de lab)
-- PostgreSQL database dump
INSERT INTO users (login, password, role) VALUES
  ('admin', 'scrypt:32768:8:1$FAKEHASH', 'admin'),
  ('demo',  'scrypt:32768:8:1$FAKEHASH', 'user');
EOF
    printf 'ref: refs/heads/main\n' > "$LEAK_DIR/git_head"
    cat > "$LEAK_DIR/git_config" <<'EOF'
[core]
	repositoryformatversion = 0
	bare = false
[remote "origin"]
	url = https://github.com/example/cyberlab-shop.git
	fetch = +refs/heads/*:refs/remotes/origin/*
[branch "main"]
	remote = origin
	merge = refs/heads/main
EOF
    echo "[cyberlab] VULN_EXPOSED_FILES actif : leurres .env / .git / backup.sql exposes"
    ;;
  *)
    rm -f "$LEAK_DIR/dotenv" "$LEAK_DIR/backup.sql" "$LEAK_DIR/git_head" "$LEAK_DIR/git_config" 2>/dev/null || true
    ;;
esac
