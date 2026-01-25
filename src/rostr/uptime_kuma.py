"""Uptime Kuma integration for rostr.

Provides functions to sync inventory with Uptime Kuma via direct database access.
Automatically detects if running locally on the monitoring server (direct docker) or remotely (via SSH).

IMPORTANT: Database credentials must be set via environment variables:
  - ROSTR_UPTIMEKUMA_DB_PASS: Database password (required)
  - ROSTR_UPTIMEKUMA_SSH_HOST: SSH host for remote execution (default: from config)
  - ROSTR_UPTIMEKUMA_DOCKER_CMD: Docker command path (default: docker)
"""

import os
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


# Load configuration
def load_config() -> Dict[str, Any]:
    """Load Uptime Kuma configuration from config.yaml."""
    config_file = Path(os.environ.get("ROSTR_HOME", Path.home() / ".rostr")) / "config.yaml"
    if config_file.exists():
        with open(config_file) as f:
            config = yaml.safe_load(f) or {}
            return config.get("integrations", {}).get("uptime_kuma", {})
    return {}


def get_db_password_from_env_file() -> Optional[str]:
    """Try to read DB password from Uptime Kuma .env file."""
    # Check standard install location
    env_file = Path.home() / "uptime-kuma" / ".env"
    if not env_file.exists():
        return None

    try:
        content = env_file.read_text()
        for line in content.splitlines():
            if line.startswith("UPTIME_KUMA_DB_PASSWORD="):
                return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return None


def get_config():
    """Get configuration with environment variable overrides."""
    config = load_config()

    # Try environment variable first, then .env file
    db_pass = os.environ.get("ROSTR_UPTIMEKUMA_DB_PASS")
    if not db_pass:
        db_pass = get_db_password_from_env_file()

    return {
        "ssh_host": os.environ.get("ROSTR_UPTIMEKUMA_SSH_HOST", config.get("ssh_host", "localhost")),
        "docker_cmd": os.environ.get("ROSTR_UPTIMEKUMA_DOCKER_CMD", config.get("docker_cmd", "docker")),
        "db_user": os.environ.get("ROSTR_UPTIMEKUMA_DB_USER", config.get("db_user", "kuma")),
        "db_pass": db_pass,
        "db_name": os.environ.get("ROSTR_UPTIMEKUMA_DB_NAME", config.get("db_name", "uptimekuma")),
        "local_hostname": config.get("local_hostname"),  # Hostname of monitoring server
    }


# Default monitor settings (matching existing monitors)
MONITOR_DEFAULTS = {
    "type": "ping",
    "interval": 60,
    "maxretries": 5,
    "retry_interval": 60,
    "timeout": 10,
    "ping_count": 3,
    "ping_numeric": 1,
    "ping_per_request_timeout": 2,
    "packet_size": 56,
}

# Tag color palette (Catppuccin Macchiato inspired)
TAG_COLORS = {
    "production": "#a6da95",  # Green
    "staging": "#eed49f",     # Yellow
    "development": "#8bd5ca", # Teal
    "database": "#f5bde6",    # Pink
    "webserver": "#c6a0f6",   # Mauve
    "cache": "#8aadf4",       # Blue
    "docker": "#4F46E5",      # Indigo
}
DEFAULT_TAG_COLOR = "#6e738d"  # Overlay0 (gray)


def is_local() -> bool:
    """Check if running on the monitoring server (where Uptime Kuma runs)."""
    config = get_config()
    local_hostname = config.get("local_hostname")

    if local_hostname:
        return socket.gethostname() == local_hostname

    # Default: assume local if ssh_host is localhost
    return config["ssh_host"] in ("localhost", "127.0.0.1")


