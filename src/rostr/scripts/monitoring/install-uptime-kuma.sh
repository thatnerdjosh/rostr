#!/bin/bash
#
# Uptime Kuma with Rootless Docker - Installation Script
# Supports: Debian 11+ and Ubuntu 20.04+
# Architecture: x86_64 and ARM64
#
# Based on official Docker rootless documentation:
# https://docs.docker.com/engine/security/rootless/
#

set -euo pipefail

# =============================================================================
# CONFIGURATION
# =============================================================================

SCRIPT_VERSION="2.0.0"
DEFAULT_INSTALL_DIR="$HOME/uptime-kuma"
DEFAULT_PORT=3008
DEFAULT_TIMEZONE="UTC"
DEFAULT_BACKUP_RETENTION=14

# =============================================================================
# COLORS AND OUTPUT
# =============================================================================

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Logging setup (will be configured after INSTALL_DIR is set)
LOG_FILE=""

log_init() {
    LOG_FILE="$INSTALL_DIR/install.log"
    mkdir -p "$(dirname "$LOG_FILE")"
    echo "=== Uptime Kuma Installation Log ===" > "$LOG_FILE"
    echo "Started: $(date)" >> "$LOG_FILE"
    echo "Script Version: $SCRIPT_VERSION" >> "$LOG_FILE"
    echo "" >> "$LOG_FILE"
}

log() {
    local message="$1"
    if [[ -n "$LOG_FILE" && -f "$LOG_FILE" ]]; then
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] $message" >> "$LOG_FILE"
    fi
}

log_cmd() {
    local cmd="$1"
    local sanitized_cmd
    # Sanitize passwords from command
    sanitized_cmd=$(echo "$cmd" | sed -E 's/(PASSWORD[=:][^ ]*)/PASSWORD=[REDACTED]/g')
    log "EXEC: $sanitized_cmd"
}

log_output() {
    local output="$1"
    local sanitized
    # Sanitize any password-like patterns
    sanitized=$(echo "$output" | sed -E 's/([A-Za-z0-9+/]{20,})/[REDACTED]/g')
    if [[ -n "$LOG_FILE" && -f "$LOG_FILE" ]]; then
        echo "$sanitized" >> "$LOG_FILE"
    fi
}

print_banner() {
    echo -e "${CYAN}"
    echo "========================================"
    echo "  Uptime Kuma - Rootless Docker Setup  "
    echo "  Version: $SCRIPT_VERSION              "
    echo "========================================"
    echo -e "${NC}"
}

info() {
    echo -e "${BLUE}[INFO]${NC} $1"
    log "INFO: $1"
}

success() {
    echo -e "${GREEN}[OK]${NC} $1"
    log "SUCCESS: $1"
}

warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
    log "WARN: $1"
}

error() {
    echo -e "${RED}[ERROR]${NC} $1"
    log "ERROR: $1"
}

fatal() {
    error "$1"
    if [[ -n "$LOG_FILE" ]]; then
        echo ""
        echo -e "${YELLOW}See $LOG_FILE for details${NC}"
    fi
    exit 1
}

# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

prompt() {
    local message="$1"
    local default="$2"
    local response

    echo -en "${CYAN}$message${NC} [${default}]: " >&2
    read -r response
    echo "${response:-$default}"
}

prompt_yn() {
    local message="$1"
    local default="$2"
    local response

    if [[ "$default" == "y" ]]; then
        echo -en "${CYAN}$message${NC} [Y/n]: " >&2
    else
        echo -en "${CYAN}$message${NC} [y/N]: " >&2
    fi
    read -r response
    response="${response:-$default}"
    [[ "${response,,}" == "y" || "${response,,}" == "yes" ]]
}

command_exists() {
    command -v "$1" &> /dev/null
}

generate_password() {
    openssl rand -base64 32 | tr -dc 'a-zA-Z0-9' | head -c 24
}

get_architecture() {
    local arch
    arch=$(uname -m)
    case "$arch" in
        x86_64) echo "x86_64" ;;
        aarch64) echo "aarch64" ;;
        *) echo "unsupported" ;;
    esac
}

get_os_info() {
    if [[ -f /etc/os-release ]]; then
        . /etc/os-release
        echo "$ID"
    else
        echo "unknown"
    fi
}

get_public_ip() {
    curl -s --max-time 5 https://api.ipify.org 2>/dev/null || \
    curl -s --max-time 5 https://ifconfig.me 2>/dev/null || \
    echo ""
}

