#!/usr/bin/env python3
"""
rostr - Server Infrastructure Management CLI

A lightweight, CLI-first server inventory system with YAML as the single source of truth.
"""

import csv
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import click
import yaml
from rich import box
from rich.console import Console
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.theme import Theme

# Version
__version__ = "1.0.0"

# Catppuccin Macchiato theme colors
CATPPUCCIN = Theme({
    "info": "#cad3f5",      # Text
    "success": "#a6da95",   # Green
    "warning": "#eed49f",   # Yellow
    "error": "#ed8796",     # Red
    "primary": "#c6a0f6",   # Mauve (accent)
    "dim": "#6e738d",       # Overlay0
    "cyan": "#8bd5ca",      # Teal
    "magenta": "#f5bde6",   # Pink
})

# Initialize Rich console with theme
console = Console(theme=CATPPUCCIN)

# Determine base directory from environment or default
def get_base_dir() -> Path:
    """Get base directory from environment or default."""
    env_home = os.environ.get("ROSTR_HOME")
    if env_home:
        return Path(env_home).expanduser()
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config:
        return Path(xdg_config) / "rostr"
    return Path.home() / ".rostr"

BASE_DIR = get_base_dir()
INVENTORY_DIR = BASE_DIR / "inventory" / "groups"
GENERATED_DIR = BASE_DIR / "generated"
BACKUPS_DIR = BASE_DIR / "backups"
LOGS_DIR = BASE_DIR / "logs"
CONFIG_FILE = BASE_DIR / "config.yaml"
DEFAULTS_FILE = BASE_DIR / "inventory" / "_defaults.yaml"

# Secret patterns to detect in config files
SECRET_PATTERNS = [
    r"db_pass\s*:",
    r"password\s*:",
    r"token\s*:",
    r"secret\s*:",
    r"api_key\s*:",
]


def check_secrets_in_config():
    """Check if config.yaml contains hardcoded secrets. Refuses to start if found."""
    if not CONFIG_FILE.exists():
        return

    content = CONFIG_FILE.read_text()
    for pattern in SECRET_PATTERNS:
        match = re.search(pattern, content, re.IGNORECASE)
        if match:
            # Check if the value is not empty or a placeholder
            line_start = content.rfind('\n', 0, match.start()) + 1
            line_end = content.find('\n', match.end())
            line = content[line_start:line_end if line_end != -1 else len(content)]

            # Allow if value is empty, placeholder, or env reference
            if ':' in line:
                value = line.split(':', 1)[1].strip()
                if value and value not in ('""', "''", "", "${", "$(", "env("):
                    if not value.startswith("${") and not value.startswith("$("):
                        console.print("[error]Security Error:[/error] Found potential secret in config.yaml")
                        console.print(f"[dim]Line: {line.strip()}[/dim]")
                        console.print("")
                        console.print("[warning]Secrets must be stored in environment variables, not config files.[/warning]")
                        console.print("")
                        console.print("Required environment variables:")
                        console.print("  [primary]ROSTR_UPTIMEKUMA_DB_PASS[/primary] - Uptime Kuma database password")
                        console.print("  [primary]ROSTR_REGISTRATION_TOKEN[/primary] - Registration API token")
                        console.print("")
                        console.print("Remove the secret from config.yaml and set the environment variable instead.")
                        sys.exit(1)


