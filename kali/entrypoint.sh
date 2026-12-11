#!/bin/sh
set -e

# Démarre sshd si une clé publique est fournie (variable KALI_SSH_PUBKEY du fichier .env).
# Sans clé, le conteneur reste accessible uniquement par "docker exec".
if [ -n "${KALI_SSH_PUBKEY:-}" ]; then
    host_keys=/root/.ssh/host_keys
    install -d -m 700 /root/.ssh "$host_keys"

    printf '%s\n' "$KALI_SSH_PUBKEY" > /root/.ssh/authorized_keys
    chmod 600 /root/.ssh/authorized_keys

    # clé d'hôte créée une seule fois puis conservée dans le volume kali_home
    if [ ! -f "$host_keys/ssh_host_ed25519_key" ]; then
        ssh-keygen -q -t ed25519 -N '' -C cyberlab-kali -f "$host_keys/ssh_host_ed25519_key"
    fi

    /usr/sbin/sshd
    echo "kali: sshd started on 127.0.0.1 (public key only, reach it through docker exec)"
    ssh-keygen -lf "$host_keys/ssh_host_ed25519_key.pub"
else
    echo "kali: KALI_SSH_PUBKEY is empty, SSH disabled (use docker exec)"
fi

exec "$@"
