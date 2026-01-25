# Rootless Docker Setup

Guide for setting up rootless Docker for use with rostr's Uptime Kuma integration.

## What is Rootless Docker?

Rootless Docker runs the Docker daemon and containers as a non-root user, providing better security isolation without requiring sudo access.

## Installation

### Prerequisites

- Linux with kernel 5.11+ (or 4.18+ with user namespaces enabled)
- `uidmap` package installed
- Non-root user with `$HOME/bin` in PATH

### Install Docker

```bash
# Install prerequisites
sudo apt-get update
sudo apt-get install -y uidmap dbus-user-session

# Download and run rootless install script
curl -fsSL https://get.docker.com/rootless | sh

# Add to PATH (add to ~/.bashrc)
export PATH=$HOME/bin:$PATH
export DOCKER_HOST=unix://$XDG_RUNTIME_DIR/docker.sock
```

### Enable Service

```bash
# Enable lingering (keeps services running after logout)
sudo loginctl enable-linger $(whoami)

# Enable and start Docker
systemctl --user enable docker
systemctl --user start docker

# Verify
docker ps
```

## Configuration

### Shell Environment

Add to both `~/.bashrc` and `~/.profile`:

```bash
export PATH=$HOME/bin:$PATH
export DOCKER_HOST=unix://$XDG_RUNTIME_DIR/docker.sock
```

**Why both files?**
- `~/.bashrc` - Interactive shells
- `~/.profile` - Login shells (SSH connections)

### rostr Configuration

Update `~/.rostr/config.yaml`:

```yaml
integrations:
  uptime_kuma:
    enabled: true
    ssh_host: monitoring-server
    docker_cmd: /home/youruser/bin/docker  # Full path to rootless docker
    local_hostname: monitoring-server
```

## Running Uptime Kuma with Rootless Docker

### MariaDB

```bash
docker run -d \
  --name mariadb \
  -e PUID=1000 \
  -e PGID=1000 \
  -e MYSQL_ROOT_PASSWORD=rootpassword \
  -e MYSQL_DATABASE=uptimekuma \
  -e MYSQL_USER=kuma \
  -e MYSQL_PASSWORD=kumapassword \
  -v ~/docker/mariadb:/config \
  --restart unless-stopped \
  lscr.io/linuxserver/mariadb:latest
```

### Uptime Kuma

```bash
docker run -d \
  --name uptime-kuma \
  -p 3001:3001 \
  -e UPTIME_KUMA_DB_TYPE=mariadb \
  -e UPTIME_KUMA_DB_HOSTNAME=mariadb \
  -e UPTIME_KUMA_DB_PORT=3306 \
  -e UPTIME_KUMA_DB_NAME=uptimekuma \
  -e UPTIME_KUMA_DB_USERNAME=kuma \
  -e UPTIME_KUMA_DB_PASSWORD=kumapassword \
  --link mariadb:mariadb \
  -v ~/docker/uptime-kuma:/app/data \
  --restart unless-stopped \
  louislam/uptime-kuma:2-rootless
```

Note: Use the `-rootless` image variant.

## Troubleshooting

### "Cannot connect to Docker daemon"

Check `DOCKER_HOST` is set:

```bash
echo $DOCKER_HOST
# Should show: unix:///run/user/1000/docker.sock
```

If empty, add to shell config:

```bash
export DOCKER_HOST=unix://$XDG_RUNTIME_DIR/docker.sock
```

### Docker service not running after reboot

Enable lingering:

```bash
sudo loginctl enable-linger $(whoami)
systemctl --user enable docker
```

### Docker commands work interactively but fail via SSH

Non-interactive shells don't source `~/.bashrc`. Add to `~/.profile`:

```bash
export DOCKER_HOST=unix:///run/user/1000/docker.sock
```

### Permission denied on volumes

Ensure volume directories are owned by your user:

```bash
mkdir -p ~/docker/{mariadb,uptime-kuma}
chmod 755 ~/docker
```

### rostr can't connect via SSH

Test SSH Docker access:

```bash
ssh monitoring-server "docker ps"
```

If it fails, ensure `~/.profile` exports `DOCKER_HOST`.

## Verifying Setup

```bash
# Check Docker service
systemctl --user status docker

# Check socket exists
ls -la /run/user/$(id -u)/docker.sock

# Test Docker
~/bin/docker ps

# Test from rostr
rostr doctor
rostr uptime-sync --dry-run
```

## Container Management

```bash
# List containers
~/bin/docker ps

# Restart containers (after rostr changes)
~/bin/docker restart mariadb uptime-kuma

# View logs
~/bin/docker logs uptime-kuma
~/bin/docker logs mariadb

# Access MariaDB shell
~/bin/docker exec -it mariadb mysql -ukuma -p uptimekuma
```

## Security Benefits

1. **No root access** - Docker runs entirely as your user
2. **Namespace isolation** - Containers can't access host root
3. **No sudo required** - No elevated privileges needed
4. **Limited blast radius** - Compromised container has limited access
