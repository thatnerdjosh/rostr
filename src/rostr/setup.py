#!/usr/bin/env python3
"""Setup wizards for optional rostr features.

This module provides setup commands for:
- Monitoring: Rootless Docker + Uptime Kuma installation
- Automation: Cloud-init server registration via webhooks
"""

import json
import os
import secrets
import socket
import subprocess
import sys
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table

console = Console()


def get_script_path(script_name: str) -> Path:
    """Get path to bundled script."""
    return Path(__file__).parent / "scripts" / "monitoring" / script_name


def check_prerequisites() -> list[tuple[str, str, str]]:
    """Run pre-flight checks for monitoring installation."""
    checks = []

    # Check OS
    try:
        result = subprocess.run(
            ["cat", "/etc/os-release"],
            capture_output=True, text=True
        )
        os_id = "unknown"
        for line in result.stdout.splitlines():
            if line.startswith("ID="):
                os_id = line.split("=")[1].strip('"')
                break
        if os_id in ("debian", "ubuntu"):
            checks.append(("OS", "OK", os_id))
        else:
            checks.append(("OS", "WARN", f"Expected Debian/Ubuntu, found {os_id}"))
    except Exception:
        checks.append(("OS", "WARN", "Could not detect"))

    # Check architecture
    try:
        result = subprocess.run(["uname", "-m"], capture_output=True, text=True)
        arch = result.stdout.strip()
        if arch in ("x86_64", "aarch64"):
            checks.append(("Architecture", "OK", arch))
        else:
            checks.append(("Architecture", "WARN", f"Unsupported: {arch}"))
    except Exception:
        checks.append(("Architecture", "WARN", "Could not detect"))

    # Check sudo
    result = subprocess.run(
        ["sudo", "-n", "true"],
        capture_output=True
    )
    if result.returncode == 0:
        checks.append(("Sudo", "OK", "Passwordless"))
    else:
        checks.append(("Sudo", "WARN", "May require password"))

    # Check disk space
    try:
        result = subprocess.run(
            ["df", "--output=avail", "-B1", "/"],
            capture_output=True, text=True
        )
        avail = int(result.stdout.strip().split("\n")[1])
        gb = avail // (1024**3)
        if gb >= 10:
            checks.append(("Disk", "OK", f"{gb}GB available"))
        else:
            checks.append(("Disk", "WARN", f"Only {gb}GB available (10GB+ recommended)"))
    except Exception:
        checks.append(("Disk", "WARN", "Could not check"))

    # Check Docker
    result = subprocess.run(["which", "docker"], capture_output=True)
    if result.returncode == 0:
        # Check if rootless
        result2 = subprocess.run(
            ["docker", "info"],
            capture_output=True, text=True
        )
        if "rootless" in result2.stdout.lower():
            checks.append(("Docker", "OK", "Rootless already installed"))
        else:
            checks.append(("Docker", "WARN", "System Docker found (will be replaced)"))
    else:
        checks.append(("Docker", "OK", "Not installed (will install rootless)"))

    return checks


def display_checks(checks: list[tuple[str, str, str]]) -> bool:
    """Display pre-flight check results. Returns True if all OK."""
    table = Table(show_header=False, box=None)

    all_ok = True
    for name, status, detail in checks:
        if status == "OK":
            icon = "[green]✓[/green]"
        elif status == "WARN":
            icon = "[yellow]![/yellow]"
            all_ok = False
        else:
            icon = "[red]✗[/red]"
            all_ok = False
        table.add_row(f"  {icon}", name, f"[dim]{detail}[/dim]")

    console.print(table)
    return all_ok


def is_monitoring_installed() -> bool:
    """Check if monitoring is already installed."""
    # Check if containers exist
    try:
        result = subprocess.run(
            ["docker", "ps", "-a", "--format", "{{.Names}}"],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            return False
        containers = result.stdout.strip().split("\n") if result.stdout.strip() else []
        return "uptime-kuma" in containers
    except FileNotFoundError:
        # Docker not installed
        return False


def get_monitoring_status() -> dict:
    """Get detailed monitoring status."""
    status = {
        "installed": False,
        "running": False,
        "healthy": False,
        "port": None,
        "install_dir": None,
    }

    # Check containers
    try:
        result = subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}\t{{.Status}}"],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            return status

        for line in result.stdout.strip().split("\n"):
            if line.startswith("uptime-kuma"):
                status["installed"] = True
                status["running"] = "Up" in line
                status["healthy"] = "healthy" in line.lower()
    except FileNotFoundError:
        # Docker not installed
        pass

    return status


def load_config() -> dict:
    """Load rostr config."""
    from rostr.cli import load_config as cli_load_config
    return cli_load_config()


def save_config(config: dict):
    """Save rostr config."""
    from rostr.cli import CONFIG_FILE
    import yaml
    with open(CONFIG_FILE, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)


