#!/usr/bin/env python3
"""Minimal HTTP API for server registration.

Receives registration requests from webhook/cloud-init and executes rostr add.
Designed to run on a private network only.

IMPORTANT: The registration token must be set via environment variable:
  export ROSTR_REGISTRATION_TOKEN='your-secure-token'

Usage:
  python -m rostr.api.registration
  # or
  flask --app rostr.api.registration run --host=0.0.0.0 --port=8888
"""

import os
import subprocess
import re
import logging
import sys
from functools import wraps
from pathlib import Path

try:
    from flask import Flask, request, jsonify
except ImportError:
    # Only auto-install when running as main script, not when imported
    if __name__ == "__main__":
        print("Flask is not installed. Installing automatically...")
        import subprocess
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "flask>=3.0"],
            capture_output=True,
            text=True
        )
        if result.returncode != 0:
            print(f"Failed to install Flask: {result.stderr}")
            print("")
            print("Please install manually with:")
            print("  pip install rostr[api]")
            print("  # or")
            print("  pip install flask")
            sys.exit(1)
        print("Flask installed successfully. Restarting...")
        print("")
        # Re-exec the script with the same arguments
        os.execv(sys.executable, [sys.executable] + sys.argv)
    else:
        # When imported as module, raise the error so caller can handle it
        raise ImportError("Flask is not installed. Run 'pip install flask' first.")

app = Flask(__name__)

# Configuration from environment
TOKEN = os.environ.get("ROSTR_REGISTRATION_TOKEN")
ALLOWED_GROUPS = os.environ.get("ROSTR_ALLOWED_GROUPS", "production,staging").split(",")
ROSTR_CMD = os.environ.get("ROSTR_CMD", "rostr")

# Logging
log_dir = Path(os.environ.get("ROSTR_HOME", Path.home() / ".rostr")) / "logs"
log_dir.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    filename=log_dir / "api.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)


def validate_token(f):
    """Decorator to validate authentication token."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not TOKEN:
            logging.error("ROSTR_REGISTRATION_TOKEN not set")
            return jsonify({
                "status": "error",
                "error": "Server misconfigured: registration token not set"
            }), 500

        token = request.headers.get("X-Registration-Token")
        if not token or token != TOKEN:
            logging.warning(f"Invalid token from {request.remote_addr}")
            return jsonify({"status": "error", "error": "Unauthorized"}), 401
        return f(*args, **kwargs)
    return decorated


def validate_hostname(hostname):
    """Validate hostname format (RFC 1123)."""
    pattern = r"^[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?$"
    return bool(re.match(pattern, hostname))


def validate_ip(ip):
    """Validate IPv4 address format."""
    pattern = r"^(\d{1,3}\.){3}\d{1,3}$"
    if not re.match(pattern, ip):
        return False
    return all(0 <= int(p) <= 255 for p in ip.split("."))


@app.route("/register", methods=["POST"])
@validate_token
def register():
    """Register a new server in rostr inventory."""
    data = request.get_json()
    if not data:
        return jsonify({"status": "error", "error": "Invalid JSON"}), 400

    # Extract fields
    hostname = data.get("hostname", "").strip()
    ip = data.get("ip", "").strip()
    group = data.get("group", "").strip()
    os_val = data.get("os", "ubuntu-24.04").strip()
    tags = data.get("tags", [])
    notes = data.get("notes", "").strip()

    # Validate required fields
    if not hostname or not ip or not group:
        return jsonify({"status": "error", "error": "Missing hostname, ip, or group"}), 400

    if not validate_hostname(hostname):
        return jsonify({"status": "error", "error": f"Invalid hostname: {hostname}"}), 400

    if not validate_ip(ip):
        return jsonify({"status": "error", "error": f"Invalid IP: {ip}"}), 400

    # Validate group is allowed
    allowed = [g.strip() for g in ALLOWED_GROUPS]
    if group not in allowed:
        return jsonify({"status": "error", "error": f"Group not allowed: {group}"}), 403

    # Check if server exists (idempotency)
    check = subprocess.run([ROSTR_CMD, "info", hostname], capture_output=True, text=True)
    if "not found" not in check.stdout.lower() and "not found" not in check.stderr.lower():
        logging.info(f"Server already exists: {hostname}")
        return jsonify({"status": "success", "message": "Already registered", "created": False})

    # Build command
    cmd = [ROSTR_CMD, "add", "--hostname", hostname, "--ip", ip, "-g", group, "-o", os_val]
    if tags:
        tag_str = ",".join(tags) if isinstance(tags, list) else tags
        cmd.extend(["-t", tag_str])
    if notes:
        cmd.extend(["-n", notes])

    # Execute
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            logging.error(f"rostr add failed for {hostname}: {result.stderr}")
            return jsonify({"status": "error", "error": result.stderr.strip()}), 500
    except subprocess.TimeoutExpired:
        logging.error(f"rostr add timed out for {hostname}")
        return jsonify({"status": "error", "error": "Command timed out"}), 500

    logging.info(f"Registered: {hostname} ({ip}) -> {group}")
    return jsonify({
        "status": "success",
        "hostname": hostname,
        "ip": ip,
        "group": group,
        "created": True
    })


@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint."""
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    if not TOKEN:
        print("WARNING: ROSTR_REGISTRATION_TOKEN environment variable is not set!")
        print("Set it with: export ROSTR_REGISTRATION_TOKEN='your-secure-token'")
        print("")

    print(f"Allowed groups: {ALLOWED_GROUPS}")
    print(f"rostr command: {ROSTR_CMD}")
    print("")

    app.run(host="0.0.0.0", port=8888)
