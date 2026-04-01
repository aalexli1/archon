"""
Skillify: Procedural learning for the autonomous cycle agent.
Extracts successful cycle sequences into reusable skills.
"""
import os
import json
from google import genai
from google.genai import types

from .memory import get_recent_cycles
from .tools import save_skill

def run_skillify(goal: dict, model_name="gemini-2.5-flash"):
    """Analyze successful cycles for a completed goal and save a skill."""
    goal_id = goal["goal_id"]
    
    cycles = get_recent_cycles(goal_id, limit=50)
    if not cycles:
        print(f"Skillify: No cycles found for Goal #{goal_id}.")
        return

    cycles.sort(key=lambda x: x["cycle_id"])

    cycles_text = ""
    for c in cycles:
        cycles_text += f"""
---
Cycle ID: {c['cycle_id']}
Outcome: {c['outcome']}
Decision: {c['decision']}
Observation: {c['observation']}
Tracked Changes: {c.get('changes_made', '')}
Learnings: {c['learnings']}
"""

    prompt = f"""You are the Procedure Learning sub-system for an autonomous agent (inspired by Skillify).
Your job is to read the raw episodic logs of a successfully completed goal and extract the reusable sequence of steps into a reusable skill (SKILL.md playbook).

Clean up the sequence:
1. Remove dead ends, temporary failures, or syntax errors.
2. Extract the 'happy path' that worked.
3. If applicable, extract a reusable shell script or python snippet that automates the task.

Goal Description: {goal['description']}
Goal Success Metric: {goal.get('success_metric', 'Not defined')}

Here are the cycle logs leading to completion:
{cycles_text}

Output the skill definition as a JSON object with:
- name: A short, hyphenated name (e.g., 'setup-playwright', 'deploy-fly')
- description: A clear one-line description of what this skill does
- instructions: Detailed markdown instructions for a future agent to follow. Use standard markdown.
- language: 'bash' or 'python'
- script: A safe, reusable bash script or python file that executes the core automation (if applicable, else empty string).

Format the output as a valid JSON object.
"""

    try:
        client = genai.Client()
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.2,
                response_mime_type="application/json",
            )
        )

        f = json.loads(response.text)
        name = f.get("name", f"goal-{goal_id}-skill")
        desc = f.get("description", "Auto-generated skill")
        instr = f.get("instructions", "")
        lang = f.get("language", "bash")
        script = f.get("script", "")

        if not instr:
            print("Skillify: No instructions generated. Skipping.")
            return

        res = save_skill(name=name, description=desc, instructions=instr, script=script, language=lang)
        if res.get("success"):
            print(f"Skillify: Successfully created skill '{name}' for Goal #{goal_id}")
        else:
            print(f"Skillify: Failed to save skill -> {res.get('error')}")

    except Exception as e:
        print(f"Skillify Error: {e}")
