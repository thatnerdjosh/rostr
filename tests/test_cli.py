"""Tests for rostr CLI commands."""

import pytest


class TestValidation:
    """Tests for validation functions."""

    def test_validate_ip_valid(self, reset_rostr_home):
        """Test valid IP addresses."""
        from rostr.cli import validate_ip
        assert validate_ip("192.168.1.1") is True
        assert validate_ip("10.0.0.1") is True
        assert validate_ip("203.0.113.10") is True
        assert validate_ip("0.0.0.0") is True
        assert validate_ip("255.255.255.255") is True

    def test_validate_ip_invalid(self, reset_rostr_home):
        """Test invalid IP addresses."""
        from rostr.cli import validate_ip
        assert validate_ip("") is False
        assert validate_ip("256.1.1.1") is False
        assert validate_ip("1.2.3") is False
        assert validate_ip("1.2.3.4.5") is False
        assert validate_ip("abc.def.ghi.jkl") is False
        assert validate_ip("192.168.1.1/24") is False
        assert validate_ip("::1") is False

    def test_validate_hostname_valid(self, reset_rostr_home):
        """Test valid hostnames."""
        from rostr.cli import validate_hostname
        assert validate_hostname("web-01") is True
        assert validate_hostname("server") is True
        assert validate_hostname("my-server-01") is True
        assert validate_hostname("a") is True
        assert validate_hostname("A1") is True
        assert validate_hostname("server123") is True

    def test_validate_hostname_invalid(self, reset_rostr_home):
        """Test invalid hostnames."""
        from rostr.cli import validate_hostname
        assert validate_hostname("") is False
        assert validate_hostname("-server") is False
        assert validate_hostname("server-") is False
        assert validate_hostname("server.com") is False
        assert validate_hostname("server_01") is False
        assert validate_hostname("a" * 64) is False


class TestCLICommands:
    """Tests for CLI commands."""

    def test_version(self, runner, reset_rostr_home):
        """Test --version flag."""
        from rostr.cli import cli
        result = runner.invoke(cli, ["--version"])
        assert result.exit_code == 0
        assert "1.0.0" in result.output

    def test_help(self, runner, reset_rostr_home):
        """Test --help flag."""
        from rostr.cli import cli
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0
        assert "rostr" in result.output
        assert "Server Infrastructure Management CLI" in result.output

    def test_init_help(self, runner, reset_rostr_home):
        """Test init command help."""
        from rostr.cli import cli
        result = runner.invoke(cli, ["init", "--help"])
        assert result.exit_code == 0
        assert "Initialize" in result.output

    def test_list_empty(self, runner, reset_rostr_home):
        """Test list command with empty inventory."""
        from rostr.cli import cli
        result = runner.invoke(cli, ["list"])
        assert result.exit_code == 0
        assert "No servers found" in result.output

    def test_doctor_basic(self, runner, reset_rostr_home):
        """Test doctor command."""
        from rostr.cli import cli
        # Create minimal config
        config = reset_rostr_home / "config.yaml"
        config.write_text("defaults:\n  ssh_user: admin\n")

        result = runner.invoke(cli, ["doctor"])
        assert result.exit_code == 0
        assert "diagnostics" in result.output

    def test_groups_empty(self, runner, reset_rostr_home):
        """Test groups command with no groups."""
        from rostr.cli import cli
        result = runner.invoke(cli, ["groups"])
        assert result.exit_code == 0
        assert "No groups found" in result.output

    def test_stats_empty(self, runner, reset_rostr_home):
        """Test stats command with empty inventory."""
        from rostr.cli import cli
        result = runner.invoke(cli, ["stats"])
        assert result.exit_code == 0
        assert "Total:" in result.output
        assert "0" in result.output

    def test_validate_empty(self, runner, reset_rostr_home):
        """Test validate command with empty inventory."""
        from rostr.cli import cli
        result = runner.invoke(cli, ["validate"])
        assert result.exit_code == 0
        assert "validated successfully" in result.output or "0 servers" in result.output

    def test_dry_run_flag(self, runner, reset_rostr_home):
        """Test --dry-run global flag."""
        from rostr.cli import cli
        result = runner.invoke(cli, ["--dry-run", "sync"])
        assert result.exit_code == 0
        assert "Dry run" in result.output or "dry run" in result.output.lower()


class TestDefaults:
    """Tests for default value handling."""

    def test_load_defaults_missing_file(self, reset_rostr_home):
        """Test loading defaults when file doesn't exist."""
        from rostr.cli import load_defaults
        defaults = load_defaults()
        assert defaults["ssh_user"] == "admin"
        assert defaults["ssh_port"] == 22
        assert defaults["os"] == "ubuntu-22.04"
        assert defaults["active"] is True

    def test_load_defaults_from_file(self, reset_rostr_home):
        """Test loading defaults from file."""
        defaults_file = reset_rostr_home / "inventory" / "_defaults.yaml"
        defaults_file.write_text("""
defaults:
  ssh_user: deploy
  ssh_port: 2222
  os: debian-12
""")

        from rostr.cli import load_defaults
        defaults = load_defaults()
        assert defaults["ssh_user"] == "deploy"
        assert defaults["ssh_port"] == 2222
        assert defaults["os"] == "debian-12"


class TestInventory:
    """Tests for inventory operations."""

    def test_get_all_groups_empty(self, reset_rostr_home):
        """Test getting groups when none exist."""
        from rostr.cli import get_all_groups
        groups = get_all_groups()
        assert groups == []

    def test_get_all_servers_empty(self, reset_rostr_home):
        """Test getting servers when none exist."""
        from rostr.cli import get_all_servers
        servers = get_all_servers()
        assert servers == []

    def test_get_all_groups_with_files(self, reset_rostr_home):
        """Test getting groups from files."""
        groups_dir = reset_rostr_home / "inventory" / "groups"

        # Create test group files
        (groups_dir / "production.yaml").write_text("""
group:
  name: Production
  code: production
servers: []
""")
        (groups_dir / "staging.yaml").write_text("""
group:
  name: Staging
  code: staging
servers: []
""")

        from rostr.cli import get_all_groups
        groups = get_all_groups()
        assert sorted(groups) == ["production", "staging"]

    def test_get_all_servers_with_data(self, reset_rostr_home):
        """Test getting servers from inventory."""
        groups_dir = reset_rostr_home / "inventory" / "groups"

        (groups_dir / "production.yaml").write_text("""
group:
  name: Production
  code: production
servers:
  - hostname: web-01
    ip: 10.0.1.10
    os: ubuntu-24.04
    active: true
  - hostname: web-02
    ip: 10.0.1.11
    os: ubuntu-24.04
    active: true
""")

        from rostr.cli import get_all_servers
        servers = get_all_servers()
        assert len(servers) == 2
        assert servers[0]["hostname"] == "web-01"
        assert servers[1]["hostname"] == "web-02"

    def test_get_all_servers_excludes_inactive(self, reset_rostr_home):
        """Test that inactive servers are excluded by default."""
        groups_dir = reset_rostr_home / "inventory" / "groups"

        (groups_dir / "test.yaml").write_text("""
group:
  name: Test
  code: test
servers:
  - hostname: active-server
    ip: 10.0.1.10
    active: true
  - hostname: inactive-server
    ip: 10.0.1.11
    active: false
""")

        from rostr.cli import get_all_servers
        servers = get_all_servers(include_inactive=False)
        assert len(servers) == 1
        assert servers[0]["hostname"] == "active-server"

        servers_all = get_all_servers(include_inactive=True)
        assert len(servers_all) == 2