check_dns_record() {
    local domain="$1"
    local expected_ip="$2"
    local resolved_ip

    resolved_ip=$(dig +short "$domain" A 2>/dev/null | head -1)

    if [[ -z "$resolved_ip" ]]; then
        return 1
    fi

    if [[ "$resolved_ip" == "$expected_ip" ]]; then
        return 0
    else
        warn "DNS resolves to $resolved_ip but server IP is $expected_ip"
        return 1
    fi
}

# =============================================================================
# PRE-FLIGHT CHECKS
# =============================================================================

check_not_root() {
    if [[ $EUID -eq 0 ]]; then
        fatal "This script must NOT be run as root. Run as a regular user with sudo access."
    fi
    success "Running as non-root user: $(whoami)"
}

check_os() {
    local os
    os=$(get_os_info)

    case "$os" in
        debian|ubuntu)
            success "Supported OS detected: $os"
            ;;
        *)
            fatal "Unsupported OS: $os. This script supports Debian and Ubuntu only."
            ;;
    esac
}

check_architecture() {
    local arch
    arch=$(get_architecture)

    if [[ "$arch" == "unsupported" ]]; then
        fatal "Unsupported architecture: $(uname -m). Only x86_64 and ARM64 are supported."
    fi

    success "Architecture: $arch"
    DETECTED_ARCH="$arch"
}

check_internet() {
    info "Checking internet connectivity..."

    if ! ping -c 1 -W 5 8.8.8.8 &> /dev/null; then
        fatal "No internet connectivity. Please check your network connection."
    fi

    if ! host google.com &> /dev/null; then
        fatal "DNS resolution failed. Please check your DNS settings."
    fi

    success "Internet connectivity verified"
}

check_docker_hub() {
    info "Checking Docker Hub accessibility..."

    if ! curl -s --max-time 10 https://registry-1.docker.io/v2/ &> /dev/null; then
        warn "Docker Hub may be slow or unreachable. Installation may take longer."
    else
        success "Docker Hub is accessible"
    fi
}

check_port() {
    local port="$1"

    if ss -tuln | grep -q ":${port} "; then
        fatal "Port $port is already in use. Choose a different port."
    fi

    success "Port $port is available"
}

check_subuid() {
    local user
    user=$(whoami)

    if ! grep -q "^${user}:" /etc/subuid 2>/dev/null; then
        warn "No subuid mapping for $user. Will configure automatically."
        NEED_SUBUID=true
    else
        SUBUID_START=$(grep "^${user}:" /etc/subuid | cut -d: -f2)
        success "Subuid configured (starts at $SUBUID_START)"
        NEED_SUBUID=false
    fi

    if ! grep -q "^${user}:" /etc/subgid 2>/dev/null; then
        warn "No subgid mapping for $user. Will configure automatically."
        NEED_SUBGID=true
    else
        success "Subgid configured"
        NEED_SUBGID=false
    fi
}

check_existing_installation() {
    if [[ -d "$INSTALL_DIR" ]]; then
        if [[ -f "$INSTALL_DIR/docker-compose.yaml" ]] || [[ -f "$INSTALL_DIR/docker-compose.yml" ]]; then
            fatal "Existing installation detected at $INSTALL_DIR. Use update.sh to update or uninstall.sh to remove first."
        fi
    fi
    success "No existing installation found"
}

check_sudo() {
    # Use sudo -n to test passwordless sudo (works without TTY)
    if ! sudo -n true 2>/dev/null; then
        fatal "This script requires passwordless sudo access. Please configure NOPASSWD in /etc/sudoers."
    fi
    success "Sudo access verified"
}

# =============================================================================
# DOCKER ROOTLESS INSTALLATION (Official Method)
# =============================================================================

install_prerequisites() {
    info "Installing prerequisites..."
    log_cmd "apt update && apt install -y uidmap dbus-user-session curl slirp4netns fuse-overlayfs"

    sudo apt update >> "$LOG_FILE" 2>&1
    sudo apt install -y uidmap dbus-user-session curl slirp4netns fuse-overlayfs host >> "$LOG_FILE" 2>&1

    success "Prerequisites installed"
}