def read_uptime_kuma_env(install_dir: str) -> dict:
    """Read Uptime Kuma configuration from its .env file."""
    env_file = Path(install_dir) / ".env"
    result = {
        "db_name": "uptimekuma",
        "db_user": "uptimekuma",
    }

    if not env_file.exists():
        return result

    try:
        content = env_file.read_text()
        for line in content.splitlines():
            if line.startswith("UPTIME_KUMA_DB_NAME="):
                result["db_name"] = line.split("=", 1)[1].strip()
            elif line.startswith("UPTIME_KUMA_DB_USERNAME="):
                result["db_user"] = line.split("=", 1)[1].strip()
    except Exception:
        pass

    return result


def update_config_for_monitoring(port: int = 3008, install_dir: str = None):
    """Update config.yaml to enable monitoring integration."""
    config = load_config()

    if install_dir is None:
        install_dir = str(Path.home() / "uptime-kuma")

    # Read actual values from Uptime Kuma .env file
    uk_env = read_uptime_kuma_env(install_dir)

    if "integrations" not in config:
        config["integrations"] = {}

    config["integrations"]["uptime_kuma"] = {
        "enabled": True,
        "ssh_host": "localhost",
        "docker_cmd": str(Path.home() / "bin" / "docker"),
        "db_user": uk_env["db_user"],
        "db_name": uk_env["db_name"],
    }

    if "monitoring" not in config:
        config["monitoring"] = {}

    config["monitoring"]["installed"] = True
    config["monitoring"]["install_dir"] = install_dir
    config["monitoring"]["port"] = port

    save_config(config)


def disable_monitoring_in_config():
    """Disable monitoring in config.yaml."""
    config = load_config()

    if "integrations" in config and "uptime_kuma" in config["integrations"]:
        config["integrations"]["uptime_kuma"]["enabled"] = False

    if "monitoring" in config:
        config["monitoring"]["installed"] = False

    save_config(config)


# =============================================================================
# SETUP COMMAND GROUP
# =============================================================================

@click.group()
def setup():
    """Setup wizards for optional features."""
    pass


# =============================================================================
# MONITORING COMMANDS
# =============================================================================

@setup.command("monitoring")
def monitoring():
    """Install rootless Docker and Uptime Kuma monitoring.

    This sets up:
    - Rootless Docker (daemon runs as your user, not root)
    - Uptime Kuma monitoring dashboard
    - MariaDB database for persistence
    - Automatic daily backups at 2 AM
    - ICMP ping support for network monitoring
    """
    console.print()
    console.print(Panel.fit(
        "[bold]Monitoring Setup[/bold]\n\n"
        "This will install:\n"
        "  - Rootless Docker (daemon runs as your user)\n"
        "  - Uptime Kuma v2 (rootless variant)\n"
        "  - MariaDB database\n"
        "  - Automatic daily backups at 2 AM",
        border_style="blue"
    ))
    console.print()

    # Check if already installed
    if is_monitoring_installed():
        console.print("[yellow]Monitoring appears to be already installed.[/yellow]")
        console.print()
        status = get_monitoring_status()
        if status["running"]:
            console.print("  Status: [green]Running[/green]")
        else:
            console.print("  Status: [red]Stopped[/red]")

        console.print()
        console.print("Options:")
        console.print("  - Check status: [bold]rostr setup monitoring-status[/bold]")
        console.print("  - Update: [bold]rostr setup monitoring-update[/bold]")
        return

    # Pre-flight checks
    console.print("Running pre-flight checks...")
    checks = check_prerequisites()
    display_checks(checks)
    console.print()

    # Check for warnings
    has_warnings = any(c[1] == "WARN" for c in checks)
    if has_warnings:
        console.print("[yellow]Some checks have warnings. Installation may still work.[/yellow]")
        console.print()

    if not Confirm.ask("Proceed with installation?", default=True):
        console.print("[dim]Installation cancelled.[/dim]")
        return

    # Run the installer script
    script_path = get_script_path("install-uptime-kuma.sh")
    if not script_path.exists():
        console.print(f"[red]Error: Installation script not found at {script_path}[/red]")
        console.print("Please ensure rostr was installed correctly.")
        sys.exit(1)

    console.print()
    console.print("[bold]Starting installer...[/bold]")
    console.print("[dim]The installer will ask you some questions.[/dim]")
    console.print()

    # Run script interactively
    result = subprocess.run(["bash", str(script_path)])

    if result.returncode != 0:
        console.print()
        console.print("[red]Installation failed or was cancelled.[/red]")
        console.print()
        console.print("If partially installed, clean up with:")
        console.print("  [bold]rostr setup monitoring-uninstall[/bold]")
        sys.exit(1)

    # Success - update config
    console.print()
    console.print("[green]✓ Installation complete![/green]")

    update_config_for_monitoring()

    console.print("[green]✓ rostr config updated[/green]")
    console.print()
    console.print("Next: Open [bold cyan]http://localhost:3008[/bold cyan] to set up your first monitors")


