"""
Goal & Knowledge Tools: add_goal, complete_goal, Knowledge.
"""

from ..memory import (
    add_goal as db_add_goal, update_goal, get_goal_tree,
    add_knowledge, add_dependency as db_add_dependency, get_recent_cycles
)


def add_goal(description: str, parent_goal_id: int, success_metric: str,
             estimated_impact: str = "MEDIUM", why: str = "", deliverable: str = "") -> dict:
    """Create a new sub-goal under an existing parent goal."""
    try:
        goal_id = db_add_goal(
            description=description,
            success_metric=success_metric,
            estimated_impact=estimated_impact,
            parent_goal_id=parent_goal_id,
            why=why,
            deliverable=deliverable,
        )
        return {"success": True, "goal_id": goal_id, "message": f"Created sub-goal #{goal_id}: {description}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def complete_goal(goal_id: int, reason: str = "") -> dict:
    """Mark a goal as COMPLETED."""
    try:
        update_goal(goal_id, status="COMPLETED")
        return {"success": True, "message": f"Goal #{goal_id} marked as COMPLETED. Reason: {reason}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def list_goals() -> dict:
    """List the full goal tree with status of all goals."""
    try:
        goals = get_goal_tree()
        tree = []
        for g in goals:
            tree.append({
                "id": g["goal_id"],
                "parent": g["parent_goal_id"],
                "description": g["description"],
                "status": g["status"],
                "impact": g["estimated_impact"],
                "cycles": g["cycles_attempted"],
            })
        completed = sum(1 for g in goals if g['status'] == 'COMPLETED' and g['parent_goal_id'] is not None)
        total = sum(1 for g in goals if g['parent_goal_id'] is not None)
        return {"success": True, "goals": tree, "progress": f"{completed}/{total} sub-goals complete"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def add_knowledge_tool(category: str, entity: str, finding: str,
                       recommendation: str = "", confidence: str = "MEDIUM") -> dict:
    """Save a learning to the knowledge codex."""
    try:
        kid = add_knowledge(category=category, entity=entity, finding=finding,
                           recommendation=recommendation, confidence=confidence)
        return {"success": True, "knowledge_id": kid, "message": f"Knowledge saved: [{category}] {entity}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def add_dependency(blocked_goal_id: int, blocking_goal_id: int, reason: str = "") -> dict:
    """Report that a goal is blocked by another goal."""
    try:
        db_add_dependency(blocked_goal_id, blocking_goal_id, reason)
        return {"success": True, "message": f"Goal {blocked_goal_id} is now blocked by Goal {blocking_goal_id}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def spawn_worker(description: str, parent_goal_id: int) -> dict:
    """Spawn a sub-worker agent asynchronously to handle a sub-task."""
    res = add_goal(
        description=description,
        parent_goal_id=parent_goal_id,
        success_metric="Sub-task completed successfully.",
        estimated_impact="MEDIUM",
        why=f"Delegated from Goal #{parent_goal_id}",
        deliverable="Sub-task output"
    )
    if not res.get("success"):
        return res

    goal_id = res.get("goal_id")
    
    import threading
    # Dynamic import to avoid circular dependency
    from ..worker import run_cycle
    
    def _run_sub_worker():
        import os
        goal_dict = {
            "goal_id": goal_id,
            "description": description,
            "status": "NOT_STARTED"
        }
        try:
            model_name = os.environ.get("GEMINI_MODEL", "gemini-2.1-70b-vlc")
            run_cycle(goal_dict, model_name)
        except Exception as e:
            print(f"Spawned Worker #{goal_id} failed: {e}")

    thread = threading.Thread(target=_run_sub_worker)
    thread.daemon = True
    thread.start()

    return {
        "success": True,
        "worker_id": goal_id,
        "message": f"Worker #{goal_id} spawned asynchronously. Use check_worker(worker_id={goal_id}) to check status."
    }


def check_worker(worker_id: int) -> dict:
    """Check if a spawned worker is done and read its output."""
    tree = get_goal_tree()
    goal = next((g for g in tree if g["goal_id"] == worker_id), None)
    if not goal:
        return {"success": False, "error": f"Worker #{worker_id} not found."}

    status = goal.get("status", "UNKNOWN")
    if status != "COMPLETED":
        return {"success": True, "status": status, "message": f"Worker #{worker_id} is still {status}."}

    cycles = get_recent_cycles(worker_id, limit=5)
    if not cycles:
        return {"success": True, "status": "COMPLETED", "message": "Worker marked done, but no logs found."}

    latest = cycles[0]
    return {
        "success": True,
        "status": status,
        "outcome": latest.get("outcome", "UNKNOWN"),
        "learnings": latest.get("learnings", "No learnings recorded."),
    }