def run_sql(sql: str) -> str:
    """Execute SQL on Uptime Kuma database."""
    config = get_config()

    if not config["db_pass"]:
        raise ValueError(
            "ROSTR_UPTIMEKUMA_DB_PASS environment variable is required.\n"
            "Set it with: export ROSTR_UPTIMEKUMA_DB_PASS='your-password'"
        )

    docker_cmd = config["docker_cmd"]
    db_user = config["db_user"]
    db_pass = config["db_pass"]
    db_name = config["db_name"]

    if is_local():
        # Running on monitoring server - direct docker command
        cmd = [
            docker_cmd, "exec", "-i", "mariadb",
            "mysql", f"-u{db_user}", f"-p{db_pass}", db_name, "-N"
        ]
    else:
        # Running remotely - use SSH
        ssh_host = config["ssh_host"]
        cmd = [
            "ssh", ssh_host,
            f"{docker_cmd} exec -i mariadb mysql -u{db_user} -p{db_pass} {db_name} -N"
        ]

    result = subprocess.run(cmd, input=sql, capture_output=True, text=True, timeout=30)

    # Filter out deprecation warning
    stderr = "\n".join(
        line for line in result.stderr.split("\n")
        if "Deprecated program name" not in line
    ).strip()

    if result.returncode != 0 and stderr:
        raise Exception(f"SQL failed: {stderr}")

    return result.stdout.strip()


def restart_uptime_kuma():
    """Restart Uptime Kuma containers to pick up database changes."""
    config = get_config()
    docker_cmd = config["docker_cmd"]

    if is_local():
        # Running on monitoring server - direct docker command
        cmd = [docker_cmd, "restart", "mariadb", "uptime-kuma"]
    else:
        # Running remotely - use SSH
        ssh_host = config["ssh_host"]
        cmd = ["ssh", ssh_host, f"{docker_cmd} restart mariadb uptime-kuma"]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise Exception(f"Restart failed: {result.stderr}")

    # Wait for containers to be ready
    time.sleep(8)


def get_monitor_by_hostname(hostname: str) -> Optional[int]:
    """Get monitor ID by hostname, returns None if not found."""
    result = run_sql(f"SELECT id FROM monitor WHERE name = '{hostname}' LIMIT 1;")
    return int(result) if result else None


def get_all_monitors() -> Dict[str, Dict]:
    """Get all monitors as dict keyed by hostname."""
    result = run_sql("SELECT id, name, hostname, active FROM monitor WHERE type IN ('ping', 'port');")
    monitors = {}
    for line in result.strip().split("\n"):
        if line:
            parts = line.split("\t")
            if len(parts) >= 4:
                monitors[parts[1]] = {
                    "id": int(parts[0]),
                    "name": parts[1],
                    "hostname": parts[2],
                    "active": parts[3] == "1"
                }
    return monitors


def get_tag_id(tag_name: str) -> Optional[int]:
    """Get tag ID by name, returns None if not found."""
    result = run_sql(f"SELECT id FROM tag WHERE name = '{tag_name}' LIMIT 1;")
    return int(result) if result else None


def ensure_tag_exists(tag_name: str) -> int:
    """Create tag if it doesn't exist, return tag ID."""
    tag_id = get_tag_id(tag_name)
    if tag_id:
        return tag_id

    color = TAG_COLORS.get(tag_name, DEFAULT_TAG_COLOR)
    run_sql(f"INSERT INTO tag (name, color) VALUES ('{tag_name}', '{color}');")
    return get_tag_id(tag_name)


