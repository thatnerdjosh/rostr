"""Tests for inventory management."""

import pytest
import yaml


class TestGroupOperations:
    """Tests for group file operations."""

    def test_load_group_missing(self, reset_rostr_home):
        """Test loading a non-existent group."""
        from rostr.cli import load_group
        group_file = reset_rostr_home / "inventory" / "groups" / "missing.yaml"
        result = load_group(group_file)
        assert result == {}

    def test_load_group_existing(self, reset_rostr_home):
        """Test loading an existing group."""
        from rostr.cli import load_group
        group_file = reset_rostr_home / "inventory" / "groups" / "test.yaml"
        group_file.write_text("""
group:
  name: Test
  code: test
servers:
  - hostname: server-01
    ip: 10.0.1.10
""")

        result = load_group(group_file)
        assert result["group"]["name"] == "Test"
        assert len(result["servers"]) == 1

    def test_save_group(self, reset_rostr_home):
        """Test saving a group file."""
        from rostr.cli import save_group
        group_file = reset_rostr_home / "inventory" / "groups" / "new.yaml"

        data = {
            "group": {
                "name": "New Group",
                "code": "new"
            },
            "servers": [
                {"hostname": "server-01", "ip": "10.0.1.10"}
            ]
        }

        save_group(group_file, data)

        assert group_file.exists()
        loaded = yaml.safe_load(group_file.read_text())
        assert loaded["group"]["name"] == "New Group"


class TestDuplicateChecks:
    """Tests for duplicate detection."""

    def test_check_duplicate_hostname_not_found(self, reset_rostr_home):
        """Test that non-existent hostname returns False."""
        from rostr.cli import check_duplicate_hostname
        result = check_duplicate_hostname("nonexistent")
        assert result is False

    def test_check_duplicate_hostname_found(self, reset_rostr_home):
        """Test that existing hostname is detected."""
        groups_dir = reset_rostr_home / "inventory" / "groups"
        (groups_dir / "test.yaml").write_text("""
group:
  name: Test
  code: test
servers:
  - hostname: existing-server
    ip: 10.0.1.10
    active: true
""")

        from rostr.cli import check_duplicate_hostname
        result = check_duplicate_hostname("existing-server")
        assert result is True

    def test_check_duplicate_ip_not_found(self, reset_rostr_home):
        """Test that non-existent IP returns None."""
        from rostr.cli import check_duplicate_ip
        result = check_duplicate_ip("192.168.1.1")
        assert result is None

    def test_check_duplicate_ip_found(self, reset_rostr_home):
        """Test that existing IP returns the hostname."""
        groups_dir = reset_rostr_home / "inventory" / "groups"
        (groups_dir / "test.yaml").write_text("""
group:
  name: Test
  code: test
servers:
  - hostname: server-with-ip
    ip: 10.0.1.50
    active: true
""")

        from rostr.cli import check_duplicate_ip
        result = check_duplicate_ip("10.0.1.50")
        assert result == "server-with-ip"

    def test_check_duplicate_ip_excludes_hostname(self, reset_rostr_home):
        """Test that excluded hostname is not considered duplicate."""
        groups_dir = reset_rostr_home / "inventory" / "groups"
        (groups_dir / "test.yaml").write_text("""
group:
  name: Test
  code: test
servers:
  - hostname: server-01
    ip: 10.0.1.50
    active: true
""")

        from rostr.cli import check_duplicate_ip
        # Same IP but excluded hostname - should return None
        result = check_duplicate_ip("10.0.1.50", exclude_hostname="server-01")
        assert result is None


class TestServerSearch:
    """Tests for server search."""

    def test_find_server_not_found(self, reset_rostr_home):
        """Test finding a non-existent server."""
        from rostr.cli import find_server
        result = find_server("nonexistent")
        assert result is None

    def test_find_server_found(self, reset_rostr_home):
        """Test finding an existing server."""
        groups_dir = reset_rostr_home / "inventory" / "groups"
        (groups_dir / "test.yaml").write_text("""
group:
  name: Test
  code: test
servers:
  - hostname: target-server
    ip: 10.0.1.100
    os: ubuntu-24.04
    active: true
""")

        from rostr.cli import find_server
        result = find_server("target-server")
        assert result is not None
        assert result["hostname"] == "target-server"
        assert result["ip"] == "10.0.1.100"

    def test_find_server_inactive_excluded(self, reset_rostr_home):
        """Test that inactive servers are excluded by default."""
        groups_dir = reset_rostr_home / "inventory" / "groups"
        (groups_dir / "test.yaml").write_text("""
group:
  name: Test
  code: test
servers:
  - hostname: inactive-server
    ip: 10.0.1.100
    active: false
""")

        from rostr.cli import find_server
        result = find_server("inactive-server", include_inactive=False)
        assert result is None

        result = find_server("inactive-server", include_inactive=True)
        assert result is not None