@setup.command("monitoring-status")
def monitoring_status():
    """Check status of monitoring installation."""
    console.print()
    console.print("[bold]Monitoring Status[/bold]")
    console.print()

    if not is_monitoring_installed():
        console.print("[yellow]Monitoring is not installed.[/yellow]")
        console.print()
        console.print("Install with: [bold]rostr setup monitoring[/bold]")
        return

    status = get_monitoring_status()

    # Container status
    result = subprocess.run(
        ["docker", "ps", "-a", "--filter", "name=uptime", "--format",
         "table {{.Names}}\t{{.Status}}\t{{.Ports}}"],
        capture_output=True, text=True
    )
    console.print(result.stdout)

    # Also show mariadb
    result = subprocess.run(
        ["docker", "ps", "-a", "--filter", "name=mariadb", "--format",
         "table {{.Names}}\t{{.Status}}"],
        capture_output=True, text=True
    )
    console.print(result.stdout)

    # Health check
    try:
        result = subprocess.run(
            ["curl", "-s", "http://localhost:3008/api/health"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            console.print(f"Health endpoint: [green]OK[/green]")
        else:
            console.print(f"Health endpoint: [red]Not responding[/red]")
    except Exception:
        console.print(f"Health endpoint: [red]Not responding[/red]")

    # Last backup
    home = Path.home()
    backup_dir = home / "uptime-kuma" / "backups"
    if backup_dir.exists():
        backups = sorted(backup_dir.glob("*.sql.gz"), reverse=True)
        if backups:
            latest = backups[0]
            console.print(f"Latest backup: {latest.name}")
        else:
            console.print("Backups: [yellow]None found[/yellow]")


@setup.command("monitoring-update")
def monitoring_update():
    """Update Uptime Kuma to latest version."""
    console.print()
    console.print("[bold]Update Monitoring[/bold]")
    console.print()

    if not is_monitoring_installed():
        console.print("[yellow]Monitoring is not installed.[/yellow]")
        console.print("Install with: [bold]rostr setup monitoring[/bold]")
        return

    script_path = get_script_path("update-uptime-kuma.sh")
    if not script_path.exists():
        console.print(f"[red]Error: Update script not found[/red]")
        sys.exit(1)

    # Run update script
    result = subprocess.run(["bash", str(script_path)])

    if result.returncode != 0:
        console.print("[red]Update failed or was cancelled.[/red]")
        sys.exit(1)

    console.print()
    console.print("[green]✓ Update complete![/green]")


@setup.command("monitoring-uninstall")
def monitoring_uninstall():
    """Remove monitoring installation."""
    console.print()
    console.print("[bold]Uninstall Monitoring[/bold]")
    console.print()

    if not is_monitoring_installed():
        console.print("[yellow]Monitoring does not appear to be installed.[/yellow]")
        if not Confirm.ask("Run uninstall script anyway?", default=False):
            return

    script_path = get_script_path("uninstall-uptime-kuma.sh")
    if not script_path.exists():
        console.print(f"[red]Error: Uninstall script not found[/red]")
        sys.exit(1)

    # Run uninstall script interactively
    result = subprocess.run(["bash", str(script_path)])

    if result.returncode == 0:
        # Update config to disable integration
        disable_monitoring_in_config()
        console.print()
        console.print("[green]✓ Uninstall complete![/green]")


# =============================================================================
# AUTOMATION COMMANDS
# =============================================================================

def get_existing_groups() -> list[str]:
    """Get list of existing groups from inventory."""
    from rostr.cli import INVENTORY_DIR
    groups_dir = Path(INVENTORY_DIR)
    if not groups_dir.exists():
        return []
    return [f.stem for f in groups_dir.glob("*.yaml") if not f.name.startswith("_")]


def save_automation_config(webhook_url: str, n8n_ip: str, this_ip: str,
                           is_private: bool, allowed_groups: list[str], api_port: int):
    """Save automation configuration to config.yaml.

    Note: The registration token is NOT stored in config.yaml for security.
    It's only stored in the systemd service environment.
    """
    config = load_config()

    config["automation"] = {
        "enabled": True,
        "webhook_url": webhook_url,
        "n8n_ip": n8n_ip,
        "this_ip": this_ip,
        "private_network": is_private,
        "allowed_groups": allowed_groups,
        "api_port": api_port,
    }

    save_config(config)


def get_uptime_kuma_db_password() -> Optional[str]:
    """Read Uptime Kuma DB password from its .env file."""
    config = load_config()
    install_dir = config.get("monitoring", {}).get("install_dir")

    if not install_dir:
        # Default location
        install_dir = str(Path.home() / "uptime-kuma")

    env_file = Path(install_dir) / ".env"
    if not env_file.exists():
        return None

    # Parse .env file for UPTIME_KUMA_DB_PASSWORD
    try:
        content = env_file.read_text()
        for line in content.splitlines():
            if line.startswith("UPTIME_KUMA_DB_PASSWORD="):
                return line.split("=", 1)[1].strip()
    except Exception:
        pass

    return None


def setup_registration_service(token: str, allowed_groups: list[str], port: int):
    """Create and install systemd user service for registration API."""
    service_dir = Path.home() / ".config" / "systemd" / "user"
    service_dir.mkdir(parents=True, exist_ok=True)

    # Get path to registration.py
    from rostr.api import registration
    api_path = Path(registration.__file__)

    # Get rostr home and command path
    rostr_home = os.environ.get("ROSTR_HOME", str(Path.home() / ".rostr"))
    rostr_cmd = Path(sys.executable).parent / "rostr"

    # Check if Uptime Kuma integration is enabled
    config = load_config()
    uk_enabled = config.get("integrations", {}).get("uptime_kuma", {}).get("enabled", False)

    # Try to get password from environment first, then from Uptime Kuma .env file
    uk_db_pass = os.environ.get("ROSTR_UPTIMEKUMA_DB_PASS")
    if not uk_db_pass and uk_enabled:
        uk_db_pass = get_uptime_kuma_db_password()

    # Build environment variables
    env_vars = [
        f'Environment="ROSTR_REGISTRATION_TOKEN={token}"',
        f'Environment="ROSTR_ALLOWED_GROUPS={",".join(allowed_groups)}"',
        f'Environment="ROSTR_HOME={rostr_home}"',
        f'Environment="ROSTR_CMD={rostr_cmd}"',
    ]

    # Add Uptime Kuma DB password if integration is enabled and password found
    if uk_enabled and uk_db_pass:
        env_vars.append(f'Environment="ROSTR_UPTIMEKUMA_DB_PASS={uk_db_pass}"')
        console.print("[dim]Uptime Kuma integration detected - monitors will be auto-created[/dim]")
    elif uk_enabled:
        console.print("[yellow]! Uptime Kuma enabled but DB password not found[/yellow]")
        console.print("[dim]  Monitors won't be auto-created. Set ROSTR_UPTIMEKUMA_DB_PASS if needed.[/dim]")

    service_content = f"""[Unit]
Description=rostr Registration API
After=network.target

[Service]
Type=simple
{chr(10).join(env_vars)}
ExecStart={sys.executable} {api_path}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""

    service_file = service_dir / "rostr-registration.service"
    service_file.write_text(service_content)
    service_file.chmod(0o644)

    # Reload systemd
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)

    console.print(f"[green]✓ Created {service_file}[/green]")


def get_user_ssh_pubkey() -> Optional[str]:
    """Find user's SSH public key."""
    ssh_dir = Path.home() / ".ssh"

    # Look for ed25519 keys first (preferred)
    for key_file in ["id_ed25519.pub", "id_rsa.pub"]:
        key_path = ssh_dir / key_file
        if key_path.exists():
            return key_path.read_text().strip()

    return None


def generate_ssh_keypair() -> str:
    """Generate a new ed25519 SSH keypair and return the public key."""
    ssh_dir = Path.home() / ".ssh"
    ssh_dir.mkdir(mode=0o700, exist_ok=True)

    key_path = ssh_dir / "id_ed25519"

    if key_path.exists():
        # Key already exists, just read the public key
        return key_path.with_suffix(".pub").read_text().strip()

    # Generate new keypair
    result = subprocess.run(
        ["ssh-keygen", "-t", "ed25519", "-f", str(key_path), "-N", "",
         "-C", f"{os.getenv('USER', 'rostr')}@{socket.gethostname()}"],
        capture_output=True, text=True
    )

    if result.returncode != 0:
        raise RuntimeError(f"Failed to generate SSH key: {result.stderr}")

    return key_path.with_suffix(".pub").read_text().strip()


def get_or_create_ssh_key() -> str:
    """Get existing SSH key or prompt to create one."""
    pubkey = get_user_ssh_pubkey()

    if pubkey:
        # Check if it's ed25519
        if pubkey.startswith("ssh-ed25519"):
            console.print(f"[green]✓ Found ed25519 SSH key[/green]")
            return pubkey
        else:
            console.print(f"[yellow]Found SSH key but it's not ed25519[/yellow]")
    else:
        console.print("[yellow]No SSH public key found[/yellow]")

    console.print()
    if Confirm.ask("Generate a new ed25519 SSH keypair?", default=True):
        pubkey = generate_ssh_keypair()
        console.print(f"[green]✓ Generated new ed25519 keypair[/green]")
        console.print(f"  Private key: ~/.ssh/id_ed25519")
        console.print(f"  Public key: ~/.ssh/id_ed25519.pub")
        return pubkey
    else:
        # Ask user to provide their key manually
        pubkey = Prompt.ask("Paste your SSH public key (ssh-ed25519 ...)")
        return pubkey


def generate_cloud_init_template(webhook_url: str, token: str, default_group: str,
                                  ssh_pubkey: str, username: str) -> str:
    """Generate complete cloud-init template with user's configuration."""
    return f"""#cloud-config
package_upgrade: true

users:
  - name: {username}
    groups: sudo
    shell: /bin/bash
    sudo: ALL=(ALL) NOPASSWD:ALL
    lock_passwd: true
    ssh_authorized_keys:
      - "{ssh_pubkey}"

runcmd:
  # 1. SSH Hardening
  - "sed -i 's/^#\\\\?PermitRootLogin.*/PermitRootLogin no/' /etc/ssh/sshd_config"
  - "sed -i 's/^#\\\\?PubkeyAuthentication.*/PubkeyAuthentication yes/' /etc/ssh/sshd_config"
  - "sed -i 's/^#\\\\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config"
  - "sed -i 's/^#\\\\?StrictModes.*/StrictModes yes/' /etc/ssh/sshd_config"
  - "sed -i 's/^#\\\\?MaxAuthTries.*/MaxAuthTries 6/' /etc/ssh/sshd_config"
  - "sed -i 's/^#\\\\?MaxSessions.*/MaxSessions 10/' /etc/ssh/sshd_config"
  - "sed -i 's/^#\\\\?LoginGraceTime.*/LoginGraceTime 2m/' /etc/ssh/sshd_config"
  - systemctl restart sshd

  # 2. Disable "Needrestart" prompts
  - mkdir -p /etc/needrestart/conf.d
  - 'echo "\\$nrconf{{kernelhints}} = -1;" > /etc/needrestart/conf.d/99disable-prompt.conf'

  # 3. Package Management
  - apt update
  - apt install unattended-upgrades -y
  - dpkg-reconfigure -f noninteractive unattended-upgrades

  # 4. Swap Space (auto-sized based on RAM)
  - |
    RAM_MB=$(free -m | awk '/^Mem/{{print $2}}')
    if [ "$RAM_MB" -le 2048 ]; then
      SWAP_SIZE="${{RAM_MB}}M"
    elif [ "$RAM_MB" -le 8192 ]; then
      SWAP_SIZE="$((RAM_MB / 2))M"
    else
      SWAP_SIZE="4G"
    fi
    dd if=/dev/zero of=/swapfile bs=1M count=$(echo $SWAP_SIZE | sed 's/M//')
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    echo '/swapfile none swap sw 0 0' >> /etc/fstab
    sysctl -w vm.swappiness=10
    sysctl -w vm.dirty_ratio=10
    sysctl -w vm.dirty_background_ratio=5

  # 5. Disk Optimization
  - "sed -i 's/\\\\(defaults\\\\)/\\\\1,noatime/' /etc/fstab"
  - "sed -i 's/\\\\(errors=remount-ro\\\\)/\\\\1,noatime/' /etc/fstab"

  # 6. Weekly Maintenance Reboot (4 AM Sunday)
  - (crontab -l 2>/dev/null; echo "0 4 * * sun /sbin/shutdown -r now") | crontab -

  # 7. Register with rostr inventory
  - |
    IP=$(ip -4 addr show scope global | grep inet | head -1 | awk '{{print $2}}' | cut -d/ -f1)
    curl -X POST \\
      -H "Content-Type: application/json" \\
      -H "X-Registration-Token: {token}" \\
      -d "{{\\"hostname\\": \\"$(hostname)\\", \\"ip\\": \\"$IP\\", \\"group\\": \\"{default_group}\\"}}" \\
      "{webhook_url}" \\
      --retry 3 --retry-delay 5 --max-time 30 \\
      >> /var/log/rostr-registration.log 2>&1

power_state:
  delay: "now"
  mode: reboot
  message: "Cloud-init complete, rebooting for configuration."
  condition: True
"""


def save_cloud_init_templates(webhook_url: str, token: str, groups: list[str],
                               ssh_pubkey: str, username: str) -> list[Path]:
    """Generate and save cloud-init template for each group."""
    from rostr.cli import GENERATED_DIR

    output_dir = Path(GENERATED_DIR) / "cloud-init"
    output_dir.mkdir(parents=True, exist_ok=True)

    saved_files = []

    for group in groups:
        template = generate_cloud_init_template(
            webhook_url=webhook_url,
            token=token,
            default_group=group,
            ssh_pubkey=ssh_pubkey,
            username=username
        )

        template_file = output_dir / f"cloud-init-{group}.yaml"
        template_file.write_text(template)
        saved_files.append(template_file)

    return saved_files


def generate_n8n_workflow(
    allowed_groups: list[str],
    registration_api_url: str,
    default_os: str = "ubuntu-24.04",
    default_tags: list[str] = None,
    default_notes: str = ""
) -> dict:
    """Generate n8n workflow JSON for server registration.

    The workflow has 3 nodes:
    1. Webhook - receives POST requests with X-Registration-Token header auth
    2. Validate Payload - JavaScript code validates required fields and allowed groups
    3. HTTP Request - forwards validated payload to rostr registration API
    """
    # Build the JavaScript validation code with user's groups
    groups_js = json.dumps(allowed_groups)
    default_tags_js = json.dumps(default_tags or [])

    validate_code = f'''const payload = $input.first().json.body;

// Validate required fields
const required = ['hostname', 'ip', 'group'];
for (const field of required) {{
  if (!payload[field]) {{
    throw new Error(`Missing required field: ${{field}}`);
  }}
}}

// Validate group is allowed
const allowedGroups = {groups_js};
if (!allowedGroups.includes(payload.group)) {{
  throw new Error(`Invalid group: ${{payload.group}}. Allowed: ${{allowedGroups.join(', ')}}`);
}}

return [{{json: {{
  hostname: payload.hostname,
  ip: payload.ip,
  group: payload.group,
  os: payload.os || '{default_os}',
  tags: payload.tags || {default_tags_js},
  notes: payload.notes || '{default_notes}'
}}}}];'''

    workflow = {
        "name": "rostr Server Registration",
        "nodes": [
            {
                "parameters": {
                    "httpMethod": "POST",
                    "path": "server-register",
                    "authentication": "headerAuth",
                    "responseMode": "lastNode",
                    "options": {}
                },
                "type": "n8n-nodes-base.webhook",
                "typeVersion": 2.1,
                "position": [0, 0],
                "id": "webhook-node",
                "name": "Webhook",
                "webhookId": "",
                "credentials": {
                    "httpHeaderAuth": {
                        "id": "",
                        "name": "rostr Registration Token"
                    }
                }
            },
            {
                "parameters": {
                    "jsCode": validate_code
                },
                "type": "n8n-nodes-base.code",
                "typeVersion": 2,
                "position": [220, 0],
                "id": "validate-node",
                "name": "Validate Payload"
            },
            {
                "parameters": {
                    "method": "POST",
                    "url": registration_api_url,
                    "authentication": "genericCredentialType",
                    "genericAuthType": "httpHeaderAuth",
                    "sendBody": True,
                    "specifyBody": "json",
                    "jsonBody": "={{ $json }}",
                    "options": {}
                },
                "type": "n8n-nodes-base.httpRequest",
                "typeVersion": 4.3,
                "position": [440, 0],
                "id": "register-node",
                "name": "Register Server",
                "credentials": {
                    "httpHeaderAuth": {
                        "id": "",
                        "name": "rostr Registration Token"
                    }
                }
            }
        ],
        "connections": {
            "Webhook": {
                "main": [[{"node": "Validate Payload", "type": "main", "index": 0}]]
            },
            "Validate Payload": {
                "main": [[{"node": "Register Server", "type": "main", "index": 0}]]
            }
        },
        "active": False,
        "settings": {
            "executionOrder": "v1"
        }
    }

    return workflow


def save_n8n_workflow(workflow: dict) -> Path:
    """Save n8n workflow JSON to generated directory."""
    from rostr.cli import GENERATED_DIR

    output_dir = Path(GENERATED_DIR) / "n8n"
    output_dir.mkdir(parents=True, exist_ok=True)

    workflow_file = output_dir / "server-registration-workflow.json"
    workflow_file.write_text(json.dumps(workflow, indent=2))

    return workflow_file


def run_registration_test(webhook_url: str, token: str, group: str):
    """Run a test registration through the webhook."""
    import time

    console.print()
    console.print("[bold]Testing Registration Pipeline[/bold]")
    console.print()

    test_hostname = "test-cloud-init"
    test_ip = "192.0.2.1"  # RFC 5737 TEST-NET-1

    # Build test payload
    payload = {
        "hostname": test_hostname,
        "ip": test_ip,
        "group": group,
        "os": "ubuntu-24.04",
        "tags": ["test", "cloud-init"],
        "notes": "Automated test registration"
    }

    console.print(f"Registering test server: {test_hostname} ({test_ip}) -> {group}")
    console.print()

    # Send request to local registration API
    config = load_config()
    api_port = config.get("automation", {}).get("api_port", 8888)

    try:
        result = subprocess.run(
            [
                "curl", "-s", "-X", "POST",
                "-H", "Content-Type: application/json",
                "-H", f"X-Registration-Token: {token}",
                "-d", json.dumps(payload),
                "--max-time", "30",
                f"http://localhost:{api_port}/register"
            ],
            capture_output=True, text=True, timeout=60
        )

        if result.returncode == 0:
            try:
                response = json.loads(result.stdout)
                if response.get("status") == "success":
                    console.print("[green]✓ Registration request successful[/green]")
                else:
                    console.print(f"[red]✗ Registration returned error: {response.get('error', 'Unknown')}[/red]")
                    return
            except json.JSONDecodeError:
                console.print(f"[red]✗ Invalid response: {result.stdout[:100]}[/red]")
                return
        else:
            console.print(f"[red]✗ Curl failed: {result.stderr}[/red]")
            return

    except subprocess.TimeoutExpired:
        console.print("[red]✗ Request timed out[/red]")
        return
    except Exception as e:
        console.print(f"[red]✗ Error: {e}[/red]")
        return

    # Wait a moment for processing
    time.sleep(2)

    # Verify server was added
    from rostr.cli import find_server
    server = find_server(test_hostname)

    if server:
        console.print("[green]✓ Server found in inventory[/green]")
        console.print(f"  Hostname: {server['hostname']}")
        console.print(f"  IP: {server['ip']}")
        console.print(f"  Group: {server.get('group', 'unknown')}")
        console.print()

        # Ask about cleanup
        if Confirm.ask(f"Test successful! Remove test server '{test_hostname}'?", default=True):
            # Remove the test server
            from rostr.cli import INVENTORY_DIR, load_group, save_group, sync_all
            group_file = Path(INVENTORY_DIR) / f"{group}.yaml"
            if group_file.exists():
                data = load_group(group_file)
                data["servers"] = [s for s in data.get("servers", []) if s["hostname"] != test_hostname]
                save_group(group_file, data)
                sync_all()
            console.print(f"[green]✓ Removed {test_hostname}[/green]")
        else:
            console.print(f"[dim]Keeping {test_hostname} in inventory[/dim]")
    else:
        console.print("[red]✗ Server not found in inventory[/red]")
        console.print("Check the registration API logs:")
        console.print("  journalctl --user -u rostr-registration -f")


def ensure_flask_installed():
    """Ensure Flask is installed before proceeding with automation setup."""
    try:
        import flask  # noqa: F401
        return True
    except ImportError:
        console.print("[dim]Installing Flask dependency...[/dim]")
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "flask>=3.0"],
            capture_output=True,
            text=True
        )
        if result.returncode != 0:
            console.print(f"[red]Failed to install Flask: {result.stderr}[/red]")
            console.print("Please install manually: pip install flask")
            return False
        console.print("[green]✓ Flask installed[/green]")
        return True


