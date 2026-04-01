import os
import sys
import json
from google import genai
from google.genai import types

def run_onboarding(workspace: str, model_name: str = "gemini-2.5-flash", non_interactive: bool = False):
    """
    Run the workspace onboarding wizard.
    Asks the user style preferences, synthesize conventions.md, and seeds initial goals.
    """
    print(f"\n🚀 [Agent Onboarding Wizard] Workspace: {workspace}\n")

    if non_interactive:
        vision = "A generic python project to demonstrate the onboarding wizard."
        tech_stack = "Python 3.11"
        style_preferences = "Use type annotations, standard PEP8, simple functions."
    else:
        try:
            print("To set up correctly, please answer a few questions about your project:\n")
            vision = input("🎯 What is the high-level Vision / Goal of this project?\n> ")
            if not vision:
                print("❌ Vision is required to seed the North Star goal.")
                return

            tech_stack = input("\n💻 What is the Tech Stack? (e.g. Python, Node, React...)\n> ")
            style_preferences = input("\n🎨 Do you have any specific Style / Naming / Linting preferences?\n> ")
        except (KeyboardInterrupt, EOFError):
            print("\n👋 Onboarding cancelled.")
            sys.exit(0)

    print("\n🧠 Distilling your preferences with Gemini...")

    try:
        # Initialize Gemini client inside try to catch auth failures
        client = genai.Client()

        prompt = f"""
Initialize a clean project workspace based on the user's preferences.
Vision: {vision}
Tech Stack: {tech_stack}
Style Preferences: {style_preferences}

Tasks:
1. Synthesize a clean, professional `.agent/conventions.md` file summarizing these rules.
2. Define the ultimate Grand Vision as the root `North Star` goal (e.g. 'Build a coffee landing page in Next.js'). Do NOT make it a single actionable step like 'setup boilerplate'; the agent will break it down later autonomously.

Respond with valid JSON:
{{
  "conventions": "MARKDOWN_STRING",
  "north_star_description": "STRING",
  "north_star_success_metric": "STRING",
  "north_star_deliverable": "STRING"
}}
"""

        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.3,
            )
        )
        data = json.loads(response.text)
    except Exception as e:
        print(f"⚠️ Gemini synthesis failed or unauthenticated: {e}. Using local defaults.")
        # Fallback to simple defaults
        data = {
            "conventions": f"# Project Conventions\n\n- Tech Stack: {tech_stack}\n- Style: {style_preferences}\n",
            "north_star_description": vision,
            "north_star_success_metric": "Vision is actionable in the goal tree.",
            "north_star_deliverable": "A project README or setup outline."
        }

    # Save conventions.md
    c_dir = os.path.join(workspace, ".agent")
    os.makedirs(c_dir, exist_ok=True)
    c_path = os.path.join(c_dir, "conventions.md")
    with open(c_path, "w") as f:
        f.write(data.get("conventions", "# Conventions"))
    print(f"✅ Generated {c_path}")

    # Seed North Star Goal
    from .memory import add_goal
    ns_id = add_goal(
        description=data.get("north_star_description", vision),
        success_metric=data.get("north_star_success_metric", "Actionable"),
        estimated_impact="HIGH",
        parent_goal_id=None,
        why="User requested setup of a new project.",
        deliverable=data.get("north_star_deliverable", "Setup complete.")
    )
    print(f"✅ Seeded North Star Goal #{ns_id}")
    print("\n🎉 Onboarding complete! Run 'archon run' to begin cycles.")

if __name__ == "__main__":
    # For standalone testing
    run_onboarding("/Users/aalexli/Desktop/Temp2/demo-onboard", non_interactive=True)
