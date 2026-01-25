#!/bin/bash
#
# Uptime Kuma - Uninstall Script
# Safely removes Uptime Kuma installation with optional data cleanup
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

prompt() {
    local message="$1"
    local response

    echo -en "${CYAN}$message${NC} "
    read -r response
    echo "$response"
}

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

# =============================================================================
# UNINSTALL FUNCTIONS
# =============================================================================

check_installation() {
    if [[ ! -d "$INSTALL_DIR" ]]; then
        fatal "Installation not found at $INSTALL_DIR"
    fi
    success "Installation found at $INSTALL_DIR"
}

show_what_will_be_removed() {
    echo ""
    echo -e "${YELLOW}The following will be removed:${NC}"
    echo ""
    echo "  Containers:"
    echo "    - uptime-kuma"
    echo "    - uptime-mariadb"
    echo ""
    echo "  Docker network:"
    echo "    - uptime-network"
    echo ""
    echo "  Cron job:"
    echo "    - Daily backup task"
    echo ""
    echo "  Docker environment (from ~/.profile):"
    echo "    - PATH modification"
    echo "    - DOCKER_HOST variable"
    echo ""

    if [[ -d "$INSTALL_DIR/data" ]]; then
        local data_size
        data_size=$(du -sh "$INSTALL_DIR/data" 2>/dev/null | cut -f1 || echo "unknown")
        echo "  Data directory ($data_size):"
        echo "    - $INSTALL_DIR/data/uptime-kuma"
        echo "    - $INSTALL_DIR/data/mariadb"
    fi

    if [[ -d "$INSTALL_DIR/backups" ]]; then
        local backup_count
        backup_count=$(find "$INSTALL_DIR/backups" -name "*.sql.gz" 2>/dev/null | wc -l || echo "0")
        echo ""
        echo "  Backups ($backup_count files):"
        echo "    - $INSTALL_DIR/backups/"
    fi

    echo ""
}

confirm_uninstall() {
    echo -e "${RED}========================================"
    echo "  WARNING: DESTRUCTIVE OPERATION"
    echo "========================================${NC}"
    echo ""
    echo "This will permanently remove your Uptime Kuma installation."
    echo ""

    local confirmation
    confirmation=$(prompt "Type UNINSTALL to confirm:")

    if [[ "$confirmation" != "UNINSTALL" ]]; then
        info "Uninstallation cancelled."
        exit 0
    fi

    echo ""
}

create_final_backup() {
    info "Creating final backup..."

    if [[ -x "$INSTALL_DIR/backup.sh" ]]; then
        if "$INSTALL_DIR/backup.sh" 2>/dev/null; then
            success "Final backup created"

            # Show backup location
            local latest_backup
            latest_backup=$(ls -t "$INSTALL_DIR/backups/"*.sql.gz 2>/dev/null | head -1 || echo "")
            if [[ -n "$latest_backup" ]]; then
                info "Backup saved to: $latest_backup"
            fi
        else
            warn "Backup failed (database may not be running)"
        fi
    else
        warn "Backup script not found"
    fi
}

stop_containers() {
    info "Stopping containers..."

    cd "$INSTALL_DIR"

    if docker compose down 2>/dev/null; then
        success "Containers stopped and removed"
    else
        warn "Could not stop containers (may already be stopped)"
    fi
}

remove_network() {
    info "Removing Docker network..."

    if docker network rm uptime-network 2>/dev/null; then
        success "Network 'uptime-network' removed"
    else
        warn "Could not remove network (may not exist or be in use)"
    fi
}

remove_cron() {
    info "Removing cron job..."

    if crontab -l 2>/dev/null | grep -q "uptime-kuma/backup.sh"; then
        crontab -l 2>/dev/null | grep -v "uptime-kuma/backup.sh" | crontab -
        success "Cron job removed"
    else
        info "No cron job found"
    fi
}

remove_caddy_config() {
    if [[ -f /etc/caddy/Caddyfile ]]; then
        echo ""
        if prompt_yn "Remove Caddy configuration?" "n"; then
            info "Backing up and removing Caddy config..."

            # Backup current config
            sudo cp /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.backup.$(date +%Y%m%d)" 2>/dev/null || true

            # Check if Caddyfile only contains our config
            local line_count
            line_count=$(wc -l < /etc/caddy/Caddyfile)

            if [[ $line_count -le 5 ]]; then
                # Probably just our config, offer to remove entirely
                if prompt_yn "Caddyfile appears to only contain Uptime Kuma config. Reset to default?" "y"; then
                    echo "# Caddy configuration" | sudo tee /etc/caddy/Caddyfile > /dev/null
                    sudo systemctl reload caddy 2>/dev/null || true
                    success "Caddy config reset"
                fi
            else
                warn "Caddyfile contains multiple configurations."
                echo "Please manually edit /etc/caddy/Caddyfile to remove Uptime Kuma entries."
            fi
        fi
    fi
}