configure_subuid() {
    local user
    user=$(whoami)

    if [[ "$NEED_SUBUID" == "true" ]]; then
        info "Configuring subuid for $user..."
        sudo usermod --add-subuids 100000-165535 "$user"
        log "Added subuids 100000-165535 for $user"
    fi

    if [[ "$NEED_SUBGID" == "true" ]]; then
        info "Configuring subgid for $user..."
        sudo usermod --add-subgids 100000-165535 "$user"
        log "Added subgids 100000-165535 for $user"
    fi

    # Re-read subuid
    SUBUID_START=$(grep "^${user}:" /etc/subuid | cut -d: -f2)
    success "Subuid/subgid configured (subuid starts at $SUBUID_START)"
}

check_existing_docker() {
    # Check if system Docker is running
    if systemctl is-active docker.service &>/dev/null; then
        warn "System Docker service is running"
        return 0
    fi

    # Check if rootless Docker is already working
    if [[ -S "/run/user/$(id -u)/docker.sock" ]]; then
        export PATH="$HOME/bin:$PATH"
        export DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock"
        local security_opts
        security_opts=$(docker info -f '{{.SecurityOptions}}' 2>/dev/null)
        if [[ "$security_opts" == *"rootless"* ]]; then
            success "Rootless Docker is already installed and working"
            return 1  # Already have rootless, no need to install
        fi
    fi

    return 0  # Need to install
}

disable_system_docker() {
    info "Checking for system Docker..."

    # Check if system Docker exists and disable it
    if systemctl is-active docker.service &>/dev/null || systemctl is-enabled docker.service &>/dev/null; then
        info "Disabling system Docker service (required for rootless mode)..."
        sudo systemctl disable --now docker.service docker.socket 2>/dev/null || true
        log "Disabled system docker.service and docker.socket"
        success "System Docker disabled"
    else
        success "No system Docker service found"
    fi
}

install_rootless_docker() {
    info "Installing Docker in rootless mode..."
    info "Using official rootless installation script from get.docker.com/rootless"

    # Load nf_tables kernel module (required for rootless Docker networking)
    info "Loading nf_tables kernel module..."
    sudo modprobe nf_tables >> "$LOG_FILE" 2>&1 || warn "Could not load nf_tables module"

    # Install using the CORRECT rootless URL
    log_cmd "curl -fsSL https://get.docker.com/rootless | sh"

    # The rootless installer outputs to stderr, capture it
    curl -fsSL https://get.docker.com/rootless | sh >> "$LOG_FILE" 2>&1

    success "Docker rootless installation completed"
}

configure_docker_environment() {
    info "Configuring Docker environment..."

    local uid
    uid=$(id -u)

    # Add to .bashrc for interactive shells
    if ! grep -q "DOCKER_HOST" ~/.bashrc 2>/dev/null; then
        cat >> ~/.bashrc << EOF

# Rootless Docker configuration (added by install-uptime-kuma.sh)
export PATH=\$HOME/bin:\$PATH
export DOCKER_HOST=unix:///run/user/${uid}/docker.sock
EOF
        log "Added Docker environment to ~/.bashrc"
    fi

    # Add to .profile for login shells (needed for cron, SSH)
    if ! grep -q "DOCKER_HOST" ~/.profile 2>/dev/null; then
        cat >> ~/.profile << EOF

# Rootless Docker configuration (added by install-uptime-kuma.sh)
export PATH=\$HOME/bin:\$PATH
export DOCKER_HOST=unix:///run/user/${uid}/docker.sock
EOF
        log "Added Docker environment to ~/.profile"
    fi

    # Set for current session
    export PATH="$HOME/bin:$PATH"
    export DOCKER_HOST="unix:///run/user/${uid}/docker.sock"

    success "Docker environment configured"
}

enable_lingering() {
    info "Enabling user lingering (keeps services running after logout)..."

    sudo loginctl enable-linger "$(whoami)"

    # Enable and start Docker user service
    systemctl --user enable docker >> "$LOG_FILE" 2>&1 || true
    systemctl --user start docker >> "$LOG_FILE" 2>&1 || true

    success "User lingering enabled"
}

