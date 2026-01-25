# Uptime Kuma Integration

rostr can sync your server inventory with [Uptime Kuma](https://github.com/louislam/uptime-kuma) for monitoring.

## Prerequisites

- Uptime Kuma running with MariaDB backend
- SSH access to the Uptime Kuma server (if running remotely)
- Docker installed on the Uptime Kuma server

## Architecture

```
rostr inventory → SQL → MariaDB → Uptime Kuma
                    ↓
              (via Docker exec)
```

rostr directly modifies the Uptime Kuma database, then restarts the containers for changes to take effect.

## Setup

### 1. Enable Integration

Edit `~/.rostr/config.yaml`:

```yaml
integrations:
  uptime_kuma:
    enabled: true
    ssh_host: monitoring.example.com  # Your Uptime Kuma server
    docker_cmd: docker                 # Or full path like /usr/bin/docker
    db_user: kuma
    db_name: uptimekuma
    # Set local_hostname if you want automatic local/remote detection
    local_hostname: monitoring
```

### 2. Set Database Password

**Important:** Never put the password in config.yaml.

```bash
export ROSTR_UPTIMEKUMA_DB_PASS='your-database-password'
```

Add to `~/.bashrc` or `~/.zshrc` for persistence.

### 3. Verify Connection

```bash
rostr doctor
rostr uptime-sync --dry-run
```

## Usage

### Sync Inventory

```bash
# Preview changes
rostr uptime-sync --dry-run

# Sync (add new, update changed)
rostr uptime-sync

# Full sync (also remove orphans)
rostr uptime-sync --full
```

### Automatic Sync

When you add, remove, or purge servers, Uptime Kuma is automatically updated:

```bash
rostr add --hostname web-01 --ip 10.0.1.10 -g production
# → Creates Uptime Kuma monitor

rostr remove web-01
# → Pauses Uptime Kuma monitor

rostr purge web-01
# → Deletes Uptime Kuma monitor
```

## Monitor Settings

Default monitor settings (configurable in config.yaml):

| Setting | Default | Description |
|---------|---------|-------------|
| `type` | `ping` | Monitor type |
| `interval` | `60` | Check interval (seconds) |
| `maxretries` | `5` | Retries before alert |
| `retry_interval` | `60` | Retry interval |
| `timeout` | `10` | Ping timeout |
| `ping_count` | `3` | Pings per check |

## Tags

Server tags are synced to Uptime Kuma. Default colors (Catppuccin Macchiato):

| Tag | Color |
|-----|-------|
| production | Green (#a6da95) |
| staging | Yellow (#eed49f) |
| development | Teal (#8bd5ca) |
| database | Pink (#f5bde6) |
| webserver | Mauve (#c6a0f6) |
| cache | Blue (#8aadf4) |
| docker | Indigo (#4F46E5) |
| (default) | Gray (#6e738d) |

## Local vs Remote Execution

rostr automatically detects whether it's running on the Uptime Kuma server:

**Local** (hostname matches `local_hostname`):
```bash
docker exec -i mariadb mysql -ukuma -p... uptimekuma
```

**Remote** (hostname doesn't match):
```bash
ssh monitoring.example.com "docker exec -i mariadb mysql -ukuma -p... uptimekuma"
```

## Rootless Docker

If using rootless Docker, update the docker command path:

```yaml
integrations:
  uptime_kuma:
    docker_cmd: /home/user/bin/docker
```

See [ROOTLESS-DOCKER.md](ROOTLESS-DOCKER.md) for setup instructions.

## Troubleshooting

### "ROSTR_UPTIMEKUMA_DB_PASS environment variable is required"

Set the password:

```bash
export ROSTR_UPTIMEKUMA_DB_PASS='your-password'
```

### "SQL failed: Access denied"

Check database credentials:

```bash
ssh monitoring.example.com "docker exec -i mariadb mysql -ukuma -p'PASSWORD' uptimekuma -e 'SELECT 1;'"
```

### "Connection refused" or SSH errors

Verify SSH access:

```bash
ssh monitoring.example.com "docker ps"
```

### Monitors not updating

Containers need to restart after database changes. Check restart worked:

```bash
ssh monitoring.example.com "docker ps -a | grep -E 'kuma|mariadb'"
```

### Container restart timeout

Increase timeout by modifying the code or wait longer. Default wait is 8 seconds.

## Database Schema

rostr creates/modifies these tables:

- `monitor` - Monitor entries
- `tag` - Tag definitions
- `monitor_tag` - Monitor-tag associations
- `heartbeat` - Monitoring history (deleted on purge)

## Security Considerations

- Database password should only be in environment variables
- SSH key access to monitoring server required for remote execution
- Uptime Kuma web interface should have its own authentication
