"""
Scheduler: The always-on daemon that picks goals and spawns workers.

Runs as a persistent process — never exits unless explicitly killed
via SIGTERM, SIGINT, or the /kill command. When idle (no active goals),
it polls the database periodically for new work.

Identifies independent sub-goals and can run them in parallel.
"""

import json
import signal
import time
import threading
import os
from datetime import datetime, timedelta
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

from .memory import (
    get_active_goals, get_goal_tree, update_goal,
    add_interjection, get_pending_interjections,
    get_daily_cycle_count
)
from .worker import run_cycle
from .autodream import run_autodream
from .tools.git_tools import git_checkout
import agent.telegram_bot as tg


# ─── Graceful Shutdown ───────────────────────────────────────────────

_shutdown = threading.Event()


def _handle_signal(signum, frame):
    """Handle SIGTERM/SIGINT for graceful shutdown."""
    sig_name = signal.Signals(signum).name
    print(f"\n🛑 Received {sig_name}. Shutting down gracefully...")
    _shutdown.set()


signal.signal(signal.SIGTERM, _handle_signal)
signal.signal(signal.SIGINT, _handle_signal)


# ─── Goal Independence ───────────────────────────────────────────────

def get_independent_goals(goals: list[dict]) -> list[list[dict]]:
    """
    Given a list of active goals, identify which can run in parallel.

    Two goals are INDEPENDENT if their file_paths don't overlap.
    Returns: list of groups — each group can run in parallel.
    """
    if not goals:
        return []

    # For now: simple approach. Run goals one at a time unless they have
    # explicitly non-overlapping file_paths.
    independent = []
    remaining = list(goals)

    while remaining:
        current = remaining.pop(0)
        current_paths = set(json.loads(current.get("file_paths", "[]")))

        group = [current]

        still_remaining = []
        for other in remaining:
            other_paths = set(json.loads(other.get("file_paths", "[]")))
            # If either has no paths specified, we can't determine independence
            if not current_paths or not other_paths:
                still_remaining.append(other)
            elif current_paths.isdisjoint(other_paths):
                group.append(other)
            else:
                still_remaining.append(other)

        independent.append(group)
        remaining = still_remaining

    return independent


# ─── Daemon Helpers ──────────────────────────────────────────────────

def _seconds_until_midnight() -> int:
    """Calculate seconds remaining until midnight (local time)."""
    now = datetime.now()
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - now).total_seconds())


def _sleep_interruptible(seconds: int):
    """Sleep for `seconds`, but wake up early if _shutdown is set."""
    _shutdown.wait(timeout=seconds)


# ─── Main Daemon Loop ────────────────────────────────────────────────

