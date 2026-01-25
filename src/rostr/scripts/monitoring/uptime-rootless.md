# Uptime Kuma with Rootless Docker - Complete Guide

A comprehensive guide for deploying [Uptime Kuma](https://github.com/louislam/uptime-kuma) monitoring with Rootless Docker and MariaDB on Debian/Ubuntu systems.

---

## Table of Contents

1. [Introduction](#1-introduction)
2. [Quick Start](#2-quick-start)
3. [Manual Installation Steps](#3-manual-installation-steps)
4. [Verification Checklist](#4-verification-checklist)
5. [Troubleshooting](#5-troubleshooting)
6. [Reverse Proxy Options](#6-reverse-proxy-options)
7. [Maintenance](#7-maintenance)
8. [Uninstallation](#8-uninstallation)

---

## 1. Introduction

### What is Rootless Docker?

Rootless Docker runs the Docker daemon and containers entirely within a user's namespace, without requiring root privileges. This provides significant security benefits by limiting the attack surface if a container is compromised.

### Why Use Rootless Docker?

- **Security**: Containers run as unprivileged user, not root
- **Isolation**: Each user can have their own Docker daemon
- **No sudo required**: Manage containers without elevated privileges
- **Defense in depth**: Even if container escapes, attacker has limited permissions

### Prerequisites

- Debian 11+ or Ubuntu 20.04+
- Non-root user account with sudo access (for initial setup only)
- At least 1GB RAM (2GB recommended)
- 10GB free disk space
- Internet connectivity

### Architecture Support

- x86_64 (amd64)
- ARM64 (aarch64)

---

## 2. Quick Start

For automated installation, use the interactive script:

```bash
curl -fsSL https://raw.githubusercontent.com/your-repo/install-uptime-kuma.sh | bash
```

Or download and run locally:

```bash
chmod +x install-uptime-kuma.sh
./install-uptime-kuma.sh
```

---

## 3. Manual Installation Steps

### 3.1 Install Prerequisites

Install required packages for user namespace mapping:

```bash
sudo apt update
sudo apt install -y uidmap dbus-user-session curl slirp4netns
```

**Important**: `slirp4netns` is required for ICMP ping support. Without it, rootless Docker uses VPNKit which only supports TCP/UDP (no ping).

Verify subuid/subgid are configured for your user:

```bash
grep "$(whoami)" /etc/subuid
grep "$(whoami)" /etc/subgid
```

If not configured, add them:

```bash
sudo usermod --add-subuids 100000-165535 --add-subgids 100000-165535 $(whoami)
```

### 3.2 Install Rootless Docker

Remove any existing Docker packages:

```bash
sudo apt remove -y docker docker-engine docker.io containerd runc 2>/dev/null || true
```

Install Docker using the official convenience script:

```bash
curl -fsSL https://get.docker.com | sh
```

Install rootless Docker components:

```bash
dockerd-rootless-setuptool.sh install
```

### 3.3 Install Docker Compose Plugin

**CRITICAL**: Rootless Docker does NOT include docker-compose plugin by default. You must install it manually:

```bash
mkdir -p ~/.docker/cli-plugins

# Detect architecture
ARCH=$(uname -m)
case $ARCH in
    x86_64) COMPOSE_ARCH="x86_64" ;;
    aarch64) COMPOSE_ARCH="aarch64" ;;
    *) echo "Unsupported architecture: $ARCH"; exit 1 ;;
esac

# Download and install
curl -SL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-${COMPOSE_ARCH}" \
    -o ~/.docker/cli-plugins/docker-compose
chmod +x ~/.docker/cli-plugins/docker-compose

# Verify installation
docker compose version
```

### 3.4 Configure Environment Variables

Add Docker environment to `~/.profile` (NOT `.bashrc` - see Troubleshooting section for why):

```bash
cat >> ~/.profile << 'EOF'

# Rootless Docker configuration
export PATH=$HOME/bin:$PATH
export DOCKER_HOST=unix:///run/user/1000/docker.sock
EOF
```

**Important**: Replace `1000` with your actual UID (`id -u`).

Load the new environment:

```bash
source ~/.profile
```

### 3.5 Enable Lingering

Enable user services to persist after logout:

```bash
sudo loginctl enable-linger $(whoami)
```

Start and enable rootless Docker service:

```bash
systemctl --user enable docker
systemctl --user start docker
```

### 3.6 Create Directory Structure

```bash
INSTALL_DIR=~/uptime-kuma

mkdir -p "$INSTALL_DIR"/{data/uptime-kuma,data/mariadb,backups}
```

### 3.7 Fix Permissions (UID Mapping)

**Understanding UID Mapping in Rootless Docker**

Rootless Docker uses user namespace remapping. Container UIDs do NOT map directly to host UIDs.

**Formula**: `host_uid = subuid_start + container_uid - 1`

For example:
- Your subuid starts at 100000 (check `/etc/subuid`)
- Container runs as UID 1000
- Host UID = 100000 + 1000 - 1 = **100999**

Get your subuid start value:

```bash
SUBUID_START=$(grep "$(whoami)" /etc/subuid | cut -d: -f2)
echo "Subuid starts at: $SUBUID_START"
```

Calculate the mapped UID (for container UID 1000):

```bash
MAPPED_UID=$((SUBUID_START + 1000 - 1))
echo "Container UID 1000 maps to host UID: $MAPPED_UID"
```

Set correct ownership:

```bash
sudo chown -R $MAPPED_UID:$MAPPED_UID ~/uptime-kuma/data
```

### 3.8 Create Docker Networks

```bash
docker network create uptime-network
```

### 3.9 Generate Credentials

Generate a secure password for MariaDB:

```bash
MYSQL_ROOT_PASSWORD=$(openssl rand -base64 32 | tr -dc 'a-zA-Z0-9' | head -c 24)
```

Save credentials securely:

```bash
cat > ~/uptime-kuma/.env << EOF
MYSQL_ROOT_PASSWORD=$MYSQL_ROOT_PASSWORD
MYSQL_DATABASE=uptimekuma
EOF

chmod 600 ~/uptime-kuma/.env
```

### 3.10 Create docker-compose.yaml

```bash
cat > ~/uptime-kuma/docker-compose.yaml << 'EOF'
services:
  mariadb:
    image: lscr.io/linuxserver/mariadb:latest
    container_name: uptime-mariadb
    restart: unless-stopped
    environment:
      - PUID=1000
      - PGID=1000
      - TZ=${TZ:-UTC}
      - MYSQL_ROOT_PASSWORD=${MYSQL_ROOT_PASSWORD}
      - MYSQL_DATABASE=${MYSQL_DATABASE:-uptimekuma}
    volumes:
      - ./data/mariadb:/config
    networks:
      - uptime-network
    healthcheck:
      test: ["CMD", "mariadb-admin", "ping", "-h", "localhost"]
      interval: 30s
      timeout: 10s
      retries: 5
      start_period: 60s

  uptime-kuma:
    image: louislam/uptime-kuma:latest
    container_name: uptime-kuma
    restart: unless-stopped
    depends_on:
      mariadb:
        condition: service_healthy
    environment:
      - PUID=1000
      - PGID=1000
      - TZ=${TZ:-UTC}
      - UPTIME_KUMA_DB_TYPE=mariadb
      - UPTIME_KUMA_DB_HOSTNAME=mariadb
      - UPTIME_KUMA_DB_PORT=3306
      - UPTIME_KUMA_DB_NAME=${MYSQL_DATABASE:-uptimekuma}
      - UPTIME_KUMA_DB_USERNAME=root
      - UPTIME_KUMA_DB_PASSWORD=${MYSQL_ROOT_PASSWORD}
    volumes:
      - ./data/uptime-kuma:/app/data
    ports:
      - "${PORT:-3008}:3001"
    networks:
      - uptime-network
    healthcheck:
      test: ["CMD-SHELL", "node -e \"require('http').get('http://localhost:3001/api/health', (r) => process.exit(r.statusCode === 200 ? 0 : 1))\""]
      interval: 30s
      timeout: 10s
      retries: 5
      start_period: 60s

networks:
  uptime-network:
    external: true
EOF
```

Add timezone to .env:

```bash
echo "TZ=UTC" >> ~/uptime-kuma/.env
echo "PORT=3008" >> ~/uptime-kuma/.env
```

### 3.11 Start Services

```bash
cd ~/uptime-kuma
docker compose up -d
```

Wait for containers to be healthy:

```bash
echo "Waiting for containers to be healthy..."
sleep 30

docker compose ps
```

### 3.12 Configure Backups

Create the backup script:

```bash
cat > ~/uptime-kuma/backup.sh << 'EOF'
#!/bin/bash
set -euo pipefail

# Rootless Docker environment (required for cron)
export PATH=$HOME/bin:$PATH
export DOCKER_HOST=unix:///run/user/1000/docker.sock

# Configuration
BACKUP_DIR="$HOME/uptime-kuma/backups"
RETENTION_DAYS=14
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/uptimekuma_$TIMESTAMP.sql.gz"

# Ensure backup directory exists
mkdir -p "$BACKUP_DIR"

# Create database backup (using socket auth, not password)
docker exec uptime-mariadb mariadb-dump -u root uptimekuma | gzip > "$BACKUP_FILE"

# Remove old backups
find "$BACKUP_DIR" -name "uptimekuma_*.sql.gz" -type f -mtime +$RETENTION_DAYS -delete

echo "Backup created: $BACKUP_FILE"
EOF

chmod +x ~/uptime-kuma/backup.sh
```

**Important**: Replace `1000` in the script with your actual UID.

Add to crontab (daily at 2 AM):

```bash
(crontab -l 2>/dev/null; echo "0 2 * * * $HOME/uptime-kuma/backup.sh >> $HOME/uptime-kuma/backups/backup.log 2>&1") | crontab -
```

---

## 4. Verification Checklist

Run these checks to verify your installation:

```bash
# 1. Docker is running
docker info

# 2. Compose plugin works
docker compose version

# 3. Containers are healthy
cd ~/uptime-kuma
docker compose ps

# 4. Uptime Kuma responds
curl -s http://localhost:3008/api/health | head -1

# 5. MariaDB is accessible
docker exec uptime-mariadb mariadb -u root -e "SELECT 1"

# 6. Backup script works
~/uptime-kuma/backup.sh

# 7. Lingering is enabled
loginctl show-user $(whoami) | grep Linger

# 8. Docker starts on boot
systemctl --user is-enabled docker
```

---

## 5. Troubleshooting

### "Cannot connect to the Docker daemon"

**Symptom**:
```
Cannot connect to the Docker daemon at unix:///var/run/docker.sock.
```

**Cause**: Docker environment variables not loaded in current shell.

**Solution**:
```bash
source ~/.profile
```

Or open a new terminal session.

### "sudo: docker: command not found"

**Symptom**:
```bash
$ sudo docker ps
sudo: docker: command not found
```

**Cause**: Trying to use `sudo` with rootless Docker.

**Solution**: NEVER use `sudo` with rootless Docker. It runs as your user, not root.

```bash
# Wrong
sudo docker ps

# Correct
docker ps
```

### "Permission denied" on /app/data

**Symptom**:
```
Error: EACCES: permission denied, open '/app/data/...'
```

**Cause**: Incorrect ownership on data directories (UID mapping issue).

**Solution**: Fix ownership using mapped UID:
```bash
SUBUID_START=$(grep "$(whoami)" /etc/subuid | cut -d: -f2)
MAPPED_UID=$((SUBUID_START + 1000 - 1))
sudo chown -R $MAPPED_UID:$MAPPED_UID ~/uptime-kuma/data
```

### MariaDB container unhealthy

**Symptom**: MariaDB stays in "unhealthy" state.

**Cause**: Using wrong healthcheck command (`healthcheck.sh` doesn't exist in linuxserver/mariadb).

**Solution**: Use `mariadb-admin ping`:
```yaml
healthcheck:
  test: ["CMD", "mariadb-admin", "ping", "-h", "localhost"]
```

### "docker compose" command not found

**Symptom**:
```
docker: 'compose' is not a docker command.
```

**Cause**: Docker Compose plugin not installed (rootless Docker doesn't include it).

**Solution**: Install manually:
```bash
mkdir -p ~/.docker/cli-plugins
ARCH=$(uname -m)
case $ARCH in
    x86_64) COMPOSE_ARCH="x86_64" ;;
    aarch64) COMPOSE_ARCH="aarch64" ;;
esac
curl -SL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-${COMPOSE_ARCH}" \
    -o ~/.docker/cli-plugins/docker-compose
chmod +x ~/.docker/cli-plugins/docker-compose
```

### Ping monitors fail with "Operation not permitted"

**Symptom**:
```
ping: socktype: SOCK_RAW
ping: socket: Operation not permitted
ping: => missing cap_net_raw+p capability or setuid?
```

**Cause**: There are two potential causes:

1. **VPNKit is being used instead of slirp4netns** - VPNKit does NOT support ICMP (only TCP/UDP)
2. **ping_group_range not configured** inside the container's namespace

**Diagnosis**:
```bash
# Check which network stack is in use
pgrep -a rootlesskit | grep -o 'net=[^ ]*'
# If it shows --net=vpnkit, that's the problem
```

**Solution**:

**Step 1**: Install slirp4netns (supports ICMP, unlike VPNKit):
```bash
sudo apt install -y slirp4netns
```

**Step 2**: Restart rootless Docker to switch network stack:
```bash
systemctl --user restart docker
```

**Step 3**: Add sysctls to docker-compose.yaml:
```yaml
services:
  uptime-kuma:
    image: louislam/uptime-kuma:latest
    container_name: uptime-kuma
    sysctls:
      - net.ipv4.ping_group_range=0 1000
    # ... rest of config
```

**Step 4**: Recreate containers:
```bash
docker compose down && docker compose up -d
```

**Verify**:
```bash
# Should show --net=slirp4netns
pgrep -a rootlesskit | grep -o 'net=[^ ]*'

# Test ping from container
docker exec uptime-kuma ping -c 2 8.8.8.8
```

### Backup script fails with authentication error

**Symptom**:
```
ERROR 1045 (28000): Access denied for user 'root'@'localhost'
```

**Cause**: Trying to use password authentication when MariaDB uses socket auth for root.

**Solution**: Don't use password in backup command:
```bash
# Wrong
docker exec uptime-mariadb mariadb-dump -u root -p"$PASSWORD" uptimekuma

# Correct
docker exec uptime-mariadb mariadb-dump -u root uptimekuma
```

### Docker environment not loading in cron/scripts

**Symptom**: Scripts work interactively but fail in cron.

**Cause**: Exports in `.bashrc` are not loaded for non-interactive shells (Debian's default `.bashrc` exits early).

**Solution**: Put Docker exports in `~/.profile` instead of `~/.bashrc`:
```bash
echo 'export PATH=$HOME/bin:$PATH' >> ~/.profile
echo 'export DOCKER_HOST=unix:///run/user/1000/docker.sock' >> ~/.profile
```

**Important**: Use hardcoded `/run/user/1000/` path, not `$XDG_RUNTIME_DIR` (may not be set during profile load).

### Services don't start after reboot

**Cause**: User lingering not enabled.

**Solution**:
```bash
sudo loginctl enable-linger $(whoami)
systemctl --user enable docker
```

---

## 6. Reverse Proxy Options

### Recommended: Pangolin

For a complete, self-hosted reverse proxy solution with automatic SSL, we recommend Pangolin.

**Video Guide**: [Definitive Self-Hosting Guide (2025)](https://youtu.be/tTyq9xGy1pM)

Pangolin provides:
- Automatic SSL certificate management
- Easy subdomain routing
- Built-in security features
- Web-based management interface

### Optional: Caddy

For a simple, lightweight alternative, Caddy provides automatic HTTPS.

**Prerequisites**:
- DNS A record pointing your domain to this server
- Port 80 and 443 open in firewall

**Install Caddy**:
```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update
sudo apt install -y caddy
```

**Configure Caddy** (`/etc/caddy/Caddyfile`):
```
status.example.com {
    reverse_proxy localhost:3008
}
```

Replace `status.example.com` with your actual domain.

**Apply configuration**:
```bash
sudo systemctl enable caddy
sudo systemctl reload caddy
```

**Verify HTTPS**:
```bash
curl -I https://status.example.com
```

---

## 7. Maintenance

### Updating Containers

Use the update script:
```bash
~/uptime-kuma/update.sh
```

Or manually:
```bash
cd ~/uptime-kuma
docker compose pull
docker compose up -d --force-recreate
docker compose ps
```

### Viewing Logs

```bash
cd ~/uptime-kuma

# All logs
docker compose logs -f

# Uptime Kuma only
docker compose logs -f uptime-kuma

# MariaDB only
docker compose logs -f mariadb

# Last 100 lines
docker compose logs --tail=100
```

### Restoring from Backup

```bash
# Stop Uptime Kuma (keep MariaDB running)
docker compose stop uptime-kuma

# Restore database
gunzip -c ~/uptime-kuma/backups/uptimekuma_YYYYMMDD_HHMMSS.sql.gz | \
    docker exec -i uptime-mariadb mariadb -u root uptimekuma

# Start Uptime Kuma
docker compose start uptime-kuma
```

### Manual Backup

```bash
~/uptime-kuma/backup.sh
```

### Checking Container Resource Usage

```bash
docker stats uptime-kuma uptime-mariadb
```

---

## 8. Uninstallation

### Using the Uninstall Script

```bash
~/uptime-kuma/uninstall.sh
```

The script will:
1. Ask for confirmation
2. Create a final backup
3. Stop and remove containers
4. Remove Docker networks
5. Optionally remove data directories
6. Remove cron jobs

### Manual Uninstallation

```bash
cd ~/uptime-kuma

# Stop and remove containers
docker compose down

# Remove network
docker network rm uptime-network

# Remove cron job
crontab -l | grep -v "uptime-kuma/backup.sh" | crontab -

# Remove data (DESTRUCTIVE - make backup first!)
rm -rf ~/uptime-kuma

# Remove Docker environment from profile
sed -i '/Rootless Docker/d' ~/.profile
sed -i '/DOCKER_HOST/d' ~/.profile
sed -i '/PATH=\$HOME\/bin/d' ~/.profile
```

### Removing Rootless Docker Entirely

```bash
# Stop Docker service
systemctl --user stop docker

# Disable Docker service
systemctl --user disable docker

# Run uninstall script
dockerd-rootless-setuptool.sh uninstall

# Remove Docker files
rm -rf ~/.docker
rm -rf ~/.local/share/docker

# Remove environment from profile
sed -i '/DOCKER_HOST/d' ~/.profile
sed -i '/PATH=\$HOME\/bin/d' ~/.profile
```

---

## Quick Reference

| Task | Command |
|------|---------|
| Start services | `cd ~/uptime-kuma && docker compose up -d` |
| Stop services | `cd ~/uptime-kuma && docker compose down` |
| View logs | `cd ~/uptime-kuma && docker compose logs -f` |
| Check status | `cd ~/uptime-kuma && docker compose ps` |
| Update | `~/uptime-kuma/update.sh` |
| Backup | `~/uptime-kuma/backup.sh` |
| Restart | `cd ~/uptime-kuma && docker compose restart` |

---

## Support

- **Uptime Kuma**: https://github.com/louislam/uptime-kuma
- **Rootless Docker**: https://docs.docker.com/engine/security/rootless/
- **LinuxServer MariaDB**: https://docs.linuxserver.io/images/docker-mariadb/