verify_rootless_docker() {
    info "Verifying Docker rootless installation..."

    # Give Docker a moment to start
    sleep 5

    # Check if docker command works
    if ! docker info &> /dev/null; then
        fatal "Docker verification failed. Cannot connect to Docker daemon."
    fi

    # CRITICAL: Verify rootless mode is actually active
    # Use formatted output for more reliable check
    local security_opts
    security_opts=$(docker info -f '{{.SecurityOptions}}' 2>/dev/null)

    if [[ "$security_opts" != *"rootless"* ]]; then
        error "Docker is running but NOT in rootless mode!"
        error "Security options: $security_opts"
        fatal "Rootless mode verification failed. Please check the installation."
    fi

    # Check socket location
    local socket_path="/run/user/$(id -u)/docker.sock"
    if [[ ! -S "$socket_path" ]]; then
        warn "Rootless socket not found at $socket_path"
    fi

    # Log verification details
    log "Docker version: $(docker --version)"
    log "Security options: $(docker info -f '{{.SecurityOptions}}' 2>/dev/null)"
    log "Docker root dir: $(docker info -f '{{.DockerRootDir}}' 2>/dev/null)"

    success "Docker rootless verified: $(docker --version)"
    success "Rootless mode confirmed (running as UID $(id -u))"
}

install_compose_plugin() {
    info "Checking Docker Compose plugin..."

    # Check if compose is already available
    if docker compose version &> /dev/null; then
        success "Docker Compose already available: $(docker compose version --short)"
        return 0
    fi

    info "Installing Docker Compose plugin..."
    mkdir -p ~/.docker/cli-plugins

    local compose_arch
    case "$DETECTED_ARCH" in
        x86_64) compose_arch="x86_64" ;;
        aarch64) compose_arch="aarch64" ;;
    esac

    log_cmd "curl -SL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-${compose_arch}"
    curl -SL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-${compose_arch}" \
        -o ~/.docker/cli-plugins/docker-compose >> "$LOG_FILE" 2>&1

    chmod +x ~/.docker/cli-plugins/docker-compose

    success "Docker Compose plugin installed: $(docker compose version --short)"
}

# =============================================================================
# UPTIME KUMA INSTALLATION
# =============================================================================

create_directories() {
    info "Creating directory structure..."

    mkdir -p "$INSTALL_DIR"/{data,config,backups}

    success "Directories created at $INSTALL_DIR"
}

fix_data_permissions() {
    info "Setting correct permissions for rootless Docker..."

    # In rootless Docker with user namespaces, container UID 1000 maps to:
    # host_uid = subuid_start + container_uid - 1
    # For subuid_start=100000 and container_uid=1000: host_uid = 100999
    local subuid_start
    subuid_start=$(grep "^$(whoami):" /etc/subuid | cut -d: -f2)

    if [[ -z "$subuid_start" ]]; then
        warn "Could not determine subuid start, skipping permission fix"
        return
    fi

    local mapped_uid=$((subuid_start + 1000 - 1))
    log "Subuid start: $subuid_start, Container UID 1000 -> Host UID $mapped_uid"

    # Set ownership on data and config directories
    sudo chown -R "$mapped_uid:$mapped_uid" "$INSTALL_DIR/data"
    sudo chown -R "$mapped_uid:$mapped_uid" "$INSTALL_DIR/config"

    success "Permissions set (container UID 1000 -> host UID $mapped_uid)"
}

create_docker_networks() {
    info "Creating Docker networks..."

    # Network for Uptime Kuma (external access)
    if docker network ls | grep -q "kuma"; then
        success "Network 'kuma' already exists"
    else
        docker network create kuma >> "$LOG_FILE" 2>&1
        success "Network 'kuma' created"
    fi

    # Network for database (internal only)
    if docker network ls | grep -q "kuma-db"; then
        success "Network 'kuma-db' already exists"
    else
        docker network create kuma-db >> "$LOG_FILE" 2>&1
        success "Network 'kuma-db' created"
    fi
}

generate_credentials() {
    info "Generating credentials..."

    MYSQL_ROOT_PASSWORD=$(generate_password)
    MYSQL_USER="uptimekuma"
    MYSQL_PASSWORD=$(generate_password)
    MYSQL_DATABASE="uptimekuma"

    # Create .env file (DO NOT LOG PASSWORDS)
    cat > "$INSTALL_DIR/.env" << EOF
# Uptime Kuma Configuration
# Generated: $(date)
# WARNING: Keep this file secure!

# MariaDB Root Password (for admin access only)
MYSQL_ROOT_PASSWORD=$MYSQL_ROOT_PASSWORD

# Application Database Credentials
UPTIME_KUMA_DB_NAME=$MYSQL_DATABASE
UPTIME_KUMA_DB_USERNAME=$MYSQL_USER
UPTIME_KUMA_DB_PASSWORD=$MYSQL_PASSWORD

# Timezone
TZ=$TIMEZONE

# Port (localhost only for security)
PORT=$PORT
EOF

    chmod 600 "$INSTALL_DIR/.env"

    log "Credentials file created at $INSTALL_DIR/.env (contents not logged)"
    success "Credentials generated and saved to .env"
}

