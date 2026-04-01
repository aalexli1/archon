"""
Tools Package: Unified loader for all agent tools.
Replaces the old monolithic tools.py.
"""

import os
from .base import WORKSPACE_DIR, notify_human
from .file_ops import read_file, read_dir, write_file, patch_file, search_files
from .system import run_command, start_process, stop_process, install_package
from .git_tools import git_commit, git_push, git_diff, git_checkout, git_pull, git_merge, git_list_branches
from .goals import add_goal, complete_goal, list_goals, add_knowledge_tool, add_dependency, spawn_worker, check_worker
from .skills import save_skill, list_skills, read_skill, run_skill
from .visual import screenshot, visual_verify

TOOL_FUNCTIONS = {
    "read_file": read_file,
    "read_dir": read_dir,
    "write_file": write_file,
    "run_command": run_command,
    "git_commit": git_commit,
    "git_push": git_push,
    "git_diff": git_diff,
    "git_checkout": git_checkout,
    "git_pull": git_pull,
    "git_merge": git_merge,
    "git_list_branches": git_list_branches,
    "notify_human": notify_human,
    "add_dependency": add_dependency,
    "add_goal": add_goal,
    "complete_goal": complete_goal,
    "list_goals": list_goals,
    "add_knowledge": add_knowledge_tool,
    "save_skill": save_skill,
    "list_skills": list_skills,
    "read_skill": read_skill,
    "run_skill": run_skill,
    "install_package": install_package,
    "search_files": search_files,
    "patch_file": patch_file,
    "start_process": start_process,
    "stop_process": stop_process,
    "screenshot": screenshot,
    "visual_verify": visual_verify,
    "spawn_worker": spawn_worker,
    "check_worker": check_worker,
}

TOOL_LEVELS = {
    "read_file": 0, "read_dir": 0, "search_files": 0,
    "write_file": 1, "patch_file": 1,
    "run_command": 1, "start_process": 1, "stop_process": 1, "install_package": 1,
    "git_commit": 2, "git_push": 2, "git_checkout": 1, "git_pull": 1, "git_merge": 1, "git_diff": 0, "git_list_branches": 0,
    "add_goal": 0, "complete_goal": 0, "list_goals": 0, "add_knowledge": 0, "add_dependency": 0,
    "save_skill": 1, "list_skills": 0, "read_skill": 0, "run_skill": 1,
    "screenshot": 0, "visual_verify": 0,
    "notify_human": 0,
    "spawn_worker": 1, "check_worker": 0,
}


def execute_tool(name: str, args: dict) -> dict:
    if name not in TOOL_FUNCTIONS:
        return {"success": False, "error": f"Unknown tool: {name}"}
    try:
        return TOOL_FUNCTIONS[name](**args)
    except Exception as e:
        return {"success": False, "error": str(e)}