def ensure_directories():
    """Ensure all required directories exist."""
    for d in [INVENTORY_DIR, GENERATED_DIR, BACKUPS_DIR, LOGS_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def setup_logging():
    """Set up logging if logs directory exists."""
    if LOGS_DIR.exists():
        logging.basicConfig(
            filename=LOGS_DIR / "rostr.log",
            level=logging.INFO,
            format="%(asctime)s %(levelname)s  %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%SZ"
        )
    return logging.getLogger(__name__)


logger = setup_logging()


def load_config() -> Dict[str, Any]:
    """Load main configuration."""
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            return yaml.safe_load(f) or {}
    return {}


def load_defaults() -> Dict[str, Any]:
    """Load default values for servers."""
    if DEFAULTS_FILE.exists():
        with open(DEFAULTS_FILE) as f:
            data = yaml.safe_load(f) or {}
            return data.get("defaults", {})
    return {
        "ssh_user": "admin",
        "ssh_port": 22,
        "os": "ubuntu-22.04",
        "active": True
    }


def load_group(group_file: Path) -> Dict[str, Any]:
    """Load a group file."""
    if group_file.exists():
        with open(group_file) as f:
            return yaml.safe_load(f) or {}
    return {}


def save_group(group_file: Path, data: Dict[str, Any]):
    """Save a group file."""
    with open(group_file, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False, allow_unicode=True)


def get_all_groups() -> List[str]:
    """Get list of all group codes."""
    if not INVENTORY_DIR.exists():
        return []
    groups = []
    for f in INVENTORY_DIR.glob("*.yaml"):
        if f.name.startswith("_"):
            continue
        groups.append(f.stem)
    return sorted(groups)


def get_all_servers(include_inactive: bool = False) -> List[Dict[str, Any]]:
    """Get all servers across all groups."""
    defaults = load_defaults()
    servers = []

    if not INVENTORY_DIR.exists():
        return servers

    for group_file in INVENTORY_DIR.glob("*.yaml"):
        if group_file.name.startswith("_"):
            continue

        data = load_group(group_file)
        group_info = data.get("group", {})
        group_code = group_info.get("code", group_file.stem)

        for server in data.get("servers", []):
            # Apply defaults
            srv = {
                "hostname": server.get("hostname"),
                "ip": server.get("ip"),
                "group": group_code,
                "group_name": group_info.get("name", group_code),
                "os": server.get("os", defaults.get("os", "ubuntu-22.04")),
                "ssh_user": server.get("ssh_user", defaults.get("ssh_user", "admin")),
                "ssh_port": server.get("ssh_port", defaults.get("ssh_port", 22)),
                "tags": server.get("tags", []),
                "notes": server.get("notes", ""),
                "created_at": server.get("created_at", ""),
                "active": server.get("active", True),
            }

            if include_inactive or srv["active"]:
                servers.append(srv)

    # Sort by group, then hostname
    servers.sort(key=lambda x: (x["group"], x["hostname"]))
    return servers


def find_server(hostname: str, include_inactive: bool = False) -> Optional[Dict[str, Any]]:
    """Find a server by hostname."""
    for server in get_all_servers(include_inactive):
        if server["hostname"] == hostname:
            return server
    return None


def validate_ip(ip: str) -> bool:
    """Validate IPv4 address format."""
    pattern = r"^(\d{1,3}\.){3}\d{1,3}$"
    if not re.match(pattern, ip):
        return False
    parts = ip.split(".")
    return all(0 <= int(p) <= 255 for p in parts)


def validate_hostname(hostname: str) -> bool:
    """Validate hostname format."""
    pattern = r"^[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?$"
    return bool(re.match(pattern, hostname))


def check_duplicate_ip(ip: str, exclude_hostname: str = None) -> Optional[str]:
    """Check if IP is already used. Returns hostname if duplicate found."""
    for server in get_all_servers(include_inactive=True):
        if server["ip"] == ip and server["hostname"] != exclude_hostname:
            return server["hostname"]
    return None


def check_duplicate_hostname(hostname: str) -> bool:
    """Check if hostname already exists."""
    return find_server(hostname, include_inactive=True) is not None


def generate_ssh_config(dry_run: bool = False) -> int:
    """Generate SSH config file."""
    servers = get_all_servers()

    lines = [
        "# Auto-generated by rostr - DO NOT EDIT",
        f"# Last updated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC",
        f"# Total hosts: {len(servers)}",
        ""
    ]

    # Group servers by group
    groups = {}
    for srv in servers:
        group = srv["group"]
        if group not in groups:
            groups[group] = []
        groups[group].append(srv)

    for group in sorted(groups.keys()):
        lines.append(f"# === {group.upper()} ===")
        for srv in sorted(groups[group], key=lambda x: x["hostname"]):
            lines.append(f"Host {srv['hostname']}")
            lines.append(f"    HostName {srv['ip']}")
            lines.append(f"    User {srv['ssh_user']}")
            if srv["ssh_port"] != 22:
                lines.append(f"    Port {srv['ssh_port']}")
            lines.append("")

    if not dry_run:
        output_file = GENERATED_DIR / "ssh_config"
        with open(output_file, "w") as f:
            f.write("\n".join(lines))

    return len(servers)


def generate_ansible_inventory(dry_run: bool = False) -> int:
    """Generate Ansible inventory file."""
    servers = get_all_servers()

    inventory = {
        "all": {
            "children": {}
        }
    }

    # Group servers by group
    groups = {}
    tags_map = {}
    os_map = {}
    notes_map = {}

    for srv in servers:
        group = srv["group"].replace("-", "_")
        if group not in groups:
            groups[group] = {}

        host_data = {
            "ansible_host": srv["ip"],
            "ansible_user": srv["ssh_user"],
            "group": srv["group"],
            "os": srv["os"],
        }
        if srv["ssh_port"] != 22:
            host_data["ansible_port"] = srv["ssh_port"]
        if srv.get("notes"):
            host_data["notes"] = srv["notes"]

        groups[group][srv["hostname"]] = host_data

        # Track tags
        for tag in srv.get("tags", []):
            if tag not in tags_map:
                tags_map[tag] = []
            tags_map[tag].append(srv["hostname"])

        # Track OS
        os_key = srv["os"].replace(".", "_").replace("-", "_")
        if os_key not in os_map:
            os_map[os_key] = []
        os_map[os_key].append(srv["hostname"])

        # Track notes
        if srv.get("notes"):
            notes_key = srv["notes"].strip().lower().replace(" ", "_").replace("-", "_")
            if notes_key not in notes_map:
                notes_map[notes_key] = []
            notes_map[notes_key].append(srv["hostname"])

    # Add groups
    for group, hosts in sorted(groups.items()):
        inventory["all"]["children"][group] = {"hosts": hosts}

    # Add tag-based groups (prefix with tag_ to avoid conflicts)
    for tag, hostnames in sorted(tags_map.items()):
        tag_key = "tag_" + tag.replace("-", "_")
        inventory["all"]["children"][tag_key] = {
            "hosts": {h: None for h in hostnames}
        }

    # Add OS-based groups (prefix with os_ to avoid conflicts)
    for os_key, hostnames in sorted(os_map.items()):
        os_group_key = "os_" + os_key
        inventory["all"]["children"][os_group_key] = {
            "hosts": {h: None for h in hostnames}
        }

    # Add notes-based groups (prefix with notes_ to avoid conflicts)
    for notes_key, hostnames in sorted(notes_map.items()):
        notes_group_key = "notes_" + notes_key
        inventory["all"]["children"][notes_group_key] = {
            "hosts": {h: None for h in hostnames}
        }

    if not dry_run:
        output_file = GENERATED_DIR / "ansible-inventory.yaml"
        with open(output_file, "w") as f:
            yaml.dump(inventory, f, default_flow_style=False, sort_keys=False)

    return len(servers)


def generate_hosts_txt(dry_run: bool = False):
    """Generate simple hosts.txt file."""
    servers = get_all_servers()

    lines = [
        f"# Auto-generated by rostr - {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC",
        f"# Total: {len(servers)} servers",
        ""
    ]

    for srv in servers:
        lines.append(f"{srv['ip']}\t{srv['hostname']}")

    if not dry_run:
        output_file = GENERATED_DIR / "hosts.txt"
        with open(output_file, "w") as f:
            f.write("\n".join(lines))


def sync_all(dry_run: bool = False):
    """Regenerate all config files."""
    ssh_count = generate_ssh_config(dry_run)
    ansible_count = generate_ansible_inventory(dry_run)
    generate_hosts_txt(dry_run)
    return ssh_count, ansible_count


def is_uptime_kuma_enabled() -> bool:
    """Check if Uptime Kuma integration is enabled."""
    config = load_config()
    return config.get("integrations", {}).get("uptime_kuma", {}).get("enabled", False)


def is_git_sync_enabled() -> bool:
    """Check if git auto-sync is enabled."""
    config = load_config()
    return config.get("integrations", {}).get("git_sync", {}).get("enabled", False)


def git_sync_changes(operation: str, hostname: str, group: str = None,
                     old_group: str = None, dry_run: bool = False):
    """Commit and push inventory changes (if enabled)."""
    if not is_git_sync_enabled() or dry_run:
        return
    try:
        from rostr.git_sync import git_sync
        success, error = git_sync(operation, hostname, group, old_group)
        if success:
            console.print("[success]✓[/success] Git: committed and pushed")
        else:
            if error:
                console.print(f"[warning]![/warning] Git sync: {error}")
    except Exception as e:
        console.print(f"[warning]![/warning] Git sync: {e}")


def uptime_kuma_add_monitor(hostname: str, ip: str, tags: List[str] = None, dry_run: bool = False):
    """Add a monitor to Uptime Kuma (if enabled)."""
    if not is_uptime_kuma_enabled() or dry_run:
        return

    try:
        from rostr.uptime_kuma import create_monitor, restart_uptime_kuma
        monitor_id = create_monitor(hostname, ip, tags)
        console.print(f"[success]✓[/success] Uptime Kuma monitor created (ID: {monitor_id})")
        console.print("[dim]Restarting Uptime Kuma...[/dim]")
        restart_uptime_kuma()
        console.print("[success]✓[/success] Uptime Kuma restarted")
    except Exception as e:
        console.print(f"[warning]![/warning] Uptime Kuma sync failed: {e}")
        if logger:
            logger.warning(f"Uptime Kuma add failed for {hostname}: {e}")


def uptime_kuma_pause_monitor(hostname: str, dry_run: bool = False):
    """Pause a monitor in Uptime Kuma (if enabled)."""
    if not is_uptime_kuma_enabled() or dry_run:
        return

    try:
        from rostr.uptime_kuma import restart_uptime_kuma, set_monitor_active
        if set_monitor_active(hostname, False):
            console.print("[success]✓[/success] Uptime Kuma monitor paused")
            console.print("[dim]Restarting Uptime Kuma...[/dim]")
            restart_uptime_kuma()
            console.print("[success]✓[/success] Uptime Kuma restarted")
        else:
            console.print("[warning]![/warning] Monitor not found in Uptime Kuma")
    except Exception as e:
        console.print(f"[warning]![/warning] Uptime Kuma sync failed: {e}")
        if logger:
            logger.warning(f"Uptime Kuma pause failed for {hostname}: {e}")


def uptime_kuma_delete_monitor(hostname: str, dry_run: bool = False):
    """Delete a monitor from Uptime Kuma (if enabled)."""
    if not is_uptime_kuma_enabled() or dry_run:
        return

    try:
        from rostr.uptime_kuma import delete_monitor, restart_uptime_kuma
        if delete_monitor(hostname):
            console.print("[success]✓[/success] Uptime Kuma monitor deleted")
            console.print("[dim]Restarting Uptime Kuma...[/dim]")
            restart_uptime_kuma()
            console.print("[success]✓[/success] Uptime Kuma restarted")
        else:
            console.print("[warning]![/warning] Monitor not found in Uptime Kuma")
    except Exception as e:
        console.print(f"[warning]![/warning] Uptime Kuma sync failed: {e}")
        if logger:
            logger.warning(f"Uptime Kuma delete failed for {hostname}: {e}")


# Global options context
class Context:
    def __init__(self):
        self.dry_run = False


pass_context = click.make_pass_decorator(Context, ensure=True)


# CLI Commands
@click.group()
@click.version_option(version=__version__)
@click.option("--dry-run", is_flag=True, help="Show what would be done without making changes")
@click.pass_context
def cli(ctx, dry_run):
    """rostr - Server Infrastructure Management CLI

    A lightweight, CLI-first server inventory system with YAML as the single source of truth.
    Manage servers, generate SSH configs, Ansible inventories, and more.
    """
    ctx.ensure_object(Context)
    ctx.obj.dry_run = dry_run

    # Check for secrets in config (unless running init or doctor)
    if ctx.invoked_subcommand not in ('init', 'doctor', None):
        check_secrets_in_config()


@cli.command()
@pass_context
def init(ctx):
    """Initialize rostr in the current or default directory."""
    console.print("[primary]Welcome to rostr![/primary]\n")

    # Check for migration from old .rostr location
    old_base = Path.home() / ".rostr"
    if old_base.exists() and not BASE_DIR.exists() and os.environ.get("XDG_CONFIG_HOME"):
        if Confirm.ask(f"Found existing rostr config at {old_base}. Would you like to migrate to the new XDG location {BASE_DIR}?", default=True):
            shutil.copytree(old_base, BASE_DIR)
            console.print(f"[success]✓[/success] Migrated from {old_base} to {BASE_DIR}")
            console.print("You can now remove the old directory if desired.\n")

    # Check if already initialized
    if CONFIG_FILE.exists():
        if not Confirm.ask(f"rostr is already initialized at {BASE_DIR}. Reinitialize?", default=False):
            console.print("[warning]Cancelled.[/warning]")
            return

    console.print("Creating directory structure...")

    # Create directories
    dirs_to_create = [
        INVENTORY_DIR,
        GENERATED_DIR,
        BACKUPS_DIR,
        LOGS_DIR,
    ]

    for d in dirs_to_create:
        d.mkdir(parents=True, exist_ok=True)
        console.print(f"  [success]✓[/success] {d}")

    # Create defaults file
    defaults_content = """# Default values for server entries
# These can be overridden per-server in group files

defaults:
  ssh_user: admin
  ssh_port: 22
  os: ubuntu-22.04
  active: true
"""
    if not DEFAULTS_FILE.exists():
        with open(DEFAULTS_FILE, "w") as f:
            f.write(defaults_content)
        console.print(f"  [success]✓[/success] {DEFAULTS_FILE}")

    # Create config file
    config_content = f"""# rostr configuration
# See docs/CONFIGURATION.md for all options

defaults:
  ssh_user: admin
  ssh_port: 22
  os: ubuntu-22.04

integrations:
  # Uptime Kuma monitoring integration (optional)
  # See docs/UPTIME-KUMA.md for setup instructions
  uptime_kuma:
    enabled: false
    ssh_host: your-monitoring-server
    docker_cmd: docker
    db_user: kuma
    # IMPORTANT: Set ROSTR_UPTIMEKUMA_DB_PASS environment variable
    # Do NOT put the password in this file
    db_name: uptimekuma
    monitor_defaults:
      type: ping
      interval: 60
      maxretries: 5
      retry_interval: 60
      timeout: 10
      ping_count: 3

  # Git auto-sync (optional)
  git_sync:
    enabled: false

paths:
  inventory: {BASE_DIR}/inventory
  generated: {BASE_DIR}/generated
  backups: {BASE_DIR}/backups
  logs: {BASE_DIR}/logs
"""
    if not CONFIG_FILE.exists():
        with open(CONFIG_FILE, "w") as f:
            f.write(config_content)
        console.print(f"  [success]✓[/success] {CONFIG_FILE}")

    # Create .gitkeep in generated
    gitkeep = GENERATED_DIR / ".gitkeep"
    gitkeep.touch()

    console.print("")

    # Ask to create first group
    if Confirm.ask("Would you like to create your first server group?", default=True):
        group_name = Prompt.ask("Group name", default="production")
        group_desc = Prompt.ask("Group description (optional)", default="")

        group_file = INVENTORY_DIR / f"{group_name}.yaml"
        group_content = {
            "group": {
                "name": group_name.replace("-", " ").title(),
                "code": group_name,
                "description": group_desc
            },
            "servers": []
        }

        with open(group_file, "w") as f:
            yaml.dump(group_content, f, default_flow_style=False, sort_keys=False)

        console.print(f"\n[success]✓[/success] Created {group_file}")

    # Optional features recommendation (at the very end)
    console.print()
    from rich.panel import Panel
    console.print(Panel.fit(
        "[bold]Optional Features (Recommended)[/bold]\n\n"
        "[cyan]Server Monitoring[/cyan]\n"
        "Install Uptime Kuma with rootless Docker:\n"
        "  - Monitoring dashboard with alerts\n"
        "  - Automatic daily backups\n"
        "  - ICMP ping support\n\n"
        "[cyan]Cloud-Init Automation[/cyan]\n"
        "Automatic server registration via n8n:\n"
        "  - New servers register themselves on boot\n"
        "  - Webhook integration with n8n\n"
        "  - No manual inventory updates needed",
        title="Optional",
        border_style="blue"
    ))

    setup_monitoring = Confirm.ask(
        "Set up server monitoring (Uptime Kuma)?",
        default=True  # YES by default (recommended)
    )

    setup_automation = Confirm.ask(
        "Set up cloud-init automation (n8n)?",
        default=True  # YES by default (recommended)
    )

    if setup_monitoring or setup_automation:
        console.print()
        console.print("[dim]Run these commands to complete setup:[/dim]")
        if setup_monitoring:
            console.print("[bold cyan]  rostr setup monitoring[/bold cyan]")
        if setup_automation:
            console.print("[bold cyan]  rostr setup automation[/bold cyan]")
        console.print()

    # Build next steps list
    next_steps = []
    if setup_monitoring:
        next_steps.append("[yellow]-> Set up monitoring: [bold]rostr setup monitoring[/bold][/yellow]")
    if setup_automation:
        next_steps.append("[yellow]-> Set up automation: [bold]rostr setup automation[/bold][/yellow]")
    next_steps.extend([
        "1. Edit config.yaml with your settings",
        "2. Add your first server: [cyan]rostr add[/cyan]",
        "3. Generate configs: [cyan]rostr sync[/cyan]",
        f"4. Include in SSH: [dim]echo \"Include {BASE_DIR}/generated/ssh_config\" >> ~/.ssh/config[/dim]",
    ])

    console.print("\n[primary]Next steps:[/primary]")
    for step in next_steps:
        console.print(f"  {step}")


@cli.command()
@pass_context
def doctor(ctx):
    """Run diagnostics and check configuration."""
    console.print("[primary]rostr diagnostics[/primary]\n")

    issues = []

    # Python version
    py_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info >= (3, 12):
        console.print(f"[success]✓[/success] Python version: {py_version}")
    else:
        console.print(f"[warning]![/warning] Python version: {py_version} (3.12+ recommended)")
        issues.append("Upgrade to Python 3.12+")

    # Config file
    if CONFIG_FILE.exists():
        console.print(f"[success]✓[/success] Config file: {CONFIG_FILE}")
    else:
        console.print("[error]✗[/error] Config file: Not found")
        issues.append(f"Run 'rostr init' to create config at {CONFIG_FILE}")

    # Inventory directory
    if INVENTORY_DIR.exists():
        console.print(f"[success]✓[/success] Inventory directory: {INVENTORY_DIR}")
    else:
        console.print("[error]✗[/error] Inventory directory: Not found")
        issues.append("Run 'rostr init' to create directories")

    # Write permissions
    try:
        test_file = GENERATED_DIR / ".test"
        test_file.touch()
        test_file.unlink()
        console.print("[success]✓[/success] Write permissions: OK")
    except Exception as e:
        console.print(f"[error]✗[/error] Write permissions: {e}")
        issues.append(f"Check write permissions on {GENERATED_DIR}")

    # Git repository
    git_dir = BASE_DIR / ".git"
    if git_dir.exists():
        console.print("[success]✓[/success] Git repository: Initialized")

        # Check for remote
        try:
            result = subprocess.run(
                ["git", "remote", "-v"],
                cwd=BASE_DIR,
                capture_output=True,
                text=True
            )
            if result.stdout.strip():
                console.print("[success]✓[/success] Git remote: Configured")
            else:
                console.print("[warning]![/warning] Git remote: Not configured")
                issues.append("Configure git remote: git remote add origin <url>")
        except Exception:
            pass
    else:
        console.print("[dim]○[/dim] Git repository: Not initialized")

    # Uptime Kuma
    if is_uptime_kuma_enabled():
        console.print("[success]✓[/success] Uptime Kuma: Enabled")

        # Check for database password
        if os.environ.get("ROSTR_UPTIMEKUMA_DB_PASS"):
            console.print("[success]✓[/success] Uptime Kuma DB password: Set via environment")
        else:
            console.print("[warning]![/warning] Uptime Kuma DB password: Not set")
            issues.append("Set ROSTR_UPTIMEKUMA_DB_PASS environment variable")
    else:
        console.print("[dim]○[/dim] Uptime Kuma: Disabled (optional)")

    # Registration API
    if os.environ.get("ROSTR_REGISTRATION_TOKEN"):
        console.print("[success]✓[/success] Registration API token: Set via environment")
    else:
        console.print("[dim]○[/dim] Registration API: Not configured (optional)")

    # Server count
    servers = get_all_servers(include_inactive=True)
    groups = get_all_groups()
    console.print(f"[success]✓[/success] Total servers: {len(servers)} across {len(groups)} groups")

    # Monitoring status (if enabled)
    config = load_config()
    if config.get("monitoring", {}).get("installed"):
        console.print()
        console.print("[primary]Monitoring:[/primary]")

        # Find docker command (may be in ~/bin for rootless)
        docker_cmd = "docker"
        home_docker = Path.home() / "bin" / "docker"
        if home_docker.exists():
            docker_cmd = str(home_docker)

        # Check if Docker is accessible
        try:
            result = subprocess.run([docker_cmd, "ps"], capture_output=True)
            if result.returncode != 0:
                console.print("  Docker: [red]Not accessible[/red]")
                issues.append("Docker is not accessible for monitoring")
            else:
                # Check Uptime Kuma container
                result = subprocess.run(
                    [docker_cmd, "ps", "--filter", "name=uptime-kuma", "--format", "{{.Status}}"],
                    capture_output=True, text=True
                )
                if result.stdout.strip():
                    if "healthy" in result.stdout.lower():
                        console.print("  Uptime Kuma: [success]Running (healthy)[/success]")
                    elif "Up" in result.stdout:
                        console.print("  Uptime Kuma: [warning]Running (not yet healthy)[/warning]")
                    else:
                        console.print("  Uptime Kuma: [error]Not running[/error]")
                        issues.append("Uptime Kuma container is not running")
                else:
                    console.print("  Uptime Kuma: [error]Container not found[/error]")
                    issues.append("Uptime Kuma container not found")

                # Check MariaDB container
                result = subprocess.run(
                    [docker_cmd, "ps", "--filter", "name=mariadb", "--format", "{{.Status}}"],
                    capture_output=True, text=True
                )
                if "healthy" in result.stdout.lower():
                    console.print("  MariaDB: [success]Running (healthy)[/success]")
                elif result.stdout.strip():
                    console.print("  MariaDB: [warning]Running[/warning]")
                else:
                    console.print("  MariaDB: [error]Not running[/error]")
                    issues.append("MariaDB container not running")
        except FileNotFoundError:
            console.print("  Docker: [red]Not installed[/red]")
            issues.append("Docker not found")

    # Automation status (if enabled)
    if config.get("automation", {}).get("enabled"):
        console.print()
        console.print("[primary]Automation:[/primary]")

        # Check if service is running
        result = subprocess.run(
            ["systemctl", "--user", "is-active", "rostr-registration"],
            capture_output=True, text=True
        )
        status = result.stdout.strip()
        if status == "active":
            console.print("  Registration API: [success]Running[/success]")

            # Check health endpoint
            api_port = config.get("automation", {}).get("api_port", 8888)
            try:
                health_result = subprocess.run(
                    ["curl", "-s", f"http://localhost:{api_port}/health"],
                    capture_output=True, text=True, timeout=5
                )
                if health_result.returncode == 0 and "ok" in health_result.stdout.lower():
                    console.print("  Health endpoint: [success]OK[/success]")
                else:
                    console.print("  Health endpoint: [warning]Not responding[/warning]")
            except Exception:
                console.print("  Health endpoint: [warning]Could not check[/warning]")
        else:
            console.print(f"  Registration API: [error]{status}[/error]")
            issues.append("Registration API service is not running")

    # Summary
    if issues:
        console.print("\n[warning]Suggestions:[/warning]")
        for issue in issues:
            console.print(f"  [dim]•[/dim] {issue}")
    else:
        console.print("\n[success]All checks passed![/success]")


@cli.command()
@pass_context
def update(ctx):
    """Update rostr from git repository."""
    console.print("[primary]Checking for updates...[/primary]\n")

    git_dir = BASE_DIR / ".git"
    if not git_dir.exists():
        console.print("[error]Not a git repository.[/error]")
        console.print("[dim]rostr must be installed via git clone to use update.[/dim]")
        return

    # Get current version
    console.print(f"Current: v{__version__}")

    try:
        # Fetch updates
        result = subprocess.run(
            ["git", "fetch", "origin"],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode != 0:
            console.print(f"[error]Failed to fetch updates:[/error] {result.stderr}")
            return

        # Check if behind
        result = subprocess.run(
            ["git", "rev-list", "--count", "HEAD..origin/main"],
            cwd=BASE_DIR,
            capture_output=True,
            text=True
        )

        commits_behind = int(result.stdout.strip()) if result.stdout.strip() else 0

        if commits_behind == 0:
            console.print("[success]Already up to date![/success]")
            return

        console.print(f"[primary]{commits_behind} new commits available[/primary]")

        if ctx.dry_run:
            console.print("[dim]Dry run - not updating[/dim]")
            return

        if not Confirm.ask("Update now?", default=True):
            console.print("[warning]Cancelled.[/warning]")
            return

        # Pull updates
        result = subprocess.run(
            ["git", "pull", "origin", "main"],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=60
        )

        if result.returncode != 0:
            console.print(f"[error]Failed to pull updates:[/error] {result.stderr}")
            return

        console.print("[success]✓[/success] git pull completed")
        console.print("\n[primary]rostr has been updated![/primary]")
        console.print("Run 'rostr doctor' to verify installation.")

    except subprocess.TimeoutExpired:
        console.print("[error]Operation timed out.[/error]")
    except Exception as e:
        console.print(f"[error]Error:[/error] {e}")


@cli.command("export")
@click.option("--format", "fmt", type=click.Choice(["yaml", "json", "csv"]), default="yaml", help="Export format")
@click.option("--output", "-o", type=click.Path(), help="Output file path")
@click.option("--anonymize", is_flag=True, help="Anonymize IP addresses")
@pass_context
def export_cmd(ctx, fmt, output, anonymize):
    """Export inventory (optionally sanitized for sharing)."""
    servers = get_all_servers(include_inactive=True)

    if not servers:
        console.print("[warning]No servers to export.[/warning]")
        return

    console.print(f"[primary]Exporting inventory ({fmt})...[/primary]")

    # Prepare data
    export_data = []
    for srv in servers:
        entry = {
            "hostname": srv["hostname"],
            "ip": srv["ip"],
            "group": srv["group"],
            "os": srv["os"],
            "tags": srv["tags"],
            "notes": srv["notes"],
            "active": srv["active"]
        }

        if anonymize:
            # Replace IP with placeholder based on position
            parts = entry["ip"].split(".")
            entry["ip"] = f"10.0.{parts[2]}.{parts[3]}"

        export_data.append(entry)

    # Generate output
    if fmt == "yaml":
        content = yaml.dump({"servers": export_data}, default_flow_style=False, sort_keys=False)
        ext = ".yaml"
    elif fmt == "json":
        content = json.dumps({"servers": export_data}, indent=2)
        ext = ".json"
    else:  # csv
        import io
        output_io = io.StringIO()
        fieldnames = ["hostname", "ip", "group", "os", "tags", "notes", "active"]
        writer = csv.DictWriter(output_io, fieldnames=fieldnames)
        writer.writeheader()
        for entry in export_data:
            row = entry.copy()
            row["tags"] = ",".join(row["tags"])
            writer.writerow(row)
        content = output_io.getvalue()
        ext = ".csv"

    # Write or print
    if output:
        output_path = Path(output)
    else:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        output_path = BACKUPS_DIR / f"export-{timestamp}{ext}"

    if ctx.dry_run:
        console.print(f"[dim]Would write to: {output_path}[/dim]")
        console.print("[dim]Content preview:[/dim]")
        console.print(content[:500])
        if len(content) > 500:
            console.print(f"[dim]... ({len(content)} total characters)[/dim]")
        return

    with open(output_path, "w") as f:
        f.write(content)

    console.print(f"[success]✓[/success] {len(servers)} servers exported")
    if anonymize:
        console.print("[success]✓[/success] IPs anonymized")
    console.print(f"\nExported to: [cyan]{output_path}[/cyan]")


@cli.command()
@click.option("-g", "--group", help="Filter by group")
@click.option("--tag", help="Filter by tag")
@click.option("--all", "show_all", is_flag=True, help="Include inactive servers")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.option("--csv", "as_csv", is_flag=True, help="Output as CSV")
@click.option("-q", "--quiet", is_flag=True, help="Hostnames only")
@pass_context
def list(ctx, group, tag, show_all, as_json, as_csv, quiet):
    """List all servers."""
    servers = get_all_servers(include_inactive=show_all)

    # Filter by group
    if group:
        servers = [s for s in servers if s["group"] == group]

    # Filter by tag
    if tag:
        servers = [s for s in servers if tag in s.get("tags", [])]

    if not servers:
        console.print("[warning]No servers found.[/warning]")
        return

    # Output formats
    if quiet:
        for srv in servers:
            print(srv["hostname"])
        return

    if as_json:
        print(json.dumps(servers, indent=2, default=str))
        return

    if as_csv:
        writer = csv.DictWriter(
            sys.stdout,
            fieldnames=["hostname", "ip", "group", "os", "tags", "ssh_user", "active"]
        )
        writer.writeheader()
        for srv in servers:
            row = srv.copy()
            row["tags"] = ",".join(row.get("tags", []))
            writer.writerow({k: row.get(k, "") for k in writer.fieldnames})
        return

    # Rich table output
    table = Table(box=box.SIMPLE)
    table.add_column("GROUP", style="cyan")
    table.add_column("HOSTNAME", style="success")
    table.add_column("IP", style="info")
    table.add_column("OS", style="warning")
    table.add_column("TAGS", style="magenta")

    if show_all:
        table.add_column("STATUS", style="error")

    for srv in servers:
        tags_str = ", ".join(srv.get("tags", []))
        row = [srv["group"], srv["hostname"], srv["ip"], srv["os"], tags_str]
        if show_all:
            status = "[success]active[/success]" if srv["active"] else "[error]inactive[/error]"
            row.append(status)
        table.add_row(*row)

    console.print(table)

    # Summary
    groups_count = len(set(s["group"] for s in servers))
    console.print(f"\n[dim]Total: {len(servers)} servers across {groups_count} groups[/dim]")


@cli.command()
@click.option("--csv", "csv_file", type=click.Path(exists=True), help="Import from CSV file")
@click.option("--hostname", help="Server hostname")
@click.option("-i", "--ip", help="Server IP address")
@click.option("-g", "--group", help="Server group")
@click.option("-o", "--os", "os_val", help="Operating system (default: from config)")
@click.option("-t", "--tags", help="Tags (comma-separated)")
@click.option("-n", "--notes", help="Notes")
@pass_context
def add(ctx, csv_file, hostname, ip, group, os_val, tags, notes):
    """Add a new server (interactive or via CLI options)."""
    dry_run = ctx.dry_run

    if csv_file:
        import_csv(csv_file, dry_run)
        return

    defaults = load_defaults()
    groups = get_all_groups()

    # CLI mode if hostname provided
    if hostname:
        if not ip:
            console.print("[error]IP address is required (--ip)[/error]")
            return
        if not group:
            console.print("[error]Group is required (--group)[/error]")
            return
        if not validate_hostname(hostname):
            console.print("[error]Invalid hostname format.[/error]")
            return
        if not validate_ip(ip):
            console.print("[error]Invalid IP address format.[/error]")
            return

        os_val = os_val or defaults.get("os", "ubuntu-22.04")
        tags = [t.strip() for t in tags.split(",") if t.strip()] if tags else []
        notes = notes or ""
    else:
        # Interactive mode
        console.print("[primary]Add New Server[/primary]\n")

        # Group selection
        if groups:
            console.print(f"[dim]Available groups: {', '.join(groups)}[/dim]")
        group = Prompt.ask("Group")

        if not group:
            console.print("[error]Group is required.[/error]")
            return

        # Hostname
        hostname = Prompt.ask("Hostname")
        if not hostname:
            console.print("[error]Hostname is required.[/error]")
            return

        if not validate_hostname(hostname):
            console.print("[error]Invalid hostname format.[/error]")
            return

        # IP Address
        ip = Prompt.ask("IP Address")
        if not ip:
            console.print("[error]IP address is required.[/error]")
            return

        if not validate_ip(ip):
            console.print("[error]Invalid IP address format.[/error]")
            return

        # OS
        os_default = defaults.get("os", "ubuntu-22.04")
        os_val = Prompt.ask("OS", default=os_default)

        # Tags
        tags_input = Prompt.ask("Tags (comma-separated)", default="")
        tags = [t.strip() for t in tags_input.split(",") if t.strip()]

        # Notes
        notes = Prompt.ask("Notes (optional)", default="")

    # Validation
    console.print("\n[primary]Validating...[/primary]")

    if check_duplicate_hostname(hostname):
        console.print(f"[error]Error: Hostname '{hostname}' already exists.[/error]")
        raise SystemExit(1)

    dup_host = check_duplicate_ip(ip)
    if dup_host:
        console.print(f"[error]Error: IP '{ip}' already used by '{dup_host}'.[/error]")
        raise SystemExit(1)

    console.print("[success]✓[/success] IP is unique")
    console.print("[success]✓[/success] Hostname is unique")
    console.print("[success]✓[/success] IP format valid")

    if dry_run:
        console.print(f"\n[dim]Dry run - would add {hostname} ({ip}) to {group}[/dim]")
        return

    # Add server
    add_server_to_group(group, hostname, ip, os_val, tags, notes, defaults, dry_run)

    console.print(f"\n[success]Server {hostname} added successfully.[/success]")


def add_server_to_group(group: str, hostname: str, ip: str, os_val: str,
                        tags: List[str], notes: str, defaults: Dict, dry_run: bool = False):
    """Add a server to a group file."""
    group_file = INVENTORY_DIR / f"{group}.yaml"

    if group_file.exists():
        data = load_group(group_file)
    else:
        data = {
            "group": {
                "name": group.replace("-", " ").title(),
                "code": group,
                "description": ""
            },
            "servers": []
        }

    server_entry = {
        "hostname": hostname,
        "ip": ip,
        "os": os_val,
        "tags": tags if tags else [],
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "active": True
    }

    if notes:
        server_entry["notes"] = notes

    data.setdefault("servers", []).append(server_entry)

    if not dry_run:
        save_group(group_file, data)
        logger.info(f"Added server {hostname} to group {group}")

    # Auto-sync
    ssh_count, _ = sync_all(dry_run)
    console.print(f"[success]✓[/success] SSH config updated ({ssh_count} hosts)")
    console.print("[success]✓[/success] Ansible inventory updated")

    # Uptime Kuma sync
    uptime_kuma_add_monitor(hostname, ip, tags, dry_run)

    # Git sync
    git_sync_changes("add", hostname, group, dry_run=dry_run)


def import_csv(csv_file: str, dry_run: bool = False):
    """Import servers from CSV file."""
    defaults = load_defaults()

    console.print(f"[primary]Importing from {csv_file}...[/primary]\n")

    imported = 0
    skipped = 0
    errors = []

    with open(csv_file, newline="") as f:
        reader = csv.DictReader(f)

        for row in reader:
            hostname = row.get("hostname", "").strip()
            ip = row.get("ip", "").strip()
            group = row.get("group", "").strip()

            if not hostname or not ip or not group:
                errors.append(f"Missing required field in row: {row}")
                continue

            if not validate_hostname(hostname):
                errors.append(f"Invalid hostname: {hostname}")
                continue

            if not validate_ip(ip):
                errors.append(f"Invalid IP for {hostname}: {ip}")
                continue

            if check_duplicate_hostname(hostname):
                console.print(f"[warning]Skipped {hostname} (duplicate hostname)[/warning]")
                skipped += 1
                continue

            dup = check_duplicate_ip(ip)
            if dup:
                console.print(f"[warning]Skipped {hostname} (IP used by {dup})[/warning]")
                skipped += 1
                continue

            # Parse optional fields
            os_val = row.get("os", "").strip() or defaults.get("os", "ubuntu-22.04")
            tags_str = row.get("tags", "").strip()
            tags = [t.strip() for t in tags_str.split(",") if t.strip()]
            notes = row.get("notes", "").strip()

            if not dry_run:
                # Add to group
                group_file = INVENTORY_DIR / f"{group}.yaml"

                if group_file.exists():
                    data = load_group(group_file)
                else:
                    data = {
                        "group": {
                            "name": group.replace("-", " ").title(),
                            "code": group,
                            "description": ""
                        },
                        "servers": []
                    }

                server_entry = {
                    "hostname": hostname,
                    "ip": ip,
                    "os": os_val,
                    "tags": tags,
                    "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                    "active": True
                }

                if notes:
                    server_entry["notes"] = notes

                ssh_user = row.get("ssh_user", "").strip()
                if ssh_user and ssh_user != defaults.get("ssh_user"):
                    server_entry["ssh_user"] = ssh_user

                ssh_port = row.get("ssh_port", "").strip()
                if ssh_port and ssh_port != "22":
                    server_entry["ssh_port"] = int(ssh_port)

                data.setdefault("servers", []).append(server_entry)
                save_group(group_file, data)

            console.print(f"[success]✓[/success] {hostname} ({group})")
            imported += 1

    # Sync after import
    console.print("\n[primary]Syncing...[/primary]")
    ssh_count, ansible_count = sync_all(dry_run)

    console.print(f"\n[success]✓[/success] Imported {imported} servers")
    if skipped:
        console.print(f"[warning]✓[/warning] Skipped {skipped} (duplicates)")
    console.print(f"[success]✓[/success] SSH config updated ({ssh_count} hosts)")
    console.print("[success]✓[/success] Ansible inventory updated")

    if errors:
        console.print(f"\n[error]Errors ({len(errors)}):[/error]")
        for err in errors[:10]:
            console.print(f"  [error]- {err}[/error]")

    logger.info(f"CSV import: {imported} imported, {skipped} skipped")

    # Uptime Kuma sync (single restart at end for bulk import)
    if imported > 0 and is_uptime_kuma_enabled() and not dry_run:
        try:
            from rostr.uptime_kuma import full_sync, restart_uptime_kuma
            servers = get_all_servers()
            result = full_sync(servers, remove_orphans=False)
            console.print(f"[success]✓[/success] Uptime Kuma: {result['added']} added, {result['updated']} updated")
            console.print("[dim]Restarting Uptime Kuma...[/dim]")
            restart_uptime_kuma()
            console.print("[success]✓[/success] Uptime Kuma restarted")
        except Exception as e:
            console.print(f"[warning]![/warning] Uptime Kuma sync failed: {e}")

    # Git sync
    if imported > 0:
        git_sync_changes("import", str(imported), dry_run=dry_run)


@cli.command()
@click.argument("hostname")
@pass_context
def remove(ctx, hostname):
    """Mark a server as inactive (decommissioned)."""
    dry_run = ctx.dry_run
    server = find_server(hostname, include_inactive=True)

    if not server:
        console.print(f"[error]Server '{hostname}' not found.[/error]")
        return

    if not server["active"]:
        console.print(f"[warning]Server '{hostname}' is already inactive.[/warning]")
        return

    # Show server info
    console.print(f"\n[primary]Server:[/primary] {server['hostname']}")
    console.print(f"[primary]Group:[/primary]  {server['group']}")
    console.print(f"[primary]IP:[/primary]     {server['ip']}")
    console.print(f"[primary]OS:[/primary]     {server['os']}")
    console.print(f"[primary]Added:[/primary]  {server['created_at']}")

    if dry_run:
        console.print(f"\n[dim]Dry run - would mark {hostname} as inactive[/dim]")
        return

    # Confirm
    if not Confirm.ask("\nAre you sure you want to decommission this server?", default=False):
        console.print("[warning]Cancelled.[/warning]")
        return

    # Update the server
    group_file = INVENTORY_DIR / f"{server['group']}.yaml"
    data = load_group(group_file)

    for srv in data.get("servers", []):
        if srv["hostname"] == hostname:
            srv["active"] = False
            break

    save_group(group_file, data)

    # Sync
    ssh_count, _ = sync_all()

    console.print("\n[success]✓[/success] Marked as inactive")
    console.print(f"[success]✓[/success] SSH config updated ({ssh_count} hosts)")
    console.print("[success]✓[/success] Ansible inventory updated")

    # Uptime Kuma sync
    uptime_kuma_pause_monitor(hostname)

    console.print(f"\n[dim]Use 'rostr purge {hostname}' to permanently delete.[/dim]")

    logger.info(f"Decommissioned server {hostname}")

    # Git sync
    git_sync_changes("remove", hostname, server["group"])


@cli.command()
@click.argument("hostname")
@pass_context
def purge(ctx, hostname):
    """Permanently delete a server entry."""
    dry_run = ctx.dry_run
    server = find_server(hostname, include_inactive=True)

    if not server:
        console.print(f"[error]Server '{hostname}' not found.[/error]")
        return

    if dry_run:
        console.print(f"[dim]Dry run - would permanently delete {hostname}[/dim]")
        return

    if not Confirm.ask(f"Permanently delete '{hostname}'?", default=False):
        console.print("[warning]Cancelled.[/warning]")
        return

    # Remove from group file
    group_file = INVENTORY_DIR / f"{server['group']}.yaml"
    data = load_group(group_file)

    data["servers"] = [s for s in data.get("servers", []) if s["hostname"] != hostname]
    save_group(group_file, data)

    sync_all()

    console.print(f"[success]✓[/success] Server '{hostname}' permanently deleted.")

    # Uptime Kuma sync
    uptime_kuma_delete_monitor(hostname)

    logger.info(f"Purged server {hostname}")

    # Git sync
    git_sync_changes("purge", hostname, server["group"])


@cli.command()
@click.argument("hostname")
def info(hostname):
    """Show server details."""
    server = find_server(hostname, include_inactive=True)

    if not server:
        console.print(f"[error]Server '{hostname}' not found.[/error]")
        return

    console.print(f"\n[primary]Server: {server['hostname']}[/primary]")
    console.print(f"[primary]Group:[/primary]      {server['group']} ({server['group_name']})")
    console.print(f"[primary]IP:[/primary]         {server['ip']}")
    console.print(f"[primary]OS:[/primary]         {server['os']}")
    console.print(f"[primary]SSH User:[/primary]   {server['ssh_user']}")
    console.print(f"[primary]SSH Port:[/primary]   {server['ssh_port']}")
    console.print(f"[primary]Tags:[/primary]       {', '.join(server.get('tags', [])) or 'none'}")
    console.print(f"[primary]Notes:[/primary]      {server.get('notes', '') or 'none'}")
    console.print(f"[primary]Created:[/primary]    {server['created_at']}")
    status = "[success]active[/success]" if server["active"] else "[error]inactive[/error]"
    console.print(f"[primary]Status:[/primary]     {status}")


@cli.command("ssh")
@click.argument("query")
def ssh_connect(query):
    """SSH to a server (with fuzzy matching)."""
    servers = get_all_servers()

    # Exact match
    exact = [s for s in servers if s["hostname"] == query]
    if len(exact) == 1:
        do_ssh(exact[0])
        return

    # Partial match
    matches = [s for s in servers if query.lower() in s["hostname"].lower()]

    if not matches:
        console.print(f"[error]No servers matching '{query}'.[/error]")
        return

    if len(matches) == 1:
        do_ssh(matches[0])
        return

    # Multiple matches - show menu
    console.print("[primary]Multiple matches found:[/primary]")
    for i, srv in enumerate(matches, 1):
        console.print(f"  {i}) {srv['hostname']} ({srv['ip']})")

    choice = Prompt.ask(f"Select [1-{len(matches)}]")
    try:
        idx = int(choice) - 1
        if 0 <= idx < len(matches):
            do_ssh(matches[idx])
        else:
            console.print("[error]Invalid selection.[/error]")
    except ValueError:
        console.print("[error]Invalid selection.[/error]")


def do_ssh(server: Dict):
    """Execute SSH connection."""
    console.print(f"[dim]Connecting to {server['hostname']}...[/dim]")
    cmd = ["ssh", server["hostname"]]
    os.execvp("ssh", cmd)


@cli.command()
@click.argument("query")
def search(query):
    """Search servers by hostname, IP, or notes."""
    servers = get_all_servers(include_inactive=True)
    query_lower = query.lower()

    matches = []
    for srv in servers:
        if (query_lower in srv["hostname"].lower() or
            query_lower in srv["ip"] or
            query_lower in srv.get("notes", "").lower() or
            query_lower in srv["group"].lower()):
            matches.append(srv)

    if not matches:
        console.print(f"[warning]No matches for '{query}'.[/warning]")
        return

    table = Table(box=box.SIMPLE)
    table.add_column("GROUP", style="cyan")
    table.add_column("HOSTNAME", style="success")
    table.add_column("IP", style="info")
    table.add_column("STATUS")

    for srv in matches:
        status = "[success]active[/success]" if srv["active"] else "[error]inactive[/error]"
        table.add_row(srv["group"], srv["hostname"], srv["ip"], status)

    console.print(table)
    console.print(f"\n[dim]Found {len(matches)} matches.[/dim]")


@cli.command()
@pass_context
def sync(ctx):
    """Regenerate all config files."""
    dry_run = ctx.dry_run
    console.print("[primary]Syncing...[/primary]")
    ssh_count, ansible_count = sync_all(dry_run)

    if dry_run:
        console.print(f"[dim]Dry run - would update configs for {ssh_count} hosts[/dim]")
    else:
        console.print(f"[success]✓[/success] SSH config updated ({ssh_count} hosts)")
        console.print(f"[success]✓[/success] Ansible inventory updated ({ansible_count} hosts)")
        console.print("[success]✓[/success] hosts.txt updated")
        logger.info(f"Manual sync: {ssh_count} hosts")


@cli.command()
def validate():
    """Check for duplicates and format issues."""
    console.print("[primary]Validating inventory...[/primary]\n")

    servers = get_all_servers(include_inactive=True)
    errors = []
    warnings = []

    # Check for duplicate hostnames
    hostnames = {}
    for srv in servers:
        h = srv["hostname"]
        if h in hostnames:
            errors.append(f"Duplicate hostname: {h} (in {hostnames[h]} and {srv['group']})")
        hostnames[h] = srv["group"]

    # Check for duplicate IPs
    ips = {}
    for srv in servers:
        ip = srv["ip"]
        if ip in ips:
            errors.append(f"Duplicate IP: {ip} ({ips[ip]} and {srv['hostname']})")
        ips[ip] = srv["hostname"]

    # Check IP formats
    for srv in servers:
        if not validate_ip(srv["ip"]):
            errors.append(f"Invalid IP format: {srv['hostname']} ({srv['ip']})")

    # Check hostname formats
    for srv in servers:
        if not validate_hostname(srv["hostname"]):
            warnings.append(f"Unusual hostname format: {srv['hostname']}")

    if errors:
        console.print("[error]Errors:[/error]")
        for err in errors:
            console.print(f"  [error]✗[/error] {err}")

    if warnings:
        console.print("\n[warning]Warnings:[/warning]")
        for warn in warnings:
            console.print(f"  [warning]![/warning] {warn}")

    if not errors and not warnings:
        console.print(f"[success]✓[/success] All {len(servers)} servers validated successfully.")
    else:
        console.print(f"\n[dim]Checked {len(servers)} servers.[/dim]")


@cli.command()
@pass_context
def backup(ctx):
    """Create timestamped backup of all servers."""
    dry_run = ctx.dry_run
    servers = get_all_servers(include_inactive=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")

    if dry_run:
        console.print(f"[dim]Dry run - would create backup of {len(servers)} servers[/dim]")
        return

    # CSV backup
    csv_file = BACKUPS_DIR / f"{timestamp}.csv"
    with open(csv_file, "w", newline="") as f:
        fieldnames = ["hostname", "ip", "group", "os", "ssh_user", "ssh_port", "tags", "notes", "created_at", "active"]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for srv in servers:
            row = {
                "hostname": srv["hostname"],
                "ip": srv["ip"],
                "group": srv["group"],
                "os": srv["os"],
                "ssh_user": srv["ssh_user"],
                "ssh_port": srv["ssh_port"],
                "tags": ",".join(srv.get("tags", [])),
                "notes": srv.get("notes", ""),
                "created_at": srv.get("created_at", ""),
                "active": srv["active"]
            }
            writer.writerow(row)

    # JSON backup
    json_file = BACKUPS_DIR / f"{timestamp}.json"
    with open(json_file, "w") as f:
        json.dump(servers, f, indent=2, default=str)

    console.print(f"[success]✓[/success] Created backup: {csv_file}")
    console.print(f"[success]✓[/success] Created backup: {json_file}")
    logger.info(f"Backup created: {timestamp}")


@cli.command()
def groups():
    """List all groups."""
    all_groups = get_all_groups()

    if not all_groups:
        console.print("[warning]No groups found.[/warning]")
        return

    table = Table(box=box.SIMPLE)
    table.add_column("GROUP", style="cyan")
    table.add_column("SERVERS", style="success")
    table.add_column("DESCRIPTION")

    for group_code in all_groups:
        group_file = INVENTORY_DIR / f"{group_code}.yaml"
        data = load_group(group_file)
        group_info = data.get("group", {})
        servers = data.get("servers", [])
        active_count = sum(1 for s in servers if s.get("active", True))

        table.add_row(
            group_code,
            str(active_count),
            group_info.get("description", "")
        )

    console.print(table)


@cli.command()
def stats():
    """Show statistics."""
    servers = get_all_servers(include_inactive=True)
    active = [s for s in servers if s["active"]]
    inactive = [s for s in servers if not s["active"]]

    console.print("[primary]Server Statistics[/primary]\n")

    console.print(f"[primary]Total:[/primary]    {len(servers)}")
    console.print(f"[primary]Active:[/primary]   {len(active)}")
    console.print(f"[primary]Inactive:[/primary] {len(inactive)}")

    # By group
    groups = {}
    for srv in active:
        g = srv["group"]
        groups[g] = groups.get(g, 0) + 1

    console.print("\n[primary]By Group:[/primary]")
    for g, count in sorted(groups.items()):
        console.print(f"  {g}: {count}")

    # By OS
    os_counts = {}
    for srv in active:
        o = srv["os"]
        os_counts[o] = os_counts.get(o, 0) + 1

    console.print("\n[primary]By OS:[/primary]")
    for o, count in sorted(os_counts.items()):
        console.print(f"  {o}: {count}")


@cli.command()
@click.argument("hostname")
@click.argument("new_group")
@pass_context
def move(ctx, hostname, new_group):
    """Move a server to a different group."""
    dry_run = ctx.dry_run
    server = find_server(hostname, include_inactive=True)

    if not server:
        console.print(f"[error]Server '{hostname}' not found.[/error]")
        return

    if server["group"] == new_group:
        console.print(f"[warning]Server is already in group '{new_group}'.[/warning]")
        return

    old_group = server["group"]

    if dry_run:
        console.print(f"[dim]Dry run - would move {hostname} from {old_group} to {new_group}[/dim]")
        return

    # Remove from old group
    old_group_file = INVENTORY_DIR / f"{old_group}.yaml"
    old_data = load_group(old_group_file)

    server_entry = None
    for srv in old_data.get("servers", []):
        if srv["hostname"] == hostname:
            server_entry = srv.copy()
            break

    old_data["servers"] = [s for s in old_data.get("servers", []) if s["hostname"] != hostname]
    save_group(old_group_file, old_data)

    # Add to new group
    new_group_file = INVENTORY_DIR / f"{new_group}.yaml"
    if new_group_file.exists():
        new_data = load_group(new_group_file)
    else:
        new_data = {
            "group": {
                "name": new_group.replace("-", " ").title(),
                "code": new_group,
                "description": ""
            },
            "servers": []
        }

    new_data.setdefault("servers", []).append(server_entry)
    save_group(new_group_file, new_data)

    sync_all()

    console.print(f"[success]✓[/success] Moved '{hostname}' from '{old_group}' to '{new_group}'.")
    logger.info(f"Moved server {hostname} from {old_group} to {new_group}")

    # Git sync
    git_sync_changes("move", hostname, new_group, old_group)


@cli.command()
@click.argument("hostname")
def edit(hostname):
    """Open server entry in $EDITOR."""
    server = find_server(hostname, include_inactive=True)

    if not server:
        console.print(f"[error]Server '{hostname}' not found.[/error]")
        return

    group_file = INVENTORY_DIR / f"{server['group']}.yaml"
    editor = os.environ.get("EDITOR", "nano")

    subprocess.call([editor, str(group_file)])

    # Sync after editing
    sync_all()
    console.print("[success]✓[/success] Config files regenerated.")


def detect_os_via_ssh(server: Dict, timeout: int = 10) -> Dict[str, Any]:
    """SSH to server and detect actual OS version."""
    hostname = server["hostname"]
    result = {
        "hostname": hostname,
        "group": server["group"],
        "inventory_os": server["os"],
        "actual_os": None,
        "status": "unknown",
        "error": None
    }

    try:
        # SSH command to get OS info
        cmd = [
            "ssh",
            "-o", "ConnectTimeout=10",
            "-o", "StrictHostKeyChecking=no",
            "-o", "BatchMode=yes",
            hostname,
            "cat /etc/os-release 2>/dev/null | grep -E '^(ID|VERSION_ID)=' | tr '\\n' ' '"
        ]

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout
        )

        if proc.returncode != 0:
            result["status"] = "unreachable"
            result["error"] = proc.stderr.strip() or "SSH connection failed"
            return result

        output = proc.stdout.strip()
        # Parse: ID=ubuntu VERSION_ID="24.04" or ID=debian VERSION_ID="12"
        os_id = None
        version_id = None

        for part in output.split():
            if part.startswith("ID="):
                os_id = part.split("=", 1)[1].strip('"')
            elif part.startswith("VERSION_ID="):
                version_id = part.split("=", 1)[1].strip('"')

        if os_id:
            if version_id:
                result["actual_os"] = f"{os_id}-{version_id}"
            else:
                result["actual_os"] = os_id

            # Compare with inventory
            inv_os = server["os"].lower()
            actual_os = result["actual_os"].lower()

            if inv_os == actual_os:
                result["status"] = "match"
            elif actual_os.startswith(inv_os) or inv_os.startswith(actual_os.split("-")[0]):
                result["status"] = "partial"
            else:
                result["status"] = "mismatch"
        else:
            result["status"] = "unknown"
            result["error"] = "Could not parse OS info"

    except subprocess.TimeoutExpired:
        result["status"] = "unreachable"
        result["error"] = "Connection timeout"
    except Exception as e:
        result["status"] = "unreachable"
        result["error"] = str(e)

    return result


@cli.command("audit-os")
@click.option("-g", "--group", help="Audit only servers in this group")
@click.option("--fix", is_flag=True, help="Auto-update inventory with actual OS")
@click.option("-y", "--yes", is_flag=True, help="Skip confirmation prompt (use with --fix)")
@click.option("-q", "--quiet", is_flag=True, help="Only show mismatches")
@click.option("--workers", default=10, help="Number of parallel SSH connections")
@click.option("--timeout", default=10, help="SSH timeout in seconds")
@pass_context
def audit_os(ctx, group, fix, yes, quiet, workers, timeout):
    """Audit OS versions: compare inventory vs actual servers."""
    dry_run = ctx.dry_run
    servers = get_all_servers()

    if group:
        servers = [s for s in servers if s["group"] == group]

    if not servers:
        console.print("[warning]No servers to audit.[/warning]")
        return

    console.print(f"[primary]Auditing OS on {len(servers)} servers...[/primary]\n")

    results = []
    with console.status("[primary]Connecting to servers...") as status:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(detect_os_via_ssh, srv, timeout): srv
                for srv in servers
            }

            completed = 0
            for future in as_completed(futures):
                completed += 1
                status.update(f"[primary]Auditing... {completed}/{len(servers)}")
                results.append(future.result())

    # Sort by status priority (mismatches first), then hostname
    status_order = {"mismatch": 0, "partial": 1, "unreachable": 2, "unknown": 3, "match": 4}
    results.sort(key=lambda x: (status_order.get(x["status"], 5), x["hostname"]))

    # Count results
    matches = sum(1 for r in results if r["status"] == "match")
    mismatches = sum(1 for r in results if r["status"] == "mismatch")
    partials = sum(1 for r in results if r["status"] == "partial")
    unreachable = sum(1 for r in results if r["status"] == "unreachable")

    # Filter for quiet mode
    if quiet:
        results = [r for r in results if r["status"] in ("mismatch", "partial", "unreachable")]

    if results:
        table = Table(box=box.SIMPLE)
        table.add_column("HOSTNAME", style="cyan")
        table.add_column("GROUP", style="dim")
        table.add_column("INVENTORY", style="warning")
        table.add_column("ACTUAL", style="success")
        table.add_column("STATUS")

        for r in results:
            if r["status"] == "match":
                status_str = "[success]✓ match[/success]"
            elif r["status"] == "mismatch":
                status_str = "[error]✗ mismatch[/error]"
            elif r["status"] == "partial":
                status_str = "[warning]~ partial[/warning]"
            elif r["status"] == "unreachable":
                status_str = "[dim]? unreachable[/dim]"
            else:
                status_str = "[dim]? unknown[/dim]"

            actual = r["actual_os"] or r.get("error", "N/A")
            table.add_row(r["hostname"], r["group"], r["inventory_os"], actual, status_str)

        console.print(table)

    # Summary
    console.print(f"\n[primary]Summary:[/primary] {matches} match, {mismatches} mismatch, {partials} partial, {unreachable} unreachable")

    # Fix mode
    if fix and (mismatches > 0 or partials > 0):
        fixable = [r for r in results if r["status"] in ("mismatch", "partial") and r["actual_os"]]

        if not fixable:
            console.print("[warning]No fixable entries found.[/warning]")
            return

        console.print(f"\n[primary]Found {len(fixable)} servers to update:[/primary]")
        for r in fixable:
            console.print(f"  {r['hostname']}: {r['inventory_os']} -> {r['actual_os']}")

        if dry_run:
            console.print("\n[dim]Dry run - not making changes[/dim]")
            return

        if not yes and not Confirm.ask("\nUpdate inventory with actual OS values?", default=False):
            console.print("[warning]Cancelled.[/warning]")
            return

        # Group updates by group file
        updates_by_group = {}
        for r in fixable:
            g = r["group"]
            if g not in updates_by_group:
                updates_by_group[g] = {}
            updates_by_group[g][r["hostname"]] = r["actual_os"]

        # Apply updates
        for group_code, hostname_updates in updates_by_group.items():
            group_file = INVENTORY_DIR / f"{group_code}.yaml"
            data = load_group(group_file)

            for srv in data.get("servers", []):
                if srv["hostname"] in hostname_updates:
                    srv["os"] = hostname_updates[srv["hostname"]]

            save_group(group_file, data)

        sync_all()

        console.print(f"\n[success]✓[/success] Updated {len(fixable)} servers in inventory.")
        console.print("[success]✓[/success] Config files regenerated.")
        logger.info(f"audit-os --fix: updated {len(fixable)} servers")


@cli.command("uptime-sync")
@click.option("--full", is_flag=True, help="Full sync including orphan removal")
@pass_context
def uptime_sync(ctx, full):
    """Sync inventory to Uptime Kuma."""
    dry_run = ctx.dry_run

    if not is_uptime_kuma_enabled():
        console.print("[warning]Uptime Kuma integration is disabled.[/warning]")
        console.print("[dim]Enable it in config.yaml: integrations.uptime_kuma.enabled: true[/dim]")
        return

    servers = get_all_servers()
    console.print(f"[primary]Syncing {len(servers)} servers to Uptime Kuma...[/primary]\n")

    try:
        from rostr.uptime_kuma import full_sync, get_all_monitors, restart_uptime_kuma

        if dry_run:
            # Show what would be done
            existing = get_all_monitors()
            inventory_hostnames = {s["hostname"] for s in servers}

            to_add = []
            to_update = []
            orphans = []

            for server in servers:
                if server["hostname"] not in existing:
                    to_add.append(server["hostname"])
                elif existing[server["hostname"]]["hostname"] != server["ip"]:
                    to_update.append(server["hostname"])

            if full:
                for hostname in existing:
                    if hostname not in inventory_hostnames:
                        orphans.append(hostname)

            if to_add:
                console.print(f"[success]Would add ({len(to_add)}):[/success]")
                for h in to_add[:10]:
                    console.print(f"  + {h}")
                if len(to_add) > 10:
                    console.print(f"  ... and {len(to_add) - 10} more")

            if to_update:
                console.print(f"\n[warning]Would update IP ({len(to_update)}):[/warning]")
                for h in to_update[:10]:
                    console.print(f"  ~ {h}")

            if orphans:
                console.print(f"\n[error]Would remove orphans ({len(orphans)}):[/error]")
                for h in orphans[:10]:
                    console.print(f"  - {h}")
                if len(orphans) > 10:
                    console.print(f"  ... and {len(orphans) - 10} more")

            if not to_add and not to_update and not orphans:
                console.print("[success]Everything is in sync![/success]")

            return

        # Perform actual sync
        result = full_sync(servers, remove_orphans=full)

        console.print(f"[success]✓[/success] Added: {result['added']}")
        console.print(f"[success]✓[/success] Updated: {result['updated']}")
        console.print(f"[dim]✓[/dim] Unchanged: {result['unchanged']}")
        if full:
            console.print(f"[warning]✓[/warning] Removed: {result['removed']}")

        if result['added'] > 0 or result['updated'] > 0 or result['removed'] > 0:
            console.print("\n[dim]Restarting Uptime Kuma...[/dim]")
            restart_uptime_kuma()
            console.print("[success]✓[/success] Uptime Kuma restarted")
        else:
            console.print("\n[dim]No changes made, skipping restart.[/dim]")

        logger.info(f"uptime-sync: added={result['added']}, updated={result['updated']}, removed={result['removed']}")

    except Exception as e:
        console.print(f"[error]Error:[/error] {e}")
        logger.error(f"uptime-sync failed: {e}")


# Import and register setup commands (must be after cli is defined to avoid circular imports)
from rostr.setup import setup  # noqa: E402

cli.add_command(setup)


if __name__ == "__main__":
    cli()
