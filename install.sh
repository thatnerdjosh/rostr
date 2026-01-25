#!/bin/bash
# rostr installer - one-line installation script
# Usage: curl -fsSL https://raw.githubusercontent.com/wnstify/rostr/main/install.sh | bash

set -e

REPO_URL="https://github.com/wnstify/rostr.git"
INSTALL_DIR="$HOME/.rostr"
BRANCH="main"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

info() { echo -e "${CYAN}[INFO]${NC} $1"; }
success() { echo -e "${GREEN}[OK]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

echo ""
echo -e "${CYAN}╭─────────────────────────────────────╮${NC}"
echo -e "${CYAN}│       rostr installer v1.0.0        │${NC}"
echo -e "${CYAN}╰─────────────────────────────────────╯${NC}"
echo ""

# Check OS
if [[ "$OSTYPE" != "linux-gnu"* ]] && [[ "$OSTYPE" != "darwin"* ]]; then
    error "rostr requires Linux or macOS"
fi

# Detect package manager and install dependencies
install_dependencies() {
    local packages_needed=()

    # Check git
    if ! command -v git &> /dev/null; then
        packages_needed+=("git")
    fi

    # Check Python 3
    if ! command -v python3 &> /dev/null; then
        packages_needed+=("python3")
    fi

    # Check pip
    if ! command -v pip3 &> /dev/null && ! python3 -m pip --version &> /dev/null 2>&1; then
        packages_needed+=("python3-pip")
    fi

    # Check venv
    if ! python3 -c "import ensurepip" &> /dev/null 2>&1; then
        packages_needed+=("python3-venv")
    fi

    if [[ ${#packages_needed[@]} -eq 0 ]]; then
        return 0
    fi

    info "Installing dependencies: ${packages_needed[*]}"

    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        if command -v apt &> /dev/null; then
            sudo apt update -qq
            sudo apt install -y -qq "${packages_needed[@]}"
        elif command -v dnf &> /dev/null; then
            sudo dnf install -y -q "${packages_needed[@]}"
        elif command -v yum &> /dev/null; then
            sudo yum install -y -q "${packages_needed[@]}"
        elif command -v pacman &> /dev/null; then
            sudo pacman -S --noconfirm "${packages_needed[@]}"
        else
            error "Could not detect package manager. Please install manually: ${packages_needed[*]}"
        fi
    elif [[ "$OSTYPE" == "darwin"* ]]; then
        if command -v brew &> /dev/null; then
            brew install "${packages_needed[@]}"
        else
            error "Homebrew required on macOS. Install from https://brew.sh"
        fi
    fi

    success "Dependencies installed"
}

# Install dependencies first
info "Checking dependencies..."
install_dependencies

# Verify Python version
info "Checking Python version..."
PYTHON_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
PYTHON_MAJOR=$(echo "$PYTHON_VERSION" | cut -d. -f1)
PYTHON_MINOR=$(echo "$PYTHON_VERSION" | cut -d. -f2)

if [[ "$PYTHON_MAJOR" -lt 3 ]] || [[ "$PYTHON_MAJOR" -eq 3 && "$PYTHON_MINOR" -lt 12 ]]; then
    error "Python 3.12+ required (found $PYTHON_VERSION)"
fi
success "Python $PYTHON_VERSION"

# Check if already installed
if [[ -d "$INSTALL_DIR" ]]; then
    warn "rostr is already installed at $INSTALL_DIR"
    read -p "Remove and reinstall? [y/N] " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        info "Removing existing installation..."
        rm -rf "$INSTALL_DIR"
    else
        echo "Installation cancelled."
        exit 0
    fi
fi

# Cleanup on failure
cleanup() {
    if [[ -d "$INSTALL_DIR" ]]; then
        rm -rf "$INSTALL_DIR"
    fi
}
trap cleanup ERR

# Clone repository
info "Cloning rostr..."
git clone -b "$BRANCH" "$REPO_URL" "$INSTALL_DIR" --quiet
success "Cloned to $INSTALL_DIR"

# Create virtual environment
info "Creating virtual environment..."
python3 -m venv "$INSTALL_DIR/venv"
success "Virtual environment created"

# Install rostr
info "Installing rostr..."
source "$INSTALL_DIR/venv/bin/activate"
pip install -q -e "$INSTALL_DIR"
success "rostr installed"

# Determine shell config file
SHELL_NAME=$(basename "$SHELL")
case "$SHELL_NAME" in
    zsh)  SHELL_RC="$HOME/.zshrc" ;;
    bash) SHELL_RC="$HOME/.bashrc" ;;
    *)    SHELL_RC="$HOME/.profile" ;;
esac

# Add to PATH
PATH_LINE='export PATH="$HOME/.rostr/venv/bin:$PATH"'
if ! grep -q '.rostr/venv/bin' "$SHELL_RC" 2>/dev/null; then
    info "Adding rostr to PATH in $SHELL_RC..."
    echo "" >> "$SHELL_RC"
    echo "# rostr" >> "$SHELL_RC"
    echo "$PATH_LINE" >> "$SHELL_RC"
    success "Added to PATH"
else
    success "Already in PATH"
fi

# Export for current session
export PATH="$HOME/.rostr/venv/bin:$PATH"

echo ""
echo -e "${GREEN}╭─────────────────────────────────────╮${NC}"
echo -e "${GREEN}│     Installation complete! 🎉       │${NC}"
echo -e "${GREEN}╰─────────────────────────────────────╯${NC}"
echo ""
echo -e "To get started, run:"
echo ""
echo -e "  ${CYAN}source $SHELL_RC${NC}    # reload shell"
echo -e "  ${CYAN}rostr init${NC}          # initialize rostr"
echo ""
echo -e "Or start a new terminal session and run: ${CYAN}rostr init${NC}"
echo ""