create_compose_file() {
    info "Creating docker-compose.yaml..."

    cat > "$INSTALL_DIR/docker-compose.yaml" << 'EOF'
services:
  uptime-kuma:
    image: louislam/uptime-kuma:2-rootless
    container_name: uptime-kuma
    sysctls:
      - net.ipv4.ping_group_range=0 1000
    ports:
      - 127.0.0.1:${PORT:-3008}:3001
    restart: always
    volumes:
      - ./data:/app/data
    environment:
      - PUID=1000
      - PGID=1000
      - UPTIME_KUMA_DB_TYPE=mariadb
      - UPTIME_KUMA_DB_HOSTNAME=mariadb
      - UPTIME_KUMA_DB_PORT=3306
      - UPTIME_KUMA_DB_NAME=${UPTIME_KUMA_DB_NAME}
      - UPTIME_KUMA_DB_USERNAME=${UPTIME_KUMA_DB_USERNAME}
      - UPTIME_KUMA_DB_PASSWORD=${UPTIME_KUMA_DB_PASSWORD}
    security_opt:
      - no-new-privileges:true
    networks:
      - kuma
      - kuma-db
    depends_on:
      mariadb:
        condition: service_healthy

  mariadb:
    image: lscr.io/linuxserver/mariadb:latest
    container_name: mariadb
    environment:
      - PUID=1000
      - PGID=1000
      - TZ=${TZ:-UTC}
      - MYSQL_ROOT_PASSWORD=${MYSQL_ROOT_PASSWORD}
      - MYSQL_DATABASE=${UPTIME_KUMA_DB_NAME}
      - MYSQL_USER=${UPTIME_KUMA_DB_USERNAME}
      - MYSQL_PASSWORD=${UPTIME_KUMA_DB_PASSWORD}
    volumes:
      - ./config:/config
    security_opt:
      - no-new-privileges:true
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "mariadb-admin", "ping", "-h", "localhost", "-u", "root", "-p${MYSQL_ROOT_PASSWORD}"]
      interval: 10s
      timeout: 5s
      retries: 5
    networks:
      - kuma-db

networks:
  kuma:
    external: true
  kuma-db:
    external: true
EOF

    success "docker-compose.yaml created (using louislam/uptime-kuma:2-rootless)"
}

start_services() {
    info "Starting services..."

    cd "$INSTALL_DIR"
    docker compose up -d >> "$LOG_FILE" 2>&1

    success "Services started"
}

wait_for_healthy() {
    info "Waiting for containers to be healthy..."

    local max_attempts=30
    local attempt=0

    while [[ $attempt -lt $max_attempts ]]; do
        sleep 10
        ((attempt++))

        local mariadb_health
        local kuma_health

        mariadb_health=$(docker inspect --format='{{.State.Health.Status}}' mariadb 2>/dev/null || echo "unknown")
        kuma_health=$(docker inspect --format='{{.State.Health.Status}}' uptime-kuma 2>/dev/null || echo "unknown")

        echo -en "\r  MariaDB: $mariadb_health | Uptime Kuma: $kuma_health (attempt $attempt/$max_attempts)"

        if [[ "$mariadb_health" == "healthy" && "$kuma_health" == "healthy" ]]; then
            echo ""
            success "All containers are healthy"
            return 0
        fi
    done

    echo ""
    warn "Containers did not become healthy in time. Check with: docker compose logs"
    return 1
}

