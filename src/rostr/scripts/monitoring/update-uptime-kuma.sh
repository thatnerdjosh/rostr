#!/bin/bash
#
# Uptime Kuma - Update Script
# Updates containers to latest versions with automatic backup
#

set -euo pipefail

# =============================================================================
# CONFIGURATION
# =============================================================================

SCRIPT_VERSION="1.0.0"
DEFAULT_INSTALL_DIR="$HOME/uptime-kuma"

# =============================================================================
# COLORS AND OUTPUT
# =============================================================================

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

success() {
    echo -e "${GREEN}[OK]${NC} $1"
}

warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

fatal() {
    error "$1"
    exit 1
}

# =============================================================================
# ENVIRONMENT SETUP
# =============================================================================

setup_environment() {
    local uid
    uid=$(id -u)

    export PATH="$HOME/bin:$PATH"
    export DOCKER_HOST="unix:///run/user/${uid}/docker.sock"
}

# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

prompt_yn() {
    local message="$1"
    local default="$2"
    local response

    if [[ "$default" == "y" ]]; then
        echo -en "${CYAN}$message${NC} [Y/n]: "
    else
        echo -en "${CYAN}$message${NC} [y/N]: "
    fi
    read -r response
    response="${response:-$default}"
    [[ "${response,,}" == "y" || "${response,,}" == "yes" ]]
}

get_image_digest() {
    local container="$1"
    docker inspect --format='{{.Image}}' "$container" 2>/dev/null || echo "unknown"
}

get_container_status() {
    local container="$1"
    docker inspect --format='{{.State.Status}}' "$container" 2>/dev/null || echo "unknown"
}

get_container_health() {
    local container="$1"
    docker inspect --format='{{.State.Health.Status}}' "$container" 2>/dev/null || echo "unknown"
}

# =============================================================================
# PRE-FLIGHT CHECKS
# =============================================================================

check_installation() {
    if [[ ! -d "$INSTALL_DIR" ]]; then
        fatal "Installation not found at $INSTALL_DIR"
    fi

    if [[ ! -f "$INSTALL_DIR/docker-compose.yaml" ]] && [[ ! -f "$INSTALL_DIR/docker-compose.yml" ]]; then
        fatal "docker-compose.yaml not found in $INSTALL_DIR"
    fi

    success "Installation found at $INSTALL_DIR"
}

check_docker() {
    if ! docker info &> /dev/null; then
        fatal "Cannot connect to Docker. Run 'source ~/.profile' or check Docker status."
    fi
    success "Docker is accessible"
}

check_containers() {
    cd "$INSTALL_DIR"

    local mariadb_status
    local kuma_status

    mariadb_status=$(get_container_status "uptime-mariadb")
    kuma_status=$(get_container_status "uptime-kuma")

    if [[ "$mariadb_status" != "running" ]]; then
        warn "MariaDB container is not running (status: $mariadb_status)"
    fi

    if [[ "$kuma_status" != "running" ]]; then
        warn "Uptime Kuma container is not running (status: $kuma_status)"
    fi
}

# =============================================================================
# UPDATE FUNCTIONS
# =============================================================================

show_current_versions() {
    info "Current container images:"

    local mariadb_image
    local kuma_image

    mariadb_image=$(docker inspect --format='{{.Config.Image}}' uptime-mariadb 2>/dev/null || echo "not found")
    kuma_image=$(docker inspect --format='{{.Config.Image}}' uptime-kuma 2>/dev/null || echo "not found")

    echo "  MariaDB: $mariadb_image"
    echo "  Uptime Kuma: $kuma_image"

    # Store digests for comparison
    OLD_MARIADB_DIGEST=$(get_image_digest "uptime-mariadb")
    OLD_KUMA_DIGEST=$(get_image_digest "uptime-kuma")
}

create_backup() {
    info "Creating backup before update..."

    if [[ -x "$INSTALL_DIR/backup.sh" ]]; then
        if "$INSTALL_DIR/backup.sh"; then
            success "Backup completed"
        else
            warn "Backup failed"
            if ! prompt_yn "Continue without backup?" "n"; then
                fatal "Update aborted."
            fi
        fi
    else
        warn "Backup script not found or not executable"
    fi
}

pull_images() {
    info "Pulling latest images..."

    cd "$INSTALL_DIR"
    docker compose pull

    success "Images pulled"
}