prompt_data_removal() {
    echo ""
    echo -e "${YELLOW}Data Removal Options:${NC}"
    echo ""
    echo "  1) Keep all data (can restore later)"
    echo "  2) Remove installation files only (keep backups)"
    echo "  3) Remove everything including backups"
    echo ""

    local choice
    choice=$(prompt "Choose option [1-3]:")

    case "$choice" in
        1)
            info "Keeping all data at $INSTALL_DIR"
            REMOVE_DATA="none"
            ;;
        2)
            REMOVE_DATA="partial"
            ;;
        3)
            echo ""
            echo -e "${RED}This will permanently delete all monitoring data and backups!${NC}"
            local confirm
            confirm=$(prompt "Type DELETE to confirm:")
            if [[ "$confirm" == "DELETE" ]]; then
                REMOVE_DATA="full"
            else
                info "Keeping data"
                REMOVE_DATA="none"
            fi
            ;;
        *)
            info "Invalid option. Keeping all data."
            REMOVE_DATA="none"
            ;;
    esac
}

remove_data() {
    case "$REMOVE_DATA" in
        partial)
            info "Removing installation files (keeping backups)..."

            # Keep backups, remove everything else
            if [[ -d "$INSTALL_DIR/backups" ]]; then
                local backup_temp="/tmp/uptime-kuma-backups-$$"
                mv "$INSTALL_DIR/backups" "$backup_temp"
                rm -rf "$INSTALL_DIR"
                mkdir -p "$INSTALL_DIR"
                mv "$backup_temp" "$INSTALL_DIR/backups"
                success "Installation removed. Backups kept at $INSTALL_DIR/backups"
            else
                rm -rf "$INSTALL_DIR"
                success "Installation removed"
            fi
            ;;
        full)
            info "Removing all data..."
            rm -rf "$INSTALL_DIR"
            success "All data removed"
            ;;
        none)
            info "Data kept at $INSTALL_DIR"
            ;;
    esac
}

remove_docker_environment() {
    info "Removing Docker environment from ~/.profile..."

    if [[ -f ~/.profile ]]; then
        # Create backup
        cp ~/.profile "$HOME/.profile.backup.$(date +%Y%m%d)"

        # Remove Docker-related lines
        sed -i '/# Rootless Docker configuration/d' ~/.profile
        sed -i '/DOCKER_HOST=unix:/d' ~/.profile
        sed -i '/PATH=\$HOME\/bin:\$PATH/d' ~/.profile

        # Clean up empty lines at end of file
        sed -i -e :a -e '/^\n*$/{$d;N;ba' -e '}' ~/.profile 2>/dev/null || true

        success "Docker environment removed from ~/.profile"
    fi
}

prompt_remove_docker() {
    echo ""
    if prompt_yn "Also remove rootless Docker entirely?" "n"; then
        info "Removing rootless Docker..."

        # Stop Docker service
        systemctl --user stop docker 2>/dev/null || true
        systemctl --user disable docker 2>/dev/null || true

        # Run uninstall script
        if command -v dockerd-rootless-setuptool.sh &> /dev/null; then
            dockerd-rootless-setuptool.sh uninstall 2>/dev/null || true
        fi

        # Remove Docker files
        rm -rf ~/.docker 2>/dev/null || true
        rm -rf ~/.local/share/docker 2>/dev/null || true

        success "Rootless Docker removed"
    else
        info "Keeping rootless Docker installed"
    fi
}

show_summary() {
    echo ""
    echo -e "${GREEN}========================================"
    echo "  Uninstallation Complete"
    echo "========================================${NC}"
    echo ""

    case "$REMOVE_DATA" in
        full)
            echo "  All Uptime Kuma data has been removed."
            ;;
        partial)
            echo "  Backups preserved at: $INSTALL_DIR/backups"
            ;;
        none)
            echo "  Data preserved at: $INSTALL_DIR"
            echo "  You can restore from backups in: $INSTALL_DIR/backups"
            ;;
    esac

    echo ""
    echo "To reinstall, run the installation script again."
    echo ""
}

# =============================================================================
# MAIN
# =============================================================================

main() {
    echo -e "${CYAN}"
    echo "========================================"
    echo "  Uptime Kuma - Uninstall Script"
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

    # Setup environment
    setup_environment

    # Check installation exists
    check_installation

    # Show what will be removed
    show_what_will_be_removed

    # Confirm
    confirm_uninstall

    # Process
    echo ""
    echo -e "${YELLOW}=== Uninstalling ===${NC}"

    create_final_backup
    stop_containers
    remove_network
    remove_cron
    remove_caddy_config

    prompt_data_removal
    remove_data
    remove_docker_environment
    prompt_remove_docker

    show_summary
}

# Global for data removal decision
REMOVE_DATA="none"

# Run main
main "$@"