create_backup_script() {
    info "Creating backup script..."

    local uid
    uid=$(id -u)

    cat > "$INSTALL_DIR/backup.sh" << EOF
#!/bin/bash
set -euo pipefail

# Rootless Docker environment (required for cron)
export PATH=\$HOME/bin:\$PATH
export DOCKER_HOST=unix:///run/user/${uid}/docker.sock

# Configuration
BACKUP_DIR="$INSTALL_DIR/backups"
RETENTION_DAYS=$BACKUP_RETENTION
TIMESTAMP=\$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="\$BACKUP_DIR/uptimekuma_\$TIMESTAMP.sql.gz"

# Ensure backup directory exists
mkdir -p "\$BACKUP_DIR"

# Check if database exists (Uptime Kuma creates it on first setup)
if ! docker exec mariadb mariadb -u root -p"\${MYSQL_ROOT_PASSWORD:-}" -e "USE uptimekuma" 2>/dev/null; then
    echo "[\$(date)] Skipping backup - database not yet created (run Uptime Kuma setup wizard first)"
    exit 0
fi

# Load credentials
source "$INSTALL_DIR/.env"

# Create database backup
docker exec mariadb mariadb-dump -u "\$UPTIME_KUMA_DB_USERNAME" -p"\$UPTIME_KUMA_DB_PASSWORD" "\$UPTIME_KUMA_DB_NAME" | gzip > "\$BACKUP_FILE"

# Remove old backups
find "\$BACKUP_DIR" -name "uptimekuma_*.sql.gz" -type f -mtime +\$RETENTION_DAYS -delete

echo "[\$(date)] Backup created: \$BACKUP_FILE"
EOF

    chmod +x "$INSTALL_DIR/backup.sh"
    success "Backup script created"
}

create_update_script() {
    info "Creating update script..."

    local uid
    uid=$(id -u)

    cat > "$INSTALL_DIR/update.sh" << EOF
#!/bin/bash
set -euo pipefail

# Rootless Docker environment
export PATH=\$HOME/bin:\$PATH
export DOCKER_HOST=unix:///run/user/${uid}/docker.sock

INSTALL_DIR="$INSTALL_DIR"

cd "\$INSTALL_DIR"

echo "Creating backup before update..."
./backup.sh || echo "Backup skipped (database may not exist yet)"

echo "Pulling latest images..."
docker compose pull

echo "Recreating containers with new images..."
docker compose up -d --force-recreate

echo "Waiting for containers to be healthy..."
sleep 30

docker compose ps

echo ""
echo "Update complete!"
EOF

    chmod +x "$INSTALL_DIR/update.sh"
    success "Update script created"
}

create_uninstall_script() {
    info "Creating uninstall script..."

    local uid
    uid=$(id -u)

    cat > "$INSTALL_DIR/uninstall.sh" << EOF
#!/bin/bash
set -euo pipefail

# Rootless Docker environment
export PATH=\$HOME/bin:\$PATH
export DOCKER_HOST=unix:///run/user/${uid}/docker.sock

INSTALL_DIR="$INSTALL_DIR"

echo "========================================"
echo "  Uptime Kuma Uninstaller"
echo "========================================"
echo ""
echo "This will:"
echo "  - Stop and remove containers"
echo "  - Remove Docker networks"
echo "  - Remove cron job"
echo "  - Optionally remove all data"
echo ""
echo "Type UNINSTALL to confirm:"
read -r confirmation

if [[ "\$confirmation" != "UNINSTALL" ]]; then
    echo "Aborted."
    exit 1
fi

cd "\$INSTALL_DIR"

echo ""
echo "Creating final backup..."
./backup.sh || echo "Backup failed or skipped, continuing..."

echo "Stopping containers..."
docker compose down || true

echo "Removing networks..."
docker network rm kuma 2>/dev/null || true
docker network rm kuma-db 2>/dev/null || true

echo "Removing cron job..."
crontab -l 2>/dev/null | grep -v "uptime-kuma/backup.sh" | crontab - || true

echo ""
echo "Remove data directory? This will delete all monitoring data and backups."
echo "Type DELETE to confirm, or press Enter to keep data:"
read -r delete_data

if [[ "\$delete_data" == "DELETE" ]]; then
    echo "Removing data directory..."
    rm -rf "\$INSTALL_DIR"
    echo "Data removed."
else
    echo "Data kept at \$INSTALL_DIR"
fi

echo ""
echo "Uninstallation complete."
echo ""
echo "To also remove rootless Docker:"
echo "  systemctl --user stop docker"
echo "  systemctl --user disable docker"
echo "  dockerd-rootless-setuptool.sh uninstall"
EOF

    chmod +x "$INSTALL_DIR/uninstall.sh"
    success "Uninstall script created"
}

setup_cron() {
    info "Setting up backup cron job..."

    # Remove existing entry if present
    crontab -l 2>/dev/null | grep -v "uptime-kuma/backup.sh" | crontab - 2>/dev/null || true

    # Add new cron job
    (crontab -l 2>/dev/null; echo "0 2 * * * $INSTALL_DIR/backup.sh >> $INSTALL_DIR/backups/backup.log 2>&1") | crontab -

    success "Cron job added (daily at 2 AM)"
}