@setup.command("automation")
def automation():
    """Set up n8n webhook automation for cloud-init server registration.

    This enables automatic server registration when new servers boot
    via cloud-init. The registration API receives requests from n8n
    webhooks and adds servers to your inventory.
    """
    # Ensure Flask is installed BEFORE any user input
    if not ensure_flask_installed():
        sys.exit(1)

    console.print()
    console.print(Panel.fit(
        "[bold]Cloud-Init Automation Setup[/bold]\n\n"
        "This sets up automatic server registration:\n"
        "  - Registration API (Flask) as systemd service\n"
        "  - n8n webhook integration\n"
        "  - Cloud-init template for new servers\n\n"
        "When new servers boot, they'll automatically\n"
        "register themselves in your rostr inventory.",
        border_style="blue"
    ))
    console.print()

    # Check if already configured
    config = load_config()
    if config.get("automation", {}).get("enabled"):
        console.print("[yellow]Automation is already configured.[/yellow]")
        console.print()
        console.print("Options:")
        console.print("  - Check status: [bold]rostr setup automation-status[/bold]")
        console.print("  - Restart: [bold]rostr setup automation-restart[/bold]")
        if not Confirm.ask("Reconfigure automation?", default=False):
            return

    # Collect network information
    console.print("[bold]Network Configuration[/bold]")
    console.print()

    is_private = Confirm.ask("Are these servers on a private network?", default=True)

    n8n_ip = Prompt.ask("n8n server IP address", default="10.0.0.3")
    this_ip = Prompt.ask("This server's IP address", default="10.0.0.8")

    console.print()
    console.print("[bold]n8n Webhook Configuration[/bold]")
    console.print()

    webhook_url = Prompt.ask(
        "n8n webhook URL (full URL with path)",
        default="https://n8n.example.com/webhook/server-register"
    )

    # Generate registration token
    console.print()
    token = secrets.token_hex(32)
    console.print("[bold]Generated Registration Token:[/bold]")
    console.print()
    console.print(Panel(
        token,
        title="Copy this token to your n8n webhook auth header",
        border_style="green"
    ))
    console.print()
    console.print("[dim]Header name: X-Registration-Token[/dim]")
    console.print()

    # Get allowed groups from existing inventory
    groups = get_existing_groups()
    if not groups:
        groups = ["production", "staging"]
        console.print(f"[yellow]No groups found in inventory. Using defaults: {', '.join(groups)}[/yellow]")
    else:
        console.print(f"[dim]Allowed groups: {', '.join(groups)}[/dim]")
    console.print()

    api_port = 8888
    console.print(f"[dim]Registration API port: {api_port}[/dim]")
    console.print()

    if not Confirm.ask("Proceed with setup?", default=True):
        console.print("[dim]Setup cancelled.[/dim]")
        return

    # Save configuration (token not saved - only in systemd service)
    save_automation_config(
        webhook_url=webhook_url,
        n8n_ip=n8n_ip,
        this_ip=this_ip,
        is_private=is_private,
        allowed_groups=groups,
        api_port=api_port
    )

    # Set up systemd user service
    console.print()
    console.print("Setting up registration API service...")
    setup_registration_service(token, groups, api_port)

    # Start/restart the service
    console.print("Starting service...")
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "restart", "rostr-registration"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "rostr-registration"], check=True)
    console.print("[green]✓ Service started and enabled[/green]")

    # Get or create SSH key for cloud-init template
    console.print()
    console.print("[bold]SSH Key Configuration[/bold]")
    console.print()
    ssh_pubkey = get_or_create_ssh_key()

    # Get username for cloud-init
    console.print()
    default_username = os.getenv("USER", "admin")
    cloud_username = Prompt.ask(
        "Username for new servers",
        default=default_username
    )

    # Run test
    console.print()
    if Confirm.ask("Run test registration?", default=True):
        run_registration_test(webhook_url, token, groups[0] if groups else "production")

    # Generate and save cloud-init templates for each group
    console.print()
    console.print("[bold]Cloud-Init Templates[/bold]")
    console.print()

    template_files = save_cloud_init_templates(
        webhook_url=webhook_url,
        token=token,
        groups=groups if groups else ["production"],
        ssh_pubkey=ssh_pubkey,
        username=cloud_username
    )

    console.print(f"[green]✓ Generated {len(template_files)} template(s):[/green]")
    for f in template_files:
        console.print(f"    {f}")
    console.print()

    # Generate n8n workflow template
    console.print()
    console.print("[bold]n8n Workflow Template[/bold]")
    console.print()

    registration_api_url = f"http://{this_ip}:{api_port}/register"
    n8n_workflow = generate_n8n_workflow(
        allowed_groups=groups,
        registration_api_url=registration_api_url,
        default_os=config.get("defaults", {}).get("os", "ubuntu-24.04")
    )

    workflow_file = save_n8n_workflow(n8n_workflow)
    console.print(f"[green]✓ Generated n8n workflow:[/green]")
    console.print(f"    {workflow_file}")
    console.print()
    console.print("[bold]To set up n8n:[/bold]")
    console.print("  1. Import the workflow JSON file into n8n")
    console.print("  2. Create a 'Header Auth' credential named 'rostr Registration Token'")
    console.print(f"     - Header Name: [cyan]X-Registration-Token[/cyan]")
    console.print(f"     - Header Value: [cyan]{token}[/cyan]")
    console.print("  3. Link the credential to both Webhook and HTTP Request nodes")
    console.print("  4. Activate the workflow")
    console.print()

    console.print()
    console.print("[bold]Quick Reference:[/bold]")
    console.print(f"  Cloud-init templates: [cyan]~/.rostr/generated/cloud-init/[/cyan]")
    console.print(f"  n8n workflow: [cyan]~/.rostr/generated/n8n/server-registration-workflow.json[/cyan]")
    console.print(f"  Webhook URL: [cyan]{webhook_url}[/cyan]")
    console.print(f"  Groups: [cyan]{', '.join(groups)}[/cyan]")
    console.print(f"  SSH user: [cyan]{cloud_username}[/cyan]")

    console.print()
    console.print("[dim]Use the template matching your server's group when deploying.[/dim]")
    console.print()
    console.print("[green]✓ Automation setup complete![/green]")


