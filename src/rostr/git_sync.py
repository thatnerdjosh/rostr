"""Git auto-sync for rostr.

Automatically commits and pushes inventory changes when servers are added,
removed, purged, or moved via the rostr CLI.
"""
import os
import subprocess
from pathlib import Path


def get_repo_dir() -> Path:
    """Get the rostr repository directory."""
    env_home = os.environ.get("ROSTR_HOME")
    if env_home:
        return Path(env_home).expanduser()
    return Path.home() / ".rostr"


def is_git_repo() -> bool:
    """Check if the rostr directory is a git repo."""
    repo_dir = get_repo_dir()
    return (repo_dir / ".git").exists()


def git_sync(operation: str, hostname: str, group: str = None,
             old_group: str = None) -> tuple[bool, str]:
    """
    Add, commit, and push inventory changes.

    Args:
        operation: One of 'add', 'remove', 'purge', 'move', 'import'
        hostname: Server hostname (or count for import)
        group: Target group (for add, remove, purge, move)
        old_group: Source group (for move operation)

    Returns:
        Tuple of (success, error_message)
    """
    repo_dir = get_repo_dir()

    if not is_git_repo():
        return False, "Not a git repository"

    # Build commit message based on operation
    if operation == "add":
        message = f"rostr: add {hostname} to {group}"
    elif operation == "remove":
        message = f"rostr: remove {hostname} (mark inactive)"
    elif operation == "purge":
        message = f"rostr: purge {hostname} (permanent delete)"
    elif operation == "move":
        message = f"rostr: move {hostname} from {old_group} to {group}"
    elif operation == "import":
        message = f"rostr: import {hostname} servers"
    else:
        message = f"rostr: {operation} {hostname}"

    try:
        # Stage all changes in inventory
        result = subprocess.run(
            ["git", "add", "-A"],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode != 0:
            return False, f"git add failed: {result.stderr.strip()}"

        # Check if there are changes to commit
        result = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=repo_dir,
            capture_output=True,
            timeout=30
        )
        if result.returncode == 0:
            # No changes staged
            return True, ""

        # Commit
        result = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode != 0:
            return False, f"git commit failed: {result.stderr.strip()}"

        # Push
        result = subprocess.run(
            ["git", "push"],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=60
        )
        if result.returncode != 0:
            return False, f"git push failed: {result.stderr.strip()}"

        return True, ""

    except subprocess.TimeoutExpired:
        return False, "Git operation timed out"
    except Exception as e:
        return False, str(e)
