"""
AutoDream: Memory consolidation for the autonomous cycle agent.
Distills episodic logs (cycles) into semantic knowledge items.
"""
import os
import json
from google import genai
from google.genai import types

from .memory import get_all_cycles, add_knowledge

STATE_FILE_NAME = "autodream_state.json"

def _get_workspace():
    return os.environ.get("AGENT_WORKSPACE", os.path.expanduser("~/agent-workspace"))

def _get_state_path():
    return os.path.join(_get_workspace(), ".agent", STATE_FILE_NAME)

def load_state():
    path = _get_state_path()
    if os.path.exists(path):
        try:
            with open(path, "r") as f:
                return json.load(f)
        except Exception:
            pass
    # If no state, let's look at the current cycle count and start from there (or 0)
    return {"last_processed_cycle_id": 0}

def save_state(state):
    path = _get_state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(state, f, indent=2)

def run_autodream(limit=10, model_name="gemini-2.5-flash"):
    """Fetch un-dreamt cycles and synthesize them into knowledge."""
    state = load_state()
    last_id = state.get("last_processed_cycle_id", 0)

    cycles = get_all_cycles(limit=50)
    if not cycles:
        print("AutoDream: No cycles found to process.")
        return

    un_dreamt = [c for c in cycles if c["cycle_id"] > last_id]
    un_dreamt.sort(key=lambda x: x["cycle_id"])

    if not un_dreamt:
        print(f"AutoDream: No new cycles since ID {last_id}.")
        return

    batch = un_dreamt[:limit]
    print(f"AutoDream: Processing {len(batch)} new cycle(s) (IDs: {[c['cycle_id'] for c in batch]})")

    cycles_text = ""
    for c in batch:
        cycles_text += f"""
---
Cycle ID: {c['cycle_id']}
Outcome: {c['outcome']}
Decision: {c['decision']}
Observation: {c['observation']}
Learnings: {c['learnings']}
Tracked Changes: {c.get('changes_made', '')}
"""

    prompt = f"""You are the Memory Consolidation sub-system for an autonomous agent (inspired by AutoDream).
Your job is to read the raw episodic logs of the agent's recent cycles and distill them into persistent, structured Product Knowledge.
This is like the biological function of sleep — moving data from short-term memory to long term memory.

Separate noise from signal. Ignore temporary failures if they were successfully resolved later. Look for:
- Repository conventions (e.g., "This project uses Tailwind v4")
- Important codebase structure facts
- User preferences
- Winning strategies or patterns that work well here

Here are the recent cycle logs:
{cycles_text}

Output your findings as a JSON list. Each item should have:
- category: One of 'CODEBASE', 'USER_BEHAVIOR', 'INFRASTRUCTURE', 'STRATEGY'
- entity: The specific file, module, or topic (e.g., "Main.ts", "Tailwind config")
- finding: The distilled learning (concise, direct)
- recommendation: Optional recommendation for future cycles
- confidence: 'HIGH', 'MEDIUM', or 'LOW'

Format the output as a valid JSON block containing a list of objects.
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

        findings = json.loads(response.text)
        if isinstance(findings, list):
            for f in findings:
                evidence = [c["cycle_id"] for c in batch]
                add_knowledge(
                    category=f.get("category", "STRATEGY"),
                    entity=f.get("entity", ""),
                    finding=f.get("finding", ""),
                    recommendation=f.get("recommendation", ""),
                    confidence=f.get("confidence", "MEDIUM"),
                    evidence_cycles=evidence
                )
                print(f"AutoDream: Saved knowledge -> [{f.get('category')}] {f.get('entity')}")

        max_id = max(c["cycle_id"] for c in batch)
        state["last_processed_cycle_id"] = max_id
        save_state(state)
        print(f"AutoDream: State updated to last_processed_cycle_id={max_id}")

    except Exception as e:
        print(f"AutoDream Error: {e}")