@setup.command("automation-status")
def automation_status():
    """Check status of automation setup."""
    console.print()
    console.print("[bold]Automation Status[/bold]")
    console.print()

    config = load_config()
    auto_config = config.get("automation", {})

    if not auto_config.get("enabled"):
        console.print("[yellow]Automation is not configured.[/yellow]")
        console.print()
        console.print("Set up with: [bold]rostr setup automation[/bold]")
        return

    # Show configuration
    console.print(f"  Webhook URL: {auto_config.get('webhook_url', 'Not set')}")
    console.print(f"  n8n IP: {auto_config.get('n8n_ip', 'Not set')}")
    console.print(f"  This server: {auto_config.get('this_ip', 'Not set')}")
    console.print(f"  API port: {auto_config.get('api_port', 8888)}")
    console.print(f"  Allowed groups: {', '.join(auto_config.get('allowed_groups', []))}")
    console.print()

    # Check service status
    result = subprocess.run(
        ["systemctl", "--user", "is-active", "rostr-registration"],
        capture_output=True, text=True
    )
    status = result.stdout.strip()

    if status == "active":
        console.print("  Service: [green]Running[/green]")

        # Check health endpoint
        port = auto_config.get("api_port", 8888)
        try:
            result = subprocess.run(
                ["curl", "-s", f"http://localhost:{port}/health"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0 and "ok" in result.stdout.lower():
                console.print("  Health: [green]OK[/green]")
            else:
                console.print("  Health: [red]Not responding[/red]")
        except Exception:
            console.print("  Health: [red]Not responding[/red]")
    else:
        console.print(f"  Service: [red]{status}[/red]")
        console.print()
        console.print("Start with: systemctl --user start rostr-registration")


@setup.command("automation-stop")
def automation_stop():
    """Stop the registration API service."""
    subprocess.run(["systemctl", "--user", "stop", "rostr-registration"])
    console.print("[green]✓ Service stopped[/green]")


@setup.command("automation-restart")
def automation_restart():
    """Restart the registration API service."""
    subprocess.run(["systemctl", "--user", "restart", "rostr-registration"])
    console.print("[green]✓ Service restarted[/green]")