FUNCTION_DECLARATIONS = [
    {
        "name": "read_file",
        "description": "Read the contents of a file in the workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path relative to workspace root"}
            },
            "required": ["path"]
        }
    },
    {
        "name": "read_dir",
        "description": "List contents of a directory in the workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory path relative to workspace root. Defaults to root."}
            }
        }
    },
    {
        "name": "write_file",
        "description": "Write content to a file. Creates parent directories if needed.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path relative to workspace root"},
                "content": {"type": "string", "description": "The full content to write to the file"}
            },
            "required": ["path", "content"]
        }
    },
    {
        "name": "run_command",
        "description": "Run a shell command in the workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The shell command to run"},
                "timeout": {"type": "integer", "description": "Timeout in seconds (default 60)"}
            },
            "required": ["command"]
        }
    },
    {
        "name": "git_commit",
        "description": "Stage all changes and create a git commit.",
        "parameters": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "The commit message"}
            },
            "required": ["message"]
        }
    },
    {
        "name": "git_push",
        "description": "Push committed changes to the remote.",
        "parameters": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "git_diff",
        "description": "Run a git diff on the workspace to see uncommitted changes.",
        "parameters": {
            "type": "object",
            "properties": {
                "cached": {"type": "boolean", "description": "View staged changes?"}
            }
        }
    },
    {
        "name": "git_checkout",
        "description": "Switch to a branch or create it.",
        "parameters": {
            "type": "object",
            "properties": {
                "branch_name": {"type": "string", "description": "Branch name to switch to"},
                "create_new": {"type": "boolean", "description": "Create if it doesn't exist?"}
            },
            "required": ["branch_name"]
        }
    },
    {
        "name": "git_pull",
        "description": "Pull updates from remote.",
        "parameters": {
            "type": "object",
            "properties": {
                "branch_name": {"type": "string", "description": "Branch to pull. Default: current branch."}
            }
        }
    },
    {
        "name": "git_merge",
        "description": "Merge another branch into current.",
        "parameters": {
            "type": "object",
            "properties": {
                "branch_name": {"type": "string", "description": "Branch to merge in"}
            },
            "required": ["branch_name"]
        }
    },
    {
        "name": "git_list_branches",
        "description": "List local and remote branches.",
        "parameters": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "notify_human",
        "description": "Send a notification to the human operator.",
        "parameters": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "The message to send"},
                "level": {"type": "integer", "description": "Level: 0=info, 1=soft, 2=prod, 3=blocks"}
            },
            "required": ["message"]
        }
    },
    {
        "name": "add_dependency",
        "description": "Report that your current goal is blocked by another goal.",
        "parameters": {
            "type": "object",
            "properties": {
                "blocked_goal_id": {"type": "integer", "description": "The ID of the goal that is blocked"},
                "blocking_goal_id": {"type": "integer", "description": "The ID of the goal that is blocking you"},
                "reason": {"type": "string", "description": "Why you are blocked"}
            },
            "required": ["blocked_goal_id", "blocking_goal_id"]
        }
    },
    {
        "name": "add_goal",
        "description": "Create a new sub-goal under an existing parent goal.",
        "parameters": {
            "type": "object",
            "properties": {
                "description": {"type": "string", "description": "Description of the sub-goal"},
                "parent_goal_id": {"type": "integer", "description": "ID of the parent goal"},
                "success_metric": {"type": "string", "description": "How to measure success"},
                "estimated_impact": {"type": "string", "description": "HIGH, MEDIUM, or LOW"},
                "why": {"type": "string", "description": "Why it matters"},
                "deliverable": {"type": "string", "description": "Concrete output"}
            },
            "required": ["description", "parent_goal_id", "success_metric"]
        }
    },
    {
        "name": "complete_goal",
        "description": "Mark a goal as COMPLETED.",
        "parameters": {
            "type": "object",
            "properties": {
                "goal_id": {"type": "integer", "description": "ID of the goal to mark complete"},
                "reason": {"type": "string", "description": "Explanation"}
            },
            "required": ["goal_id"]
        }
    },
    {
        "name": "list_goals",
        "description": "View the goal tree.",
        "parameters": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "add_knowledge",
        "description": "Save a learning to the knowledge codex.",
        "parameters": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "CODEBASE, USER_BEHAVIOR, etc."},
                "entity": {"type": "string", "description": "What this is about"},
                "finding": {"type": "string", "description": "The insight"},
                "recommendation": {"type": "string", "description": "Suggested action"},
                "confidence": {"type": "string", "description": "HIGH, MEDIUM, or LOW"}
            },
            "required": ["category", "entity", "finding"]
        }
    },
    {
        "name": "save_skill",
        "description": "Save a skill as a SKILL.md playbook.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Short name"},
                "description": {"type": "string", "description": "What it does"},
                "instructions": {"type": "string", "description": "Markdown instructions"},
                "script": {"type": "string", "description": "Optional script code"},
                "language": {"type": "string", "description": "bash or python"}
            },
            "required": ["name", "description", "instructions"]
        }
    },
    {
        "name": "list_skills",
        "description": "List available skills.",
        "parameters": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "read_skill",
        "description": "Read full SKILL.md content.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Name of skill"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "run_skill",
        "description": "Execute a saved skill's script.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Name of skill"},
                "args": {"type": "string", "description": "Arguments to pass"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "install_package",
        "description": "Install a pip or npm package.",
        "parameters": {
            "type": "object",
            "properties": {
                "package": {"type": "string", "description": "Package name"},
                "manager": {"type": "string", "description": "pip or npm"}
            },
            "required": ["package"]
        }
    },
    {
        "name": "search_files",
        "description": "Search for a text pattern using grep.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Text pattern"},
                "file_pattern": {"type": "string", "description": "Glob pattern (e.g. *.py)"},
                "max_results": {"type": "integer", "description": "Max results"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "patch_file",
        "description": "Surgically edit a file.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path"},
                "search": {"type": "string", "description": "Exact text to find"},
                "replace": {"type": "string", "description": "Replacement text"}
            },
            "required": ["path", "search", "replace"]
        }
    },
    {
        "name": "start_process",
        "description": "Start a background process.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Command to run"},
                "name": {"type": "string", "description": "Name to identify it"}
            },
            "required": ["command", "name"]
        }
    },
    {
        "name": "stop_process",
        "description": "Stop a background process.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Name of process"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "screenshot",
        "description": "Take a screenshot of a web page.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL to screenshot"},
                "full_page": {"type": "boolean", "description": "Full scrollable page?"},
                "wait_seconds": {"type": "integer", "description": "Wait seconds"}
            },
            "required": ["url"]
        }
    },
    {
        "name": "visual_verify",
        "description": "Take a screenshot and analyze with Gemini Vision.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL to verify"},
                "prompt": {"type": "string", "description": "Custom prompt"},
                "full_page": {"type": "boolean", "description": "Full scrollable page?"},
                "wait_seconds": {"type": "integer", "description": "Wait seconds"}
            },
            "required": ["url"]
        }
    },
    {
        "name": "spawn_worker",
        "description": "Spawn a sub-worker agent asynchronously.",
        "parameters": {
            "type": "object",
            "properties": {
                "description": {"type": "string", "description": "Sub-task description"},
                "parent_goal_id": {"type": "integer", "description": "Parent goal ID"}
            },
            "required": ["description", "parent_goal_id"]
        }
    },
    {
        "name": "check_worker",
        "description": "Check if a spawned worker is done.",
        "parameters": {
            "type": "object",
            "properties": {
                "worker_id": {"type": "integer", "description": "Worker ID"}
            },
            "required": ["worker_id"]
        }
    },
]

