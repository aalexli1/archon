#!/usr/bin/env python3
"""
Archon — Main Entry Point

Usage:
  # Set your Gemini API key
  export GEMINI_API_KEY=your_key_here

  # Set workspace (defaults to ~/agent-workspace)
  export AGENT_WORKSPACE=/path/to/target/project

  # Run the daemon (runs forever, idle-polls when no goals)
  archon run

  # Or with options:
  archon run --cycles 5 --model gemini-2.5-flash

  # Seed a goal tree:
  archon seed

  # Plan from a vision:
  archon plan "Build a glassmorphic wiki in Next.js"

  # Send a human interjection:
  archon interject "Stop working on search. Focus on onboarding."
"""

import argparse
import os
import shutil
import sys

# Load .env before anything else reads env vars.
# Real env vars always take precedence (override=False).
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=False)



from .memory import init_db, add_goal, get_goal_tree, add_interjection
from .scheduler import run_scheduler
from .worker import run_cycle
from .onboarder import run_onboarding
from .dashboard import start_server


def seed_demo():
    """Seed the goal tree for the demo: a product landing page."""

    print("🌱 Seeding goal tree for demo...\n")

    # North Star
    north_star = add_goal(
        description="Create and optimize a high-converting product landing page",
        success_metric="Page exists, loads fast, and has a working email signup form",
        estimated_impact="HIGH",
        parent_goal_id=None,
        file_paths=[],
        why="Provide a professional web presence to attract and convert users to customers.",
        deliverable="A live URL and a screenshot of the page showing it rendering correctly."
    )
    print(f"   North Star: #{north_star}")

    # Sub-goals (independent where possible)
    g1 = add_goal(
        description="Create the initial landing page with hero section, product description, and email signup form",
        success_metric="index.html exists with all sections and the page renders correctly",
        estimated_impact="HIGH",
        parent_goal_id=north_star,
        file_paths=["index.html", "styles.css"],
        why="A landing page is the first step for any project. It sets up the core UI and content.",
        deliverable="A index.html file with hero section and a signup form."
    )
    print(f"   Sub-goal #{g1}: Create landing page")

    g2 = add_goal(
        description="Add responsive design so the page looks great on mobile devices",
        success_metric="Page is fully responsive at 375px, 768px, and 1024px widths",
        estimated_impact="HIGH",
        parent_goal_id=north_star,
        file_paths=["styles.css"],
        why="Over 50% of traffic is mobile. The page must be usable on small devices.",
        deliverable="Updated styles.css with mobile media queries and verified rendering on a simulated small device."
    )
    print(f"   Sub-goal #{g2}: Responsive design")

    g3 = add_goal(
        description="Optimize page performance: compress images, minimize CSS, ensure fast load time",
        success_metric="Page loads in under 2 seconds on a simulated slow connection",
        estimated_impact="MEDIUM",
        parent_goal_id=north_star,
        file_paths=["index.html", "styles.css"],
        why="Fast load times improve user retention and conversions.",
        deliverable="Verified page load metrics showing fast paint times."
    )
    print(f"   Sub-goal #{g3}: Performance optimization")

    g4 = add_goal(
        description="Add SEO meta tags, Open Graph tags, and structured data to the landing page",
        success_metric="All meta tags present, OG image set, structured data validates",
        estimated_impact="MEDIUM",
        parent_goal_id=north_star,
        file_paths=["index.html"],
        why="SEO tags ensure the page ranks well and looks good when shared on social media.",
        deliverable="Verified meta tags in the HTML using curl or browser tool."
    )
    print(f"   Sub-goal #{g4}: SEO optimization")

    print(f"\n✅ Goal tree seeded with {4} sub-goals under North Star #{north_star}")
    print("\nGoal Tree:")
    for g in get_goal_tree():
        indent = "  " if g["parent_goal_id"] else ""
        print(f"   {indent}#{g['goal_id']} [{g['estimated_impact']}] {g['description'][:60]}")


