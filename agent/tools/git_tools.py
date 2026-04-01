"""
Git Operations Tools: commit, push, diff, checkout, pull, merge, list_branches.
"""

import subprocess
from .base import _ensure_workspace, WORKSPACE_DIR


def git_commit(message: str) -> dict:
    """Stage all changes and commit."""
    _ensure_workspace()
    try:
        subprocess.run(["git", "add", "-A"], cwd=WORKSPACE_DIR,
                       capture_output=True, text=True, check=True)
        
        status = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=WORKSPACE_DIR,
                                capture_output=True, text=True)
        files = status.stdout.strip().split("\n") if status.stdout.strip() else []
        
        if len(files) > 5:
            subprocess.run(["git", "reset", "HEAD"], cwd=WORKSPACE_DIR, capture_output=True)
            return {
                "success": False, 
                "error": f"Blast radius exceeded: {len(files)} files staged. Max is 5."
            }

        if not files:
            return {"success": True, "message": "No changes to commit"}

        result = subprocess.run(
            ["git", "commit", "-m", message], cwd=WORKSPACE_DIR,
            capture_output=True, text=True
        )
        return {"success": result.returncode == 0, "stdout": result.stdout, "stderr": result.stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


def git_push() -> dict:
    """Push committed changes to the remote."""
    _ensure_workspace()
    try:
        result = subprocess.run(
            ["git", "push"], cwd=WORKSPACE_DIR,
            capture_output=True, text=True, timeout=30
        )
        return {"success": result.returncode == 0, "stdout": result.stdout, "stderr": result.stderr}
    except Exception as e:
        return {"success": False, "error": str(e)}


def git_diff(cached: bool = False) -> dict:
    """Run a git diff on the workspace."""
    _ensure_workspace()
    try:
        cmd = ["git", "diff"]
        if cached:
            cmd.append("--cached")
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=WORKSPACE_DIR)
        return {"success": True, "diff": res.stdout}
    except Exception as e:
        return {"success": False, "error": f"Git Diff failed: {e}"}


def git_checkout(branch_name: str, create_new: bool = False) -> dict:
    """Switch to a branch or create it."""
    _ensure_workspace()
    try:
        cmd = ["git", "checkout"]
        if create_new:
            cmd.append("-b")
        cmd.append(branch_name)
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=WORKSPACE_DIR)
        return {"success": True, "message": res.stdout or f"Switched to {branch_name}"}
    except Exception as e:
        return {"success": False, "error": f"Git Checkout failed: {e}"}


def git_pull(branch_name: str = None) -> dict:
    """Pull updates from remote repository."""
    _ensure_workspace()
    try:
        cmd = ["git", "pull"]
        if branch_name:
            cmd.extend(["origin", branch_name])
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=WORKSPACE_DIR)
        return {"success": True, "message": res.stdout or f"Pulled updates for {branch_name or 'current branch'}"}
    except Exception as e:
        return {"success": False, "error": f"Git Pull failed: {e}"}


def git_merge(branch_name: str) -> dict:
    """Merge another branch into the current one."""
    _ensure_workspace()
    try:
        cmd = ["git", "merge", branch_name]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=WORKSPACE_DIR)
        return {"success": True, "message": res.stdout or f"Merged {branch_name} into current branch."}
    except Exception as e:
        return {"success": False, "error": f"Git Merge failed: {e}"}


def git_list_branches() -> dict:
    """List local and remote branches."""
    _ensure_workspace()
    try:
        res = subprocess.run(["git", "branch", "-a"], capture_output=True, text=True, check=True, cwd=WORKSPACE_DIR)
        return {"success": True, "branches": res.stdout}
    except Exception as e:
        return {"success": False, "error": f"Listing branches failed: {e}"}