from ..mcp_client import get_or_start_client, load_mcp_config

def load_mcp_servers():
    workspace = os.environ.get("AGENT_WORKSPACE", os.path.expanduser("~/agent-workspace"))
    mcp_config_path = os.path.join(workspace, ".agent", "mcp_servers.json")
    
    config = load_mcp_config(mcp_config_path)
    if not config:
        return

    for name, srv_config in config.items():
        client = get_or_start_client(name, srv_config)
        if not client:
            continue
            
        res = client.list_tools()
        if "error" in res:
            continue

        tools_list = res.get("result", {}).get("tools", [])
        for t in tools_list:
            tool_name = f"mcp_{name}_{t['name']}"
            parameters = t.get("inputSchema", {"type": "object", "properties": {}})
            
            def _make_mcp_wrapper(srv_name, t_name):
                def mcp_wrapper(**kwargs):
                    c = get_or_start_client(srv_name, {})
                    if not c:
                        return {"success": False, "error": "Server not running"}
                    return c.call_tool(t_name, kwargs)
                return mcp_wrapper

            TOOL_FUNCTIONS[tool_name] = _make_mcp_wrapper(name, t["name"])
            TOOL_LEVELS[tool_name] = 1
            
            FUNCTION_DECLARATIONS.append({
                "name": tool_name,
                "description": t.get("description", t["name"]),
                "parameters": parameters
            })

load_mcp_servers()