recreate_containers() {
    info "Recreating containers with new images..."

    cd "$INSTALL_DIR"
    docker compose up -d --force-recreate

    success "Containers recreated"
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

        mariadb_health=$(get_container_health "uptime-mariadb")
        kuma_health=$(get_container_health "uptime-kuma")

        echo -en "\r  MariaDB: $mariadb_health | Uptime Kuma: $kuma_health (attempt $attempt/$max_attempts)"

        if [[ "$mariadb_health" == "healthy" && "$kuma_health" == "healthy" ]]; then
            echo ""
            success "All containers are healthy"
            return 0
        fi
    done

    echo ""
    warn "Containers did not become healthy in expected time"
    return 1
}

show_update_summary() {
    info "Checking for image updates..."

    local new_mariadb_digest
    local new_kuma_digest

    new_mariadb_digest=$(get_image_digest "uptime-mariadb")
    new_kuma_digest=$(get_image_digest "uptime-kuma")

    echo ""
    echo "Image changes:"
    if [[ "$OLD_MARIADB_DIGEST" != "$new_mariadb_digest" ]]; then
        echo -e "  MariaDB: ${GREEN}Updated${NC}"
    else
        echo -e "  MariaDB: ${YELLOW}No change${NC}"
    fi

    if [[ "$OLD_KUMA_DIGEST" != "$new_kuma_digest" ]]; then
        echo -e "  Uptime Kuma: ${GREEN}Updated${NC}"
    else
        echo -e "  Uptime Kuma: ${YELLOW}No change${NC}"
    fi
}

rollback() {
    warn "Update failed. Attempting rollback..."

    cd "$INSTALL_DIR"

    # Stop containers
    docker compose down 2>/dev/null || true

    # Restart with existing images (no pull)
    docker compose up -d

    if wait_for_healthy; then
        success "Rollback successful. Containers restarted with previous images."
    else
        error "Rollback may have failed. Check container status."
    fi
}

# =============================================================================
# MAIN
# =============================================================================

main() {
    echo -e "${CYAN}"
    echo "========================================"
    echo "  Uptime Kuma - Update Script"
    echo "  Version: $SCRIPT_VERSION"
    echo "========================================"
    echo -e "${NC}"

    # Parse arguments
    INSTALL_DIR="$DEFAULT_INSTALL_DIR"

    while [[ $# -gt 0 ]]; do
        case $1 in
            -d|--dir)
                INSTALL_DIR="$2"
                shift 2
                ;;
            -h|--help)
                echo "Usage: $0 [-d|--dir <install_dir>]"
                echo ""
                echo "Options:"
                echo "  -d, --dir    Installation directory (default: $DEFAULT_INSTALL_DIR)"
                echo "  -h, --help   Show this help message"
                exit 0
                ;;
            *)
                fatal "Unknown option: $1"
                ;;
        esac
    done

    INSTALL_DIR="${INSTALL_DIR/#\~/$HOME}"

    # Setup
    setup_environment

    # Pre-flight checks
    echo ""
    echo -e "${YELLOW}=== Pre-flight Checks ===${NC}"
    check_installation
    check_docker
    check_containers

    # Show current versions
    echo ""
    echo -e "${YELLOW}=== Current Status ===${NC}"
    show_current_versions
    echo ""

    cd "$INSTALL_DIR"
    docker compose ps

    echo ""
    if ! prompt_yn "Proceed with update?" "y"; then
        info "Update cancelled."
        exit 0
    fi

    # Update process
    echo ""
    echo -e "${YELLOW}=== Updating ===${NC}"

    create_backup
    pull_images

    # Recreate with error handling
    if ! recreate_containers; then
        rollback
        fatal "Update failed. Rollback attempted."
    fi

    # Wait for healthy with rollback on failure
    if ! wait_for_healthy; then
        if prompt_yn "Containers not healthy. Attempt rollback?" "y"; then
            rollback
        fi
    fi

    # Summary
    show_update_summary

    echo ""
    echo -e "${GREEN}========================================"
    echo "  Update Complete!"
    echo "========================================${NC}"
    echo ""

    cd "$INSTALL_DIR"
    docker compose ps

    echo ""
    echo "View logs: docker compose logs -f"
}

# Store original digests globally
OLD_MARIADB_DIGEST=""
OLD_KUMA_DIGEST=""

# Run main
main "$@"
