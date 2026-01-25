# Installation

## Requirements

- Python 3.12 or higher
- Linux or macOS (Unix-only, Windows is not supported)
- Git (for installation and updates)

## Installation Methods

### Method 1: pipx (Recommended)

[pipx](https://pypa.github.io/pipx/) installs rostr in an isolated environment.

```bash
# Install pipx if you don't have it
python -m pip install --user pipx
python -m pipx ensurepath

# Install rostr
pipx install git+https://github.com/wnstify/rostr.git

# Verify installation
rostr --version
```

### Method 2: Git Clone

Clone the repository and install in a virtual environment.

```bash
# Clone to ~/.rostr (recommended location)
git clone https://github.com/wnstify/rostr.git ~/.rostr
cd ~/.rostr

# Create and activate virtual environment
python -m venv venv
source venv/bin/activate

# Install rostr
pip install -e .

# Add to PATH (add to ~/.bashrc or ~/.zshrc)
export PATH="$HOME/.rostr/venv/bin:$PATH"

# Verify installation
rostr --version
```

### Method 3: Manual Installation

```bash
# Clone anywhere
git clone https://github.com/wnstify/rostr.git ~/src/rostr
cd ~/src/rostr

# Install with pip
pip install -e .

# Set custom home directory
export ROSTR_HOME=~/.rostr

# Initialize
rostr init
```

## Optional Dependencies

rostr has optional features that require additional packages:

### API Support (for cloud-init registration)

```bash
# With pipx
pipx install 'rostr[api] @ git+https://github.com/wnstify/rostr.git'

# With pip
pip install -e ".[api]"
```

### Development (for running tests)

```bash
pip install -e ".[dev]"
```

### All optional dependencies

```bash
pip install -e ".[all]"
```

## Initial Setup

After installation, run the setup wizard:

```bash
rostr init
```

This creates:
- `~/.rostr/config.yaml` - Configuration file
- `~/.rostr/inventory/` - Server inventory
- `~/.rostr/generated/` - Generated configs
- `~/.rostr/backups/` - Backup directory
- `~/.rostr/logs/` - Log files

## SSH Config Integration

Add rostr's generated SSH config to your SSH configuration:

```bash
# Add include directive
echo "Include ~/.rostr/generated/ssh_config" >> ~/.ssh/config

# Regenerate configs
rostr sync
```

Now you can SSH to any server in your inventory:

```bash
ssh web-prod-01
```

## Shell Completions

### Bash

```bash
# Add to ~/.bashrc
source ~/.rostr/completions/rostr.bash
```

### Zsh

```bash
# Add to ~/.zshrc
source ~/.rostr/completions/rostr.zsh
```

## Updating

### If installed via pipx

```bash
pipx upgrade rostr
```

### If installed via git clone

```bash
rostr update
# or manually:
cd ~/.rostr && git pull && pip install -e .
```

## Verifying Installation

```bash
# Check version
rostr --version

# Run diagnostics
rostr doctor

# List example servers
rostr list
```

## Uninstalling

### If installed via pipx

```bash
pipx uninstall rostr
```

### If installed via git clone

```bash
rm -rf ~/.rostr
# Remove from PATH in ~/.bashrc or ~/.zshrc
```

## Troubleshooting

### "command not found: rostr"

Ensure the installation directory is in your PATH:

```bash
# For pipx
python -m pipx ensurepath

# For git clone
export PATH="$HOME/.rostr/venv/bin:$PATH"
```

### Python version error

rostr requires Python 3.12+. Check your version:

```bash
python --version
```

If you have multiple Python versions, use:

```bash
python3.12 -m venv venv
```

### Permission denied

Ensure directories are writable:

```bash
chmod 755 ~/.rostr
rostr doctor
```