# =============================================================================
# CADDY INSTALLATION (OPTIONAL)
# =============================================================================

install_caddy() {
    info "Installing Caddy..."

    sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https >> "$LOG_FILE" 2>&1

    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | \
        sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg 2>/dev/null

    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | \
        sudo tee /etc/apt/sources.list.d/caddy-stable.list > /dev/null

    sudo apt update >> "$LOG_FILE" 2>&1
    sudo apt install -y caddy >> "$LOG_FILE" 2>&1

    success "Caddy installed"
}

configure_caddy() {
    local domain="$1"

    info "Configuring Caddy for $domain..."

    sudo tee /etc/caddy/Caddyfile > /dev/null << EOF
$domain {
    reverse_proxy localhost:$PORT
}
EOF

    sudo systemctl enable caddy >> "$LOG_FILE" 2>&1
    sudo systemctl reload caddy >> "$LOG_FILE" 2>&1 || sudo systemctl restart caddy >> "$LOG_FILE" 2>&1

    success "Caddy configured for $domain"
}

verify_https() {
    local domain="$1"
    local max_attempts=6
    local attempt=0

    info "Verifying HTTPS (this may take a minute for certificate)..."

    while [[ $attempt -lt $max_attempts ]]; do
        sleep 10
        attempt=$((attempt + 1))

        if curl -s --max-time 10 "https://$domain" > /dev/null 2>&1; then
            success "HTTPS verified for https://$domain"
            return 0
        fi

        echo -en "\r  Waiting for SSL certificate... (attempt $attempt/$max_attempts)"
    done

    echo ""
    warn "HTTPS verification timed out. Certificate may still be provisioning."
    return 0  # Don't fail the installation just because HTTPS verification timed out
}

# =============================================================================
# MAIN
# =============================================================================

