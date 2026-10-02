#!/usr/bin/env bash
set -euo pipefail

# Run as root inside the dedicated Ubuntu-24.04 WSL distribution.
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ca-certificates curl gpg postgresql-common
install -d /usr/share/postgresql-common/pgdg
curl --fail --location --silent --show-error \
  https://www.postgresql.org/media/keys/ACCC4CF8.asc \
  -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
cat > /etc/apt/sources.list.d/pgdg.sources <<'EOF'
Types: deb
URIs: https://apt.postgresql.org/pub/repos/apt
Suites: noble-pgdg
Components: main
Signed-By: /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
EOF
curl --fail --location --silent --show-error https://packages.redis.io/gpg \
  | gpg --batch --yes --dearmor -o /usr/share/keyrings/redis-archive-keyring.gpg
chmod 644 /usr/share/keyrings/redis-archive-keyring.gpg
echo 'deb [signed-by=/usr/share/keyrings/redis-archive-keyring.gpg] https://packages.redis.io/deb noble main' \
  > /etc/apt/sources.list.d/redis.list
cat > /etc/apt/preferences.d/satellite-v1-redis <<'EOF'
Package: redis redis-server redis-tools redis-sentinel
Pin: version 6:7.4.11-*
Pin-Priority: 1001
EOF
apt-get update
apt-get install -y postgresql-16 postgresql-16-postgis-3 postgresql-16-pgvector \
  'redis=6:7.4.11-1rl1~noble1' 'redis-server=6:7.4.11-1rl1~noble1' \
  'redis-tools=6:7.4.11-1rl1~noble1' 'redis-sentinel=6:7.4.11-1rl1~noble1'

pg_conftool 16 main set port 5433
pg_conftool 16 main set listen_addresses localhost
sed -i -E 's/^port [0-9]+/port 6380/' /etc/redis/redis.conf
sed -i -E 's/^daemonize yes/daemonize no/; s/^# supervised auto/supervised systemd/' /etc/redis/redis.conf
systemctl enable postgresql redis-server
systemctl restart postgresql redis-server

pg_isready -h 127.0.0.1 -p 5433
redis-cli -p 6380 ping