def create_monitor(hostname: str, ip: str, tags: List[str] = None) -> int:
    """Create a ping monitor, return its ID."""
    d = MONITOR_DEFAULTS
    sql = f"""INSERT INTO monitor (
        name, type, active, user_id, `interval`, url, weight,
        hostname, maxretries, retry_interval, accepted_statuscodes_json,
        dns_resolve_type, dns_resolve_server, method, timeout, json_path,
        json_path_operator, ping_count, ping_numeric, ping_per_request_timeout,
        packet_size, kafka_producer_sasl_options, oauth_auth_method, parent
    ) VALUES (
        '{hostname}', '{d["type"]}', 1, 1, {d["interval"]}, 'https://', 2000,
        '{ip}', {d["maxretries"]}, {d["retry_interval"]}, '["200-299"]',
        'A', '1.1.1.1', 'GET', {d["timeout"]}, '$', '==',
        {d["ping_count"]}, {d["ping_numeric"]}, {d["ping_per_request_timeout"]},
        {d["packet_size"]}, '{{"mechanism":"None"}}', 'client_secret_basic', NULL
    );"""
    run_sql(sql)

    monitor_id = get_monitor_by_hostname(hostname)
    if monitor_id and tags:
        sync_tags(monitor_id, tags)

    return monitor_id


def update_monitor_ip(hostname: str, new_ip: str) -> bool:
    """Update an existing monitor's IP address."""
    monitor_id = get_monitor_by_hostname(hostname)
    if not monitor_id:
        return False

    run_sql(f"UPDATE monitor SET hostname = '{new_ip}' WHERE id = {monitor_id};")
    return True


def delete_monitor(hostname: str) -> bool:
    """Delete a monitor by hostname. Returns True if deleted."""
    monitor_id = get_monitor_by_hostname(hostname)
    if not monitor_id:
        return False

    # Delete tag associations first
    run_sql(f"DELETE FROM monitor_tag WHERE monitor_id = {monitor_id};")
    # Delete heartbeat history
    run_sql(f"DELETE FROM heartbeat WHERE monitor_id = {monitor_id};")
    # Delete the monitor
    run_sql(f"DELETE FROM monitor WHERE id = {monitor_id};")
    return True


def set_monitor_active(hostname: str, active: bool) -> bool:
    """Enable/disable a monitor."""
    monitor_id = get_monitor_by_hostname(hostname)
    if not monitor_id:
        return False

    active_val = 1 if active else 0
    run_sql(f"UPDATE monitor SET active = {active_val} WHERE id = {monitor_id};")
    return True


def sync_tags(monitor_id: int, tags: List[str]) -> None:
    """Sync monitor tags (add missing tags)."""
    for tag_name in tags:
        tag_id = ensure_tag_exists(tag_name)
        # Check if already linked
        exists = run_sql(
            f"SELECT COUNT(*) FROM monitor_tag WHERE monitor_id = {monitor_id} AND tag_id = {tag_id};"
        )
        if exists == "0":
            run_sql(
                f"INSERT INTO monitor_tag (monitor_id, tag_id, value) VALUES ({monitor_id}, {tag_id}, '');"
            )


def full_sync(servers: List[Dict[str, Any]], remove_orphans: bool = False) -> Dict[str, int]:
    """
    Full sync: add missing monitors, update IPs if changed.

    Args:
        servers: List of server dicts with hostname, ip, tags
        remove_orphans: If True, delete monitors not in inventory

    Returns:
        Dict with counts: added, updated, removed, unchanged
    """
    result = {"added": 0, "updated": 0, "removed": 0, "unchanged": 0}

    # Get current monitors
    existing = get_all_monitors()
    inventory_hostnames = {s["hostname"] for s in servers}

    # Process each server in inventory
    for server in servers:
        hostname = server["hostname"]
        ip = server["ip"]
        tags = server.get("tags", [])

        if hostname in existing:
            # Check if IP changed
            if existing[hostname]["hostname"] != ip:
                update_monitor_ip(hostname, ip)
                result["updated"] += 1
            else:
                result["unchanged"] += 1

            # Sync tags regardless
            if tags:
                sync_tags(existing[hostname]["id"], tags)
        else:
            # Create new monitor
            create_monitor(hostname, ip, tags)
            result["added"] += 1

    # Remove orphans (monitors not in inventory)
    if remove_orphans:
        for hostname in existing:
            if hostname not in inventory_hostnames:
                delete_monitor(hostname)
                result["removed"] += 1

    return result
