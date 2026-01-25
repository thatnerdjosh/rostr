# Changelog

All notable changes to rostr will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-01-25

### Added

- **Core Features**
  - YAML-based server inventory management
  - SSH config generation (`~/.rostr/generated/ssh_config`)
  - Ansible inventory generation (`~/.rostr/generated/ansible-inventory.yaml`)
  - hosts.txt generation for quick reference
  - Server add/remove/purge/move operations
  - CSV import/export for bulk operations
  - Interactive and CLI modes for all operations
  - Fuzzy hostname matching for SSH connections
  - Server search by hostname, IP, notes, or group
  - Validation for duplicate hostnames and IPs

- **New Commands**
  - `rostr init` - Guided setup wizard
  - `rostr doctor` - Diagnostics and health checks
  - `rostr update` - Update rostr from git repository
  - `rostr export` - Export inventory with optional anonymization

- **OS Auditing**
  - `rostr audit-os` - Compare inventory OS vs actual via parallel SSH
  - `--fix` flag to auto-update inventory with detected OS versions
  - Parallel execution with configurable worker count

- **Integrations**
  - Uptime Kuma monitoring integration (optional)
  - Git auto-sync for inventory changes (optional)
  - Registration API for cloud-init automation

- **Setup Wizards**
  - `rostr setup monitoring` - One-command Uptime Kuma + rootless Docker installation
  - `rostr setup automation` - Configure cloud-init registration with n8n
  - Auto-generated n8n workflow JSON (importable)
  - Auto-generated cloud-init templates per group
  - Secure token generation (64-character hex)
  - SSH key detection or ed25519 key generation

- **User Experience**
  - Catppuccin Macchiato theme for terminal output
  - Global `--dry-run` flag for all commands
  - Shell completions for Bash and Zsh
  - Rich terminal tables and progress indicators

- **Security**
  - Secrets must be stored in environment variables
  - Automatic detection and refusal if secrets found in config.yaml
  - No hardcoded credentials in codebase

### Security Notes

rostr requires Python 3.12+ and runs on Linux and macOS (Unix-only).

Secrets are loaded from environment variables:
- `ROSTR_UPTIMEKUMA_DB_PASS` - Uptime Kuma database password
- `ROSTR_REGISTRATION_TOKEN` - Registration API authentication token

[1.0.0]: https://github.com/wnstify/rostr/releases/tag/v1.0.0
