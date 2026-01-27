# Configuration

rostr configuration is stored in `~/.rostr/config.yaml`.

## Configuration File

```yaml
# ~/.rostr/config.yaml

defaults:
  ssh_user: admin
  ssh_port: 22
  os: ubuntu-22.04

integrations:
  uptime_kuma:
    enabled: false
    ssh_host: monitoring-server
    docker_cmd: docker
    db_user: kuma
    db_name: uptimekuma
    local_hostname: null
    monitor_defaults:
      type: ping
      interval: 60
      maxretries: 5
      retry_interval: 60
      timeout: 10
      ping_count: 3

  git_sync:
    enabled: false

paths:
  inventory: ~/.rostr/inventory
  generated: ~/.rostr/generated
  backups: ~/.rostr/backups
  logs: ~/.rostr/logs
```

## Default Values

Server defaults are defined in `~/.rostr/inventory/_defaults.yaml`:

```yaml
defaults:
  ssh_user: admin
  ssh_port: 22
  os: ubuntu-22.04
  active: true
```

These are applied when adding servers if not explicitly specified.

## Environment Variables

### Required for Integrations

| Variable | Description | Used By |
|----------|-------------|---------|
| `ROSTR_UPTIMEKUMA_DB_PASS` | Uptime Kuma database password | Uptime Kuma integration |
| `ROSTR_REGISTRATION_TOKEN` | API authentication token | Registration API |

### Optional Overrides

| Variable | Description | Default |
|----------|-------------|---------|
| `ROSTR_HOME` | Base directory | `$XDG_CONFIG_HOME/rostr` or `~/.rostr` |
| `XDG_CONFIG_HOME` | XDG config directory | `~/.config` |
| `ROSTR_UPTIMEKUMA_SSH_HOST` | SSH host override | From config |
| `ROSTR_UPTIMEKUMA_DOCKER_CMD` | Docker command path | `docker` |
| `ROSTR_UPTIMEKUMA_DB_USER` | Database username | `kuma` |
| `ROSTR_UPTIMEKUMA_DB_NAME` | Database name | `uptimekuma` |
| `ROSTR_ALLOWED_GROUPS` | Allowed groups for API | `production,staging` |
| `ROSTR_CMD` | rostr command path | `rostr` |

### Setting Environment Variables

```bash
# Add to ~/.bashrc or ~/.zshrc
export ROSTR_UPTIMEKUMA_DB_PASS='your-secure-password'
export ROSTR_REGISTRATION_TOKEN='your-secure-token'
```

Or use an environment file:

```bash
# ~/.config/rostr/env
ROSTR_UPTIMEKUMA_DB_PASS=your-secure-password
ROSTR_REGISTRATION_TOKEN=your-secure-token
```

## Security

**Important:** Never store secrets in `config.yaml`. rostr will refuse to start if it detects secrets in the config file.

Detected patterns:
- `db_pass:`
- `password:`
- `token:`
- `secret:`
- `api_key:`

## Configuration Options

### defaults

Default values applied to new servers.

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `ssh_user` | string | `admin` | Default SSH username |
| `ssh_port` | int | `22` | Default SSH port |
| `os` | string | `ubuntu-22.04` | Default OS value |

### integrations.uptime_kuma

Uptime Kuma monitoring integration.

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `enabled` | bool | `false` | Enable integration |
| `ssh_host` | string | required | SSH host for remote execution |
| `docker_cmd` | string | `docker` | Docker command path |
| `db_user` | string | `kuma` | Database username |
| `db_name` | string | `uptimekuma` | Database name |
| `local_hostname` | string | null | Hostname for local detection |
| `monitor_defaults.type` | string | `ping` | Monitor type |
| `monitor_defaults.interval` | int | `60` | Check interval (seconds) |
| `monitor_defaults.maxretries` | int | `5` | Max retries before alert |
| `monitor_defaults.retry_interval` | int | `60` | Retry interval |
| `monitor_defaults.timeout` | int | `10` | Ping timeout |
| `monitor_defaults.ping_count` | int | `3` | Ping count per check |

### integrations.git_sync

Git auto-sync for inventory changes.

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `enabled` | bool | `false` | Enable auto-commit and push |

### paths

Override default paths.

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `inventory` | string | `~/.rostr/inventory` | Inventory directory |
| `generated` | string | `~/.rostr/generated` | Generated configs |
| `backups` | string | `~/.rostr/backups` | Backup directory |
| `logs` | string | `~/.rostr/logs` | Log directory |

## Example Configurations

### Minimal Configuration

```yaml
defaults:
  ssh_user: deploy
  os: ubuntu-24.04
```

### With Git Sync

```yaml
defaults:
  ssh_user: admin
  ssh_port: 22
  os: ubuntu-22.04

integrations:
  git_sync:
    enabled: true
```

### With Uptime Kuma

```yaml
defaults:
  ssh_user: admin
  os: ubuntu-24.04

integrations:
  uptime_kuma:
    enabled: true
    ssh_host: monitoring.example.com
    docker_cmd: /usr/bin/docker
    db_user: kuma
    db_name: uptimekuma
    local_hostname: monitoring
```

Then set the password:

```bash
export ROSTR_UPTIMEKUMA_DB_PASS='your-password'
```