main() {
    print_banner

    # Pre-flight checks (before INSTALL_DIR is set)
    echo ""
    echo -e "${YELLOW}=== Pre-flight Checks ===${NC}"
    check_not_root
    check_sudo
    check_os
    check_architecture

    # User prompts
    echo ""
    echo -e "${YELLOW}=== Configuration ===${NC}"

    INSTALL_DIR=$(prompt "Installation directory" "$DEFAULT_INSTALL_DIR")
    INSTALL_DIR="${INSTALL_DIR/#\~/$HOME}"  # Expand tilde

    # Initialize logging now that we have INSTALL_DIR
    log_init

    # System info logging
    log "=== System Information ==="
    log "OS: $(cat /etc/os-release 2>/dev/null | grep PRETTY_NAME | cut -d= -f2)"
    log "Kernel: $(uname -r)"
    log "Architecture: $(uname -m)"
    log "User: $(whoami)"
    log "UID: $(id -u)"
    log "GID: $(id -g)"
    log ""

    PORT=$(prompt "Port for Uptime Kuma" "$DEFAULT_PORT")

    echo ""
    echo "Common timezones: UTC, America/New_York, America/Los_Angeles, Europe/London, Asia/Tokyo"
    TIMEZONE=$(prompt "Timezone" "$DEFAULT_TIMEZONE")

    BACKUP_RETENTION=$(prompt "Backup retention (days)" "$DEFAULT_BACKUP_RETENTION")

    # Check for existing installation
    check_existing_installation

    # Docker installation check
    INSTALL_DOCKER="n"
    if check_existing_docker; then
        echo ""
        if prompt_yn "Install/configure rootless Docker?" "y"; then
            INSTALL_DOCKER="y"
        else
            # Verify current Docker is actually rootless
            if ! docker info 2>/dev/null | grep -q "rootless"; then
                fatal "Current Docker installation is NOT rootless. Please install rootless Docker or allow this script to configure it."
            fi
        fi
    fi

    # Caddy prompt
    SETUP_CADDY="n"
    CADDY_DOMAIN=""
    echo ""
    echo -e "${CYAN}Reverse Proxy:${NC}"
    echo "  Uptime Kuma will be bound to localhost:$PORT for security."
    echo "  You need a reverse proxy to expose it externally."
    echo "  Recommended: Use Pangolin or your existing reverse proxy"
    echo "  Optional: This script can configure Caddy for simple setups"
    echo ""
    if prompt_yn "Setup Caddy reverse proxy? (requires domain pointing to this server)" "n"; then
        SETUP_CADDY="y"
        CADDY_DOMAIN=$(prompt "Domain name (e.g., status.example.com)" "")

        if [[ -z "$CADDY_DOMAIN" ]]; then
            fatal "Domain name is required for Caddy setup."
        fi
    fi

    # Network checks
    echo ""
    echo -e "${YELLOW}=== Network Checks ===${NC}"
    check_internet
    check_docker_hub
    check_port "$PORT"
    check_subuid

    # DNS check for Caddy
    if [[ "$SETUP_CADDY" == "y" ]]; then
        SERVER_IP=$(get_public_ip)
        if [[ -n "$SERVER_IP" ]]; then
            info "Server public IP: $SERVER_IP"
            if ! check_dns_record "$CADDY_DOMAIN" "$SERVER_IP"; then
                warn "DNS A record for $CADDY_DOMAIN may not point to this server."
                if ! prompt_yn "Continue anyway?" "n"; then
                    fatal "Aborted. Please configure DNS and try again."
                fi
            fi
        else
            warn "Could not determine server IP. Skipping DNS verification."
        fi
    fi

    # Summary
    echo ""
    echo -e "${YELLOW}=== Installation Summary ===${NC}"
    echo "  Install directory: $INSTALL_DIR"
    echo "  Port: $PORT (localhost only)"
    echo "  Timezone: $TIMEZONE"
    echo "  Backup retention: $BACKUP_RETENTION days"
    echo "  Install rootless Docker: $INSTALL_DOCKER"
    echo "  Setup Caddy: $SETUP_CADDY"
    [[ -n "$CADDY_DOMAIN" ]] && echo "  Domain: $CADDY_DOMAIN"
    echo ""
    echo -e "${CYAN}Docker image: louislam/uptime-kuma:2-rootless${NC}"
    echo ""

    if ! prompt_yn "Proceed with installation?" "y"; then
        fatal "Installation aborted by user."
    fi

    # Installation
    echo ""
    echo -e "${YELLOW}=== Installing ===${NC}"

    install_prerequisites

    if [[ "$NEED_SUBUID" == "true" || "$NEED_SUBGID" == "true" ]]; then
        configure_subuid
    fi

    if [[ "$INSTALL_DOCKER" == "y" ]]; then
        disable_system_docker
        install_rootless_docker
        configure_docker_environment
        enable_lingering
    fi

    # Always ensure environment is set
    configure_docker_environment

    # Verify Docker is working AND rootless
    verify_rootless_docker
    install_compose_plugin

    # Install Uptime Kuma
    create_directories
    fix_data_permissions
    create_docker_networks
    generate_credentials
    create_compose_file
    start_services

    if ! wait_for_healthy; then
        warn "Containers may still be starting. Check status with: cd $INSTALL_DIR && docker compose ps"
    fi

    create_backup_script
    create_update_script
    create_uninstall_script
    setup_cron

    # Caddy setup
    if [[ "$SETUP_CADDY" == "y" ]]; then
        echo ""
        echo -e "${YELLOW}=== Setting up Caddy ===${NC}"
        install_caddy
        configure_caddy "$CADDY_DOMAIN"
        verify_https "$CADDY_DOMAIN"
    fi

    # Final summary
    echo ""
    echo -e "${GREEN}========================================"
    echo "  Installation Complete!"
    echo "========================================${NC}"
    echo ""
    echo "  Uptime Kuma: http://localhost:$PORT"
    [[ -n "$CADDY_DOMAIN" ]] && echo "  HTTPS URL: https://$CADDY_DOMAIN"
    echo ""
    echo "  Installation: $INSTALL_DIR"
    echo "  Credentials: $INSTALL_DIR/.env"
    echo "  Logs: $LOG_FILE"
    echo ""
    echo "  Scripts:"
    echo "    Update:    $INSTALL_DIR/update.sh"
    echo "    Backup:    $INSTALL_DIR/backup.sh"
    echo "    Uninstall: $INSTALL_DIR/uninstall.sh"
    echo ""
    echo -e "${YELLOW}IMPORTANT:${NC}"
    echo "  1. Run 'source ~/.bashrc' or open a new terminal"
    echo "  2. NEVER use 'sudo' with docker commands (rootless runs as your user)"
    echo "  3. Uptime Kuma is bound to localhost only - use a reverse proxy for external access"
    echo ""
    echo -e "${GREEN}Rootless Docker verified - running as non-root user${NC}"
    echo ""
    echo "View logs: cd $INSTALL_DIR && docker compose logs -f"
    echo ""
}

# Run main
main "$@"
