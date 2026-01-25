# rostr Usage Reference

Complete command reference for rostr.

## Global Options

```bash
rostr --version        # Show version
rostr --help           # Show help
rostr --dry-run CMD    # Preview changes without making them
```

## Commands

### init

Initialize rostr in the default or specified directory.

```bash
rostr init
```

Creates:
- Directory structure (`inventory/`, `generated/`, `backups/`, `logs/`)
- Default configuration (`config.yaml`)
- Default values (`inventory/_defaults.yaml`)
- Optionally prompts to create first server group

At the end, you'll be asked if you want to set up optional features:
- **Server monitoring** - Uptime Kuma with rootless Docker
- **Cloud-init automation** - Automatic server registration

Both default to YES (recommended). Run the suggested `rostr setup` commands to complete.

### doctor

Run diagnostics and check configuration.

```bash
rostr doctor
```

Checks:
- Python version
- Config file presence
- Directory permissions
- Git repository status
- Integration configuration
- Server count
- Monitoring status (if installed)
- Automation status (if configured)

### list

List all servers.

```bash
rostr list                    # All active servers
rostr list -g production      # Filter by group
rostr list --tag webserver    # Filter by tag
rostr list --all              # Include inactive
rostr list --json             # JSON output
rostr list --csv              # CSV output
rostr list -q                 # Hostnames only (for scripting)
```

### add

Add a new server.

```bash
# Interactive mode
rostr add

# CLI mode
rostr add --hostname web-01 --ip 10.0.1.10 -g production
rostr add --hostname web-01 --ip 10.0.1.10 -g production -o ubuntu-24.04
rostr add --hostname web-01 --ip 10.0.1.10 -g production -t webserver,docker
rostr add --hostname web-01 --ip 10.0.1.10 -g production -n "Primary web"

# Bulk import from CSV
rostr add --csv servers.csv
```

CSV format:
```csv
hostname,ip,group,os,tags,notes
web-01,10.0.1.10,production,ubuntu-24.04,"webserver,docker",Primary web
```

### remove

Mark a server as inactive (soft delete).

```bash
rostr remove web-01
```

The server remains in inventory with `active: false`. Use `purge` for permanent deletion.

### purge

Permanently delete a server.

```bash
rostr purge web-01
```

### move

Move a server to a different group.

```bash
rostr move web-01 staging
```

### info

Show detailed information about a server.

```bash
rostr info web-01
```

### ssh

SSH to a server with fuzzy hostname matching.

```bash
rostr ssh web-01        # Exact match
rostr ssh web           # Fuzzy match
rostr ssh prod          # Multiple matches - shows selection menu
```

### search

Search servers by hostname, IP, notes, or group.

```bash
rostr search prod
rostr search 10.0.1
rostr search "primary"
```

### sync

Regenerate all config files.

```bash
rostr sync
rostr --dry-run sync    # Preview changes
```

Generates:
- `generated/ssh_config`
- `generated/ansible-inventory.yaml`
- `generated/hosts.txt`

### validate

Check inventory for issues.

```bash
rostr validate
```

Checks:
- Duplicate hostnames
- Duplicate IP addresses
- Invalid IP formats
- Unusual hostname formats

### backup

Create timestamped backup.

```bash
rostr backup
```

Creates:
- `backups/YYYY-MM-DD_HHMMSS.csv`
- `backups/YYYY-MM-DD_HHMMSS.json`

### groups

List all groups with server counts.

```bash
rostr groups
```

### stats

Show statistics.

```bash
rostr stats
```

Shows:
- Total/active/inactive counts
- Servers by group
- Servers by OS

### edit

Open server's group file in $EDITOR.

```bash
rostr edit web-01
```

### export

Export inventory, optionally sanitized.

```bash
rostr export                        # YAML to backups/
rostr export --format json          # JSON format
rostr export --format csv           # CSV format
rostr export -o export.yaml         # Custom output path
rostr export --anonymize            # Anonymize IP addresses
```

### update

Update rostr from git repository.

```bash
rostr update
```

Requires rostr to be installed via git clone.

### audit-os

Audit OS versions by comparing inventory against actual servers.

```bash
rostr audit-os                      # Audit all servers
rostr audit-os -g production        # Audit one group
rostr audit-os -q                   # Only show mismatches
rostr audit-os --fix                # Auto-update inventory
rostr audit-os --fix -y             # Skip confirmation
rostr audit-os --workers 20         # Parallel connections
rostr audit-os --timeout 15         # SSH timeout
```

### uptime-sync

Sync inventory to Uptime Kuma (requires integration enabled).

```bash
rostr uptime-sync                   # Sync new/changed servers
rostr uptime-sync --full            # Include orphan removal
rostr --dry-run uptime-sync         # Preview changes
```

### setup

Setup wizards for optional features. During `rostr init`, you're prompted to enable these.

#### Monitoring Commands

```bash
rostr setup monitoring              # Install rootless Docker + Uptime Kuma
rostr setup monitoring-status       # Check container status
rostr setup monitoring-update       # Update to latest version
rostr setup monitoring-uninstall    # Remove installation
```

The monitoring setup installs:
- Rootless Docker (daemon runs as your user, not root)
- Uptime Kuma v2 monitoring dashboard
- MariaDB database for persistence
- Automatic daily backups at 2 AM
- ICMP ping support for network monitoring

#### Automation Commands

```bash
rostr setup automation              # Configure webhook + registration API
rostr setup automation-status       # Check service status
rostr setup automation-stop         # Stop registration API
rostr setup automation-restart      # Restart registration API
```

The automation setup configures:
- Registration API as a systemd user service (port 8888)
- Token-based authentication (64-character secure token)
- Cloud-init templates for each group (`~/.rostr/generated/cloud-init/`)
- n8n workflow template ready to import (`~/.rostr/generated/n8n/`)
- SSH key configuration (uses existing ed25519 key or generates new one)

After setup:
1. Import the n8n workflow JSON and configure the credential
2. Use the cloud-init template for your target group when provisioning new servers
3. New servers automatically register themselves on boot

## Environment Variables

| Variable | Description |
|----------|-------------|
| `ROSTR_HOME` | Override default directory (`~/.rostr`) |
| `ROSTR_UPTIMEKUMA_DB_PASS` | Uptime Kuma database password |
| `ROSTR_UPTIMEKUMA_SSH_HOST` | Override SSH host for Uptime Kuma |
| `ROSTR_REGISTRATION_TOKEN` | Registration API auth token |
| `ROSTR_ALLOWED_GROUPS` | Comma-separated allowed groups for API |

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | General error |
| 2 | Invalid usage |

## Shell Completions

### Bash

```bash
source ~/.rostr/completions/rostr.bash
# Or add to ~/.bashrc
```

### Zsh

```bash
source ~/.rostr/completions/rostr.zsh
# Or add to ~/.zshrc
```

## Examples

### Scripting

```bash
# Get all hostnames for a group
rostr list -g production -q | xargs -I{} ssh {} uptime

# Backup before bulk operation
rostr backup
rostr add --csv new-servers.csv

# Check connectivity
rostr list -q | parallel -j10 'ssh -o ConnectTimeout=5 {} hostname'
```

### Ansible Integration

```bash
# Use rostr inventory with Ansible
ansible -i ~/.rostr/generated/ansible-inventory.yaml all -m ping

# Target specific groups
ansible -i ~/.rostr/generated/ansible-inventory.yaml tag_webserver -m shell -a "uptime"
ansible -i ~/.rostr/generated/ansible-inventory.yaml os_ubuntu_24_04 -m apt -a "upgrade=yes"
```