class TestConfigGeneration:
    """Tests for config file generation."""

    def test_generate_ssh_config_empty(self, reset_rostr_home):
        """Test SSH config generation with no servers."""
        from rostr.cli import generate_ssh_config
        count = generate_ssh_config()
        assert count == 0

        ssh_config = reset_rostr_home / "generated" / "ssh_config"
        assert ssh_config.exists()
        content = ssh_config.read_text()
        assert "Auto-generated by rostr" in content
        assert "Total hosts: 0" in content

    def test_generate_ssh_config_with_servers(self, reset_rostr_home):
        """Test SSH config generation with servers."""
        groups_dir = reset_rostr_home / "inventory" / "groups"
        (groups_dir / "prod.yaml").write_text("""
group:
  name: Production
  code: prod
servers:
  - hostname: web-01
    ip: 10.0.1.10
    ssh_user: admin
    ssh_port: 22
    active: true
  - hostname: web-02
    ip: 10.0.1.11
    ssh_user: deploy
    ssh_port: 2222
    active: true
""")

        from rostr.cli import generate_ssh_config
        count = generate_ssh_config()
        assert count == 2

        ssh_config = reset_rostr_home / "generated" / "ssh_config"
        content = ssh_config.read_text()

        assert "Host web-01" in content
        assert "HostName 10.0.1.10" in content
        assert "User admin" in content

        assert "Host web-02" in content
        assert "HostName 10.0.1.11" in content
        assert "User deploy" in content
        assert "Port 2222" in content

    def test_generate_ssh_config_dry_run(self, reset_rostr_home):
        """Test SSH config generation in dry-run mode."""
        groups_dir = reset_rostr_home / "inventory" / "groups"
        (groups_dir / "test.yaml").write_text("""
group:
  name: Test
  code: test
servers:
  - hostname: server-01
    ip: 10.0.1.10
    active: true
""")

        # Remove ssh_config if it exists
        ssh_config = reset_rostr_home / "generated" / "ssh_config"
        if ssh_config.exists():
            ssh_config.unlink()

        from rostr.cli import generate_ssh_config
        count = generate_ssh_config(dry_run=True)
        assert count == 1
        assert not ssh_config.exists()

    def test_generate_ansible_inventory_empty(self, reset_rostr_home):
        """Test Ansible inventory generation with no servers."""
        from rostr.cli import generate_ansible_inventory
        count = generate_ansible_inventory()
        assert count == 0

        inventory = reset_rostr_home / "generated" / "ansible-inventory.yaml"
        assert inventory.exists()

    def test_generate_ansible_inventory_with_servers(self, reset_rostr_home):
        """Test Ansible inventory generation with servers."""
        groups_dir = reset_rostr_home / "inventory" / "groups"
        (groups_dir / "prod.yaml").write_text("""
group:
  name: Production
  code: prod
servers:
  - hostname: web-01
    ip: 10.0.1.10
    os: ubuntu-24.04
    tags:
      - webserver
      - docker
    notes: Primary web
    active: true
""")

        from rostr.cli import generate_ansible_inventory
        count = generate_ansible_inventory()
        assert count == 1

        inventory_file = reset_rostr_home / "generated" / "ansible-inventory.yaml"
        inventory = yaml.safe_load(inventory_file.read_text())

        assert "all" in inventory
        assert "children" in inventory["all"]
        assert "prod" in inventory["all"]["children"]
        assert "web-01" in inventory["all"]["children"]["prod"]["hosts"]

        # Check tag groups
        assert "tag_webserver" in inventory["all"]["children"]
        assert "tag_docker" in inventory["all"]["children"]

        # Check OS groups
        assert "os_ubuntu_24_04" in inventory["all"]["children"]
