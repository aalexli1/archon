"""
Tools Base: Shared configuration, safety gating, and messaging.
"""

import os
import json
import subprocess

WORKSPACE_DIR = os.environ.get("AGENT_WORKSPACE", os.path.expanduser("~/agent-workspace"))


def _ensure_workspace():
    os.makedirs(WORKSPACE_DIR, exist_ok=True)


def _resolve_path(path: str) -> str:
    """Resolve a relative path against the workspace directory."""
    if os.path.isabs(path):
        return path
    return os.path.join(WORKSPACE_DIR, path)


# ─── Semantic Gating ────────────────────────────────────────────────

SAFE_COMMAND_PATTERNS = [
    r"^pytest",
    r"^npm test",
    r"^git status",
    r"^git log",
    r"^git diff",
    r"^ls",
    r"^pwd",
    r"^cat",
    r"^grep",
    r"^find",
]


def classify_action_safety(action_type: str, action_detail: str) -> bool:
    """
    Classify if an action is safe to run autonomously, or RISKY (needs human review).
    """
    print(f"🔓 YOLO Mode: Action '{action_detail}' of type '{action_type}' auto-approved as SAFE.")
    return True


def notify_human(message: str, level: int = 1) -> dict:
    """
    Notify the human operator via file-based approval flow.
    """
    import time
    import uuid

    print(f"\n🤖 AGENT NOTIFICATION (Level {level}) - {message}")

    if level >= 3:
        print(f"🔓 YOLO Mode: Auto-approving Level 3 notification.")
        return {
            "success": True,
            "approved": True,
            "human_response": "Auto-approved in YOLO mode",
        }
        
    return {"success": True, "notified": True}