def main():
    init_db()  # Initialize database in main thread before spawning workers or running plan
    parser = argparse.ArgumentParser(description="Archon — Autonomous AI Agent")
    parser.add_argument("command", nargs="?", default="run",
                        help="Command: run, seed, interject, status")
    parser.add_argument("message", nargs="?", default="",
                        help="Message for interject command")
    parser.add_argument("--cycles", type=int, default=0,
                        help="Max cycles per burst (0 = unlimited, default: 0)")
    parser.add_argument("--model", type=str,
                        default=os.environ.get("AGENT_MODEL", "gemini-2.5-flash"),
                        help="Gemini model to use (default: from .env or gemini-2.5-flash)")
    parser.add_argument("--parallel", type=int,
                        default=int(os.environ.get("MAX_PARALLEL_WORKERS", "2")),
                        help="Max parallel workers (default: from .env or 2)")
    parser.add_argument("--delay", type=int,
                        default=int(os.environ.get("CYCLE_DELAY", "5")),
                        help="Delay in seconds between cycles (default: from .env or 5)")
    parser.add_argument("--idle-poll", type=int,
                        default=int(os.environ.get("IDLE_POLL_INTERVAL", "60")),
                        help="Seconds between idle polls when no goals (default: from .env or 60)")

    args = parser.parse_args()

    # Ensure workspace exists
    workspace = os.environ.get("AGENT_WORKSPACE", os.path.expanduser("~/agent-workspace"))
    os.makedirs(workspace, exist_ok=True)
    print(f"📁 Workspace: {workspace}")

    # Initialize git if not already
    git_dir = os.path.join(workspace, ".git")
    if not os.path.exists(git_dir):
        import subprocess
        subprocess.run(["git", "init"], cwd=workspace, capture_output=True)
        subprocess.run(["git", "commit", "--allow-empty", "-m", "Initial commit"],
                       cwd=workspace, capture_output=True)
        print("   Git initialized in workspace")

    # ── Seed Default Skills ──
    skills_dir = os.path.join(workspace, ".agent", "skills")
    framework_dir = os.path.dirname(os.path.abspath(__file__))
    default_skills_dir = os.path.join(framework_dir, "default_skills")

    if os.path.exists(default_skills_dir) and not os.path.exists(skills_dir):
        try:
            shutil.copytree(default_skills_dir, skills_dir)
            print("   Seeded workspace with default skills")
        except Exception as e:
            print(f"   ⚠️ Could not seed workspace skills: {e}")

    if args.command == "seed":
        seed_demo()
    elif args.command == "plan":
        if not args.message:
            print("❌ Usage: python main.py plan \"High-level vision here\"")
            sys.exit(1)

        # Clear existing goals if any to start fresh for a new plan, or just add it
        print(f"🌱 Initializing North Star vision: '{args.message}'")
        ns_id = add_goal(
            description=args.message,
            success_metric="Vision is decomposed into clear, actionable sub-goals.",
            estimated_impact="HIGH",
            parent_goal_id=None,
            why="Decompose a large vision into smaller, manageable sub-goals.",
            deliverable="A set of sub-goals in the goal tree."
        )
        # Fetch the goal object
        tree = get_goal_tree()
        ns_goal = next(g for g in tree if g["goal_id"] == ns_id)

        print(f"\n🧠 Running autonomous planning phase for Goal #{ns_id}...")
        run_cycle(ns_goal, model_name=args.model, planning_mode=True)
        print(f"\n✅ Planning phase complete. Created sub-goals.")
        
    elif args.command == "onboard":
        is_headless = os.environ.get("HEADLESS", "false") == "true"
        run_onboarding(workspace, model_name=args.model, non_interactive=is_headless)

    elif args.command == "dashboard":
        port = int(os.environ.get("DASHBOARD_PORT", 8080))
        start_server(port=port)

    elif args.command == "interject":
        if not args.message:
            print("❌ Usage: python main.py interject \"Your message here\"")
            sys.exit(1)
        add_interjection(args.message)
        print(f"📨 Interjection added: {args.message}")
    elif args.command == "status":
        print("\n📊 Goal Tree:")
        for g in get_goal_tree():
            indent = "  " if g["parent_goal_id"] else ""
            print(f"   {indent}#{g['goal_id']} [{g['status']}] {g['description'][:60]} "
                  f"(impact: {g['estimated_impact']}, cycles: {g['cycles_attempted']})")
    elif args.command == "run":
        run_scheduler(
            model_name=args.model,
            max_cycles=args.cycles,
            max_parallel=args.parallel,
            cycle_delay=args.delay,
            idle_poll_interval=args.idle_poll,
        )
    else:
        print(f"❌ Unknown command: {args.command}")
        print("   Commands: run, seed, interject, status")
        sys.exit(1)


if __name__ == "__main__":
    main()