def run_scheduler(
    model_name: str = "gemini-2.5-flash",
    max_cycles: int = -1,
    max_parallel: int = 1,
    cycle_delay: int = 10,
    idle_poll_interval: int = 60,
):
    """
    Main scheduler daemon loop.

    Runs forever until shutdown signal is received. Picks the highest-priority
    active goals, identifies independent groups, and spawns workers.

    Args:
        model_name: Gemini model to use.
        max_cycles: Max cycles per burst (0 = unlimited within a burst).
        max_parallel: Max parallel workers.
        cycle_delay: Seconds between cycles within an active burst.
        idle_poll_interval: Seconds between polls when no goals are active.
    """
    workspace = os.environ.get("AGENT_WORKSPACE", os.path.expanduser("~/agent-workspace"))
    max_daily = int(os.environ.get("MAX_DAILY_CYCLES", "50"))

    print("=" * 60)
    print("⚡ ARCHON — DAEMON STARTED")
    print(f"   Model: {model_name}")
    print(f"   Max cycles/burst: {'unlimited' if max_cycles == 0 else max_cycles}")
    print(f"   Max parallel workers: {max_parallel}")
    print(f"   Idle poll interval: {idle_poll_interval}s")
    print(f"   Daily cycle budget: {max_daily}")
    print(f"   PID: {os.getpid()}")
    print("=" * 60)

    # ── Start Telegram bot ──
    tg.start_bot()

    cycle_count = 0       # cycles in current burst
    idle_polls = 0        # consecutive idle polls (for heartbeat logging)
    last_heartbeat = time.time()

    while not _shutdown.is_set():

        # ── Check for pause file ──
        pause_file = os.path.join(workspace, ".agent_pause")
        if os.path.exists(pause_file):
            if idle_polls == 0:  # Only log once on transition
                print("\n⏸️  PAUSED (found .agent_pause). Polling every 30s...")
            _sleep_interruptible(30)
            idle_polls += 1
            continue

        # ── Check daily budget ──
        daily_cycles = get_daily_cycle_count()
        if daily_cycles >= max_daily:
            sleep_secs = _seconds_until_midnight()
            msg = f"Daily budget exhausted ({daily_cycles}/{max_daily}). Sleeping until midnight."
            print(f"\n🛑 {msg}")
            tg.notify_scheduler_event(f"🛑 {msg}")
            _sleep_interruptible(sleep_secs)
            cycle_count = 0  # Reset burst counter for new day
            continue

        # ── Check for human interjections ──
        interjections = get_pending_interjections()
        if interjections:
            print(f"\n📨 {len(interjections)} pending human interjection(s) — will be included in next cycle")

        # ── Get active goals ──
        active_goals = get_active_goals()

        # Check for stuck goals (failed too many times)
        stuck_any = False
        active_goals_to_process = []
        for g in active_goals:
            # Re-planning Threshold 1: fail at 3 cycles
            if g.get("cycles_attempted", 0) == 3:
                print(f"⚠️ Goal #{g['goal_id']} has failed 3 times. Triggering Autonomous Re-Planning Cycle...")
                tg.notify_scheduler_event(f"⚠️ Goal #{g['goal_id']} failed 3 times — re-planning...")
                run_cycle(g, model_name=model_name, planning_mode=True)

                print(f"✅ Re-planning complete for Goal #{g['goal_id']}. Marking to let it run again.")
                update_goal(g["goal_id"], cycles_attempted=4)
                stuck_any = True

            # Permanent Stuck Threshold 2: fail at 6 total cycles
            elif g.get("cycles_attempted", 0) >= 6:
                print(f"🛑 Goal #{g['goal_id']} has failed {g['cycles_attempted']} times (even after re-planning). Marking STUCK permanently.")
                tg.notify_goal_stuck(g['goal_id'], g['description'], g['cycles_attempted'])
                update_goal(g["goal_id"], status="STUCK")
                stuck_any = True
            else:
                active_goals_to_process.append(g)

        if stuck_any:
            active_goals = get_active_goals()  # Reload
        else:
            active_goals = active_goals_to_process

        # ── Idle polling (no active goals) ──
        if not active_goals:
            now = time.time()
            
            if idle_polls == 0:
                print("\n💤 Going idle. Running AutoDream memory consolidation...")
                try:
                    run_autodream()
                except Exception as e:
                    print(f"AutoDream failed: {e}")

            # Log heartbeat every 5 minutes
            if idle_polls == 0 or (now - last_heartbeat) >= 300:
                print(f"\n😴 No active goals. Polling every {idle_poll_interval}s... (send an interjection or add goals)")
                last_heartbeat = now
            idle_polls += 1
            _sleep_interruptible(idle_poll_interval)
            continue

        # Reset idle state when work is found
        if idle_polls > 0:
            print(f"\n⏰ Woke up! Found {len(active_goals)} active goal(s) after {idle_polls} idle polls.")
        idle_polls = 0
        last_heartbeat = time.time()

        # ── Check burst limit ──
        if max_cycles > 0 and cycle_count >= max_cycles:
            print(f"\n🔄 Burst limit reached ({cycle_count}/{max_cycles}). Re-checking goals...")
            cycle_count = 0  # Reset burst counter and re-evaluate
            _sleep_interruptible(cycle_delay)
            continue

        print(f"\n{'─'*60}")
        print(f"📋 Active goals: {len(active_goals)}")
        for g in active_goals:
            print(f"   #{g['goal_id']} [{g['estimated_impact']}] {g['description'][:60]} "
                  f"(status: {g['status']}, cycles: {g['cycles_attempted']})")

        # ── Identify independent goal groups ──
        groups = get_independent_goals(active_goals)

        # Run the first group (highest priority goals that can run in parallel)
        group_to_run = groups[0] if groups else []

        if not group_to_run:
            print("⚠️ No goals to run. Sleeping...")
            _sleep_interruptible(cycle_delay)
            continue

        # ── Spawn workers ──
        workers_to_spawn = group_to_run[:max_parallel]

        # Auto-branching for Top-Level Goals
        for goal in workers_to_spawn:
            if goal.get("parent_goal_id") is None: # Top level
                branch_name = f"feature/goal-{goal['goal_id']}"
                print(f"\n📂 Auto-branching: Checking out branch '{branch_name}' for Goal #{goal['goal_id']}...")
                res = git_checkout(branch_name, create_new=True)
                if not res.get("success"):
                    print(f"   Note: Checking out existing branch '{branch_name}'...")
                    res = git_checkout(branch_name, create_new=False)
                    if not res.get("success"):
                        print(f"⚠️ Failed to checkout branch: {res.get('error')}")

        if len(workers_to_spawn) > 1:
            print(f"\n🔀 Running {len(workers_to_spawn)} parallel workers:")
            for w in workers_to_spawn:
                print(f"   Worker → Goal #{w['goal_id']}: {w['description'][:50]}")

            # Parallel execution
            with ThreadPoolExecutor(max_workers=max_parallel) as executor:
                futures = {
                    executor.submit(run_cycle, goal, model_name): goal
                    for goal in workers_to_spawn
                }
                for future in as_completed(futures):
                    goal = futures[future]
                    try:
                        result = future.result()
                        cycle_count += 1
                        outcome = result.get('outcome', 'UNKNOWN')
                        print(f"\n   Worker for goal #{goal['goal_id']} completed: {outcome}")
                        # Robust check for completion
                        from .memory import get_goal_tree
                        tree = get_goal_tree()
                        current_goal = next((g for g in tree if g["goal_id"] == goal["goal_id"]), None)
                        if current_goal and current_goal["status"] == "COMPLETED":
                            tg.notify_goal_completed(goal['goal_id'], goal['description'])
                            print(f"\n🎉 Goal #{goal['goal_id']} completed! Running Skillify...")
                            try:
                                from .skillify import run_skillify
                                run_skillify(current_goal)
                            except Exception as e:
                                print(f"Skillify failed: {e}")
                    except Exception as e:
                        print(f"\n   ❌ Worker for goal #{goal['goal_id']} failed: {e}")
                        cycle_count += 1
        else:
            # Single worker
            goal = workers_to_spawn[0]
            try:
                result = run_cycle(goal, model_name)
                cycle_count += 1
                outcome = result.get('outcome', 'UNKNOWN')
                tg.notify_cycle_complete(goal['goal_id'], outcome, cycle_count)
                
                # Robust check for completion
                from .memory import get_goal_tree
                tree = get_goal_tree()
                current_goal = next((g for g in tree if g["goal_id"] == goal["goal_id"]), None)
                if current_goal and current_goal["status"] == "COMPLETED":
                    tg.notify_goal_completed(goal['goal_id'], goal['description'])
                    print(f"\n🎉 Goal #{goal['goal_id']} completed! Running Skillify...")
                    try:
                        from .skillify import run_skillify
                        run_skillify(current_goal)
                    except Exception as e:
                        print(f"Skillify failed: {e}")
            except Exception as e:
                print(f"\n❌ Cycle failed: {e}")
                cycle_count += 1

        print(f"\n   Cycles this burst: {cycle_count}" +
              (f"/{max_cycles}" if max_cycles > 0 else ""))

        # Brief delay between cycles
        if not _shutdown.is_set():
            _sleep_interruptible(cycle_delay)

    # ── Graceful Shutdown ──
    print("\n" + "=" * 60)
    print(f"🏁 DAEMON STOPPED — {cycle_count} cycles in final burst")
    print("=" * 60)

    # Print final goal tree
    print("\n📊 Final Goal Tree:")
    for g in get_goal_tree():
        indent = "  " if g["parent_goal_id"] else ""
        print(f"   {indent}#{g['goal_id']} [{g['status']}] {g['description'][:50]} "
              f"(cycles: {g['cycles_attempted']})")

    # ── Stop Telegram bot ──
    tg.stop_bot()
