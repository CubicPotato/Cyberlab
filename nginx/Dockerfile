FROM nginx:alpine

COPY default.conf /etc/nginx/conf.d/default.conf

# FAILLE VOLONTAIRE (lab) : amorce les fichiers sensibles leurres si VULN_EXPOSED_FILES=1.
# L'entrypoint officiel de l'image exécute /docker-entrypoint.d/*.sh avant de lancer nginx.
COPY 40-cyberlab-leak.sh /docker-entrypoint.d/40-cyberlab-leak.sh
RUN chmod +x /docker-entrypoint.d/40-cyberlab-leak.sh
