"""
Worker: A single autonomous cycle worker.

Each worker is a FRESH LLM invocation with clean context.
It loads its state from Memory at the start and writes back at the end.
"""

import json
import os
from typing import Optional
from google import genai
from google.genai import types


from . import tools
from .memory import (
    get_recent_cycles, get_knowledge, get_pending_interjections,
    mark_interjection_processed, log_cycle, add_knowledge, update_goal,
    get_blocked_goals
)


MAX_TOOL_CALLS = 50


def build_system_prompt(goal: dict, recent_cycles: list, knowledge: list,
                        interjections: list, blocked_goals: list, planning_mode: bool = False) -> str:
    """Build the system prompt for a cycle worker from Memory state."""
    from .memory import get_goal_tree

    # ── Build contextual sections ──
    interjection_text = ""
    if interjections:
        interjection_text = "\n\n## ⚠️ HUMAN INTERJECTIONS (HIGHEST PRIORITY)\n"
        for ij in interjections:
            interjection_text += f"- [{ij['timestamp']}] {ij['message']}\n"
        interjection_text += "\nYou MUST address these interjections. They override your current plan."

    workspace = os.environ.get("AGENT_WORKSPACE", os.path.expanduser("~/agent-workspace"))
    c_path = os.path.join(workspace, ".agent", "conventions.md")
    conventions_text = ""
    if os.path.exists(c_path):
        try:
            with open(c_path, "r") as f:
                conventions_text = f"\n\n## 📝 Repository Conventions & Style Guide\n{f.read()}\n"
        except Exception:
            pass

    recent_cycle_text = ""
    if recent_cycles:
        recent_cycle_text = "\n\n## Recent Cycles on This Goal\n"
        for c in recent_cycles:
            recent_cycle_text += (
                f"- Cycle {c['cycle_id']}: {c['outcome']} | "
                f"Decision: {c['decision'][:100]}... | "
                f"Learning: {c['learnings'][:100]}...\n"
            )

    knowledge_text = ""
    if knowledge:
        knowledge_text = "\n\n## Product Knowledge (What You've Learned)\n"
        for k in knowledge:
            knowledge_text += f"- [{k['category']}] {k['entity']}: {k['finding']}\n"
            if k['recommendation']:
                knowledge_text += f"  → Recommendation: {k['recommendation']}\n"

    blocking_text = ""
    if blocked_goals:
        blocking_text = "\n\n## ⚠️ BLOCKING STATUS\n"
        for bg in blocked_goals:
            blocking_text += f"- You are blocking Goal #{bg['goal_id']}: {bg['description']}\n"
        blocking_text += "\nFocus on completing this goal so others can proceed."

    # ── Build full goal tree for progress awareness ──
    goal_tree = get_goal_tree()
    completed = sum(1 for g in goal_tree if g['status'] == 'COMPLETED' and g['parent_goal_id'] is not None)
    total_sub = sum(1 for g in goal_tree if g['parent_goal_id'] is not None)
    
    goal_tree_text = f"\n\n## Full Goal Tree (Progress: {completed}/{total_sub} sub-goals complete)\n"
    for g in goal_tree:
        indent = "  " if g['parent_goal_id'] else ""
        marker = "✅" if g['status'] == 'COMPLETED' else "🔲" if g['status'] == 'NOT_STARTED' else "🔄"
        current = " ← YOU ARE HERE" if g['goal_id'] == goal['goal_id'] else ""
        goal_tree_text += f"{indent}{marker} #{g['goal_id']} {g['description'][:60]}{current}\n"

    if planning_mode:
        steps_and_rules = """## Your Planning Steps
Follow these steps IN ORDER:

1. OBSERVE: Understand the vision. Check if any sub-goals already exist.
2. DECIDE: Choose how to break the goal down. Plan exactly ONE level of sub-goals at a time. Not a duplicate of the parent. Focus on independent building blocks.
3. BUILD: Use the `add_goal` tool to create sub-goals. For each, specify `why`, `deliverable`, and `success_metric`.
4. COMPLETE: When you have finished creating sub-goals, call `complete_goal` on this parent goal. This is MANDATORY.

## Rules
- Your ONLY job is to decompose this goal into sub-goals.
- Do NOT use `write_file` or run modifying shell commands.
- If the goal is ALREADY MET or decomposed, call `complete_goal` immediately.
"""
    else:
        steps_and_rules = """## Your Cycle Steps
Follow these steps IN ORDER:

1. OBSERVE: Read the codebase. Use search_files to find definitions and usages efficiently. Check for existing tests to understand patterns and expectations.
2. DECIDE: Choose ONE specific, concrete change. Document your reasoning in `.agent/notes/[focus-topic].md` before editing.
3. BUILD: Implement the change using patch_file (preferred for edits) or write_file (for new files). Use start_process for dev servers.
4. TEST: Verify your change works and doesn't break existing functionality.
   - Run existing tests if a test suite exists (`npm test`, `pytest`, etc.).
   - Write new tests when the change involves logic, data flow, or integration points.
   - For UI changes: use `start_process` for the dev server, then `visual_verify(url, prompt)` to catch layout/styling regressions.
   - Don't write tests for trivial changes (config tweaks, comments, simple renaming). Use judgment.
   - If tests fail after 3 fix attempts, roll back and rethink your approach.
5. SHIP: Use git_commit to save verified changes. Clean up background processes with stop_process.
6. COMPLETE: When the goal's success metric is met, call `complete_goal`. This is MANDATORY.

## Rules
- Make exactly ONE focused change per cycle. Not a rewrite. One thing.
- Prioritize stability: run existing tests before and after changes to catch regressions.
- If you get stuck, use notify_human with level=3 to ask for help.
- If the goal is ALREADY MET by existing state, call `complete_goal` immediately. Don't waste cycles.
- If a goal is too large, use `add_goal` to break it into sub-goals first, then call `complete_goal` on the parent once all children finish.
- If a task is independent or requires isolated building/testing, use `spawn_worker` to delegate it asynchronously. You will get a `worker_id`. Use `check_worker` in a later cycle to read its learnings. Don't block your cycle waiting for it; continue other work!

## Dependency Awareness — CRITICAL
- Before working, check the Goal Tree above. If your goal requires something that another NOT_STARTED or IN_PROGRESS goal would provide (a file, module, API, or config that doesn't exist yet), you MUST call `add_dependency(blocked_goal_id=YOUR_GOAL, blocking_goal_id=THAT_GOAL, reason="...")` and then end the cycle. Do NOT try to build the prerequisite yourself — the other goal's worker will handle it.
- If you encounter a "file not found" or "module not found" error for something another goal would create, this means you have an untracked dependency. Add it and yield.
"""

    goal_current_info = f"""ID: {goal['goal_id']}
Description: {goal['description']}
Why: {goal.get('why', 'Not defined')}
Success Metric: {goal.get('success_metric', 'Not defined')}
Deliverable: {goal.get('deliverable', 'Not defined')}
Estimated Impact: {goal.get('estimated_impact', 'MEDIUM')}
Cycles Attempted: {goal.get('cycles_attempted', 0)}
Current Status: {goal.get('status', 'NOT_STARTED')}
"""
    
    if goal.get('cycles_attempted', 0) >= 10:
        goal_current_info += """
⚠️ RE-PLANNING HINT: You have attempted this goal 10 times without success. Analyze your recent failures and break this down into smaller, safer steps.
"""
    
    return f"""You are an autonomous product development agent.

## Your Current Sub-Goal
{goal_current_info}
{conventions_text}
{goal_tree_text}
{interjection_text}
{blocking_text}
{recent_cycle_text}
{knowledge_text}

{steps_and_rules}

## IMPORTANT
- Do NOT apologize or be verbose. Be direct and action-oriented.
- Do NOT ask for permission for Level 0 or Level 1 actions. Just do them.
- If this is the first cycle (no recent cycles), start by observing the full project structure.
- You MUST call `complete_goal` when the goal is done. The system cannot detect completion otherwise.
"""


def run_cycle(goal: dict, model_name: str = "gemini-2.5-flash", planning_mode: bool = False) -> dict:
    """
    Run a single autonomous cycle for the given goal.
    Returns a cycle result dict.
    """
    # ── Load Context from Memory (Clean Context) ──
    recent_cycles = get_recent_cycles(goal["goal_id"], limit=5)
    knowledge = get_knowledge(limit=15)
    interjections = get_pending_interjections()
    blocked_goals = get_blocked_goals(goal["goal_id"])

    # Mark interjections as processed
    for ij in interjections:
        mark_interjection_processed(ij["id"])

    system_prompt = build_system_prompt(goal, recent_cycles, knowledge, interjections, blocked_goals, planning_mode)

    # ── Initialize Gemini Client ──
    # MCP tools are loaded at tools package import time
    client = genai.Client()
    config = types.GenerateContentConfig(
        tools=[
            # Our custom tools
            types.Tool(function_declarations=tools.FUNCTION_DECLARATIONS),
        ],
        system_instruction=system_prompt,
        temperature=0.3,
    )

    # Start the conversation
    contents = [
        types.Content(
            role="user",
            parts=[types.Part(text=f"Begin cycle for sub-goal: {goal['description']}. Start with OBSERVE.")]
        )
    ]

    tool_call_count = 0
    total_tokens = 0  # Accumulated across all API calls in this cycle
    cycle_result = {
        "sub_goal_id": goal["goal_id"],
        "observation": "",
        "decision": "",
        "hypothesis": "",
        "changes_made": "",
        "test_results": "",
        "deployed": False,
        "metric_before": 0.0,
        "metric_after": 0.0,
        "outcome": "INCONCLUSIVE",
        "learnings": "",
        "goal_status": "IN_PROGRESS",
        "tokens_used": 0,
    }

    print(f"\n🔄 Starting cycle for goal #{goal['goal_id']}: {goal['description']}")
    print(f"   Model: {model_name}")
    print(f"   Max tool calls: {MAX_TOOL_CALLS}")
    print(f"   Recent cycles: {len(recent_cycles)}, Knowledge items: {len(knowledge)}")
    print(f"   Pending interjections: {len(interjections)}")

    # ── Agent Loop ──
    while tool_call_count < MAX_TOOL_CALLS:
        # ── Gemini API call with retry + exponential backoff ──
        response = None
        api_error = False
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
                break  # Success
            except Exception as e:
                wait = 2 ** attempt  # 1s, 2s, 4s
                if attempt < 2:
                    print(f"   ⚠️ API error (attempt {attempt + 1}/3): {e}. Retrying in {wait}s...")
                    import time
                    time.sleep(wait)
                else:
                    print(f"   ❌ API error (attempt 3/3): {e}. Giving up.")
                    cycle_result["outcome"] = "INCONCLUSIVE"
                    cycle_result["learnings"] = f"API error after 3 retries: {e}"
                    api_error = True

        if api_error:
            break

        if response is None:
            break

        # ── Accumulate token usage ──
        if hasattr(response, 'usage_metadata') and response.usage_metadata:
            usage = response.usage_metadata
            call_tokens = getattr(usage, 'total_token_count', 0) or 0
            total_tokens += call_tokens

        # Check if the model returned text (cycle complete)
        candidate = response.candidates[0]
        parts = candidate.content.parts

        if parts is None:
            print("   ❌ Model returned response with no parts. Ending cycle.")
            cycle_result["outcome"] = "FAILURE"
            cycle_result["learnings"] = "Model returned response with no parts."
            break

        has_function_call = any(hasattr(p, 'function_call') and p.function_call for p in parts)
        has_text = any(hasattr(part, 'text') and part.text for part in parts)

        if has_text and not has_function_call:
            # Model is done — extract the final summary
            final_text = ""
            for p in parts:
                if hasattr(p, 'text') and p.text:
                    final_text += p.text

            print(f"\n   📋 Cycle Summary:\n   {final_text[:500]}")

            # Try to parse JSON from the response
            try:
                # Find JSON in the response
                json_start = final_text.find("{")
                json_end = final_text.rfind("}") + 1
                if json_start >= 0 and json_end > json_start:
                    summary = json.loads(final_text[json_start:json_end])

                    # Type coercion — model often returns wrong types
                    if "deployed" in summary:
                        summary["deployed"] = str(summary["deployed"]).lower() in ("true", "1", "yes")
                    for float_field in ("metric_before", "metric_after"):
                        if float_field in summary:
                            try:
                                summary[float_field] = float(summary[float_field])
                            except (ValueError, TypeError):
                                summary[float_field] = 0.0
                    # Ensure string fields are actually strings
                    for str_field in ("observation", "decision", "hypothesis", "changes_made",
                                      "test_results", "outcome", "learnings"):
                        if str_field in summary and not isinstance(summary[str_field], str):
                            summary[str_field] = str(summary[str_field])

                    cycle_result.update({
                        k: v for k, v in summary.items()
                        if k in cycle_result
                    })

                    # Validate outcome
                    valid_outcomes = {"SUCCESS", "FAILURE", "INCONCLUSIVE", "ROLLED_BACK", "STUCK"}
                    if cycle_result["outcome"] not in valid_outcomes:
                        cycle_result["outcome"] = "INCONCLUSIVE"

                    # Extract knowledge if present
                    if "knowledge_extracted" in summary and summary["knowledge_extracted"]:
                        ke = summary["knowledge_extracted"]
                        if isinstance(ke, dict):
                            add_knowledge(
                                category=ke.get("category", "CODEBASE"),
                                entity=ke.get("entity", ""),
                                finding=ke.get("finding", ""),
                                recommendation=ke.get("recommendation", ""),
                                confidence=ke.get("confidence", "MEDIUM"),
                                evidence_cycles=[]
                            )
                            print(f"   📚 Knowledge extracted: {ke.get('finding', '')[:100]}")
            except json.JSONDecodeError:
                cycle_result["learnings"] = final_text[:500]

            break

        # Process function calls
        if has_function_call:
            # Append the model's response to contents
            contents.append(candidate.content)

            function_response_parts = []
            for part in parts:
                if hasattr(part, 'function_call') and part.function_call:
                    fc = part.function_call
                    tool_call_count += 1

                    print(f"   🔧 [{tool_call_count}/{MAX_TOOL_CALLS}] {fc.name}({json.dumps(dict(fc.args) if fc.args else {})[:100]})")

                    # Execute the tool
                    result = tools.execute_tool(fc.name, dict(fc.args) if fc.args else {})

                    # Truncate large results to keep context manageable
                    result_str = json.dumps(result)
                    if len(result_str) > 4000:
                        result["content"] = result.get("content", "")[:3000] + "\n... (truncated)"

                    # Create function response
                    function_response_parts.append(
                        types.Part.from_function_response(
                            name=fc.name,
                            response={"result": result},
                        )
                    )

            # Send function results back
            contents.append(types.Content(role="user", parts=function_response_parts))
        else:
            # No function call and no useful text — break
            print("   ⚠️ Model returned no actionable response")
            break

    # ── Handle max tool calls exceeded ──
    if tool_call_count >= MAX_TOOL_CALLS:
        print(f"\n   ⚠️ Max tool calls reached ({MAX_TOOL_CALLS}). Agent may be stuck.")
        cycle_result["outcome"] = "STUCK"
        cycle_result["learnings"] = "Exceeded max tool calls. Likely stuck in a loop."

        # Notify human
        execute_tool("notify_human", {
            "message": f"Agent stuck on goal #{goal['goal_id']}: {goal['description']}. "
                       f"Used {tool_call_count} tool calls without completing. Needs guidance.",
            "level": 1
        })

    # ── Log cycle to Memory ──
    cycle_result["tokens_used"] = total_tokens
    cycle_id = log_cycle(**{k: v for k, v in cycle_result.items() if k != "goal_status"})
    print(f"\n   ✅ Cycle #{cycle_id} logged. Outcome: {cycle_result['outcome']} | Tokens: {total_tokens:,}")

    # ── Update Goal Status ──
    # Note: goal completion is now handled by the `complete_goal` tool directly.
    # Here we just handle non-completion status transitions.
    if cycle_result["outcome"] == "SUCCESS":
        update_goal(goal["goal_id"], status="IN_PROGRESS")
    elif cycle_result["outcome"] == "STUCK":
        update_goal(goal["goal_id"], status="IN_PROGRESS")

    # ── Automated Rollback for Failure/Stuck/RolledBack ──
    # Only reset if the agent actually wrote bad code (not on API errors).
    if cycle_result.get("outcome") in ["FAILURE", "ROLLED_BACK", "STUCK"]:
        # Check if any files were actually changed
        workspace = os.environ.get("AGENT_WORKSPACE", "")
        if workspace:
            import subprocess as sp
            diff_check = sp.run(["git", "diff", "--stat"], cwd=workspace, capture_output=True, text=True)
            untracked = sp.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=workspace, capture_output=True, text=True)
            has_changes = bool(diff_check.stdout.strip()) or bool(untracked.stdout.strip())

            if has_changes:
                print(f"\n   🔄 Rolling back uncommitted changes (Outcome: {cycle_result['outcome']})")
                sp.run(["git", "checkout", "."], cwd=workspace, capture_output=True)
                sp.run(["git", "clean", "-fd", "-e", ".agent"], cwd=workspace, capture_output=True)
            else:
                print(f"\n   ℹ️ No uncommitted changes to roll back.")
    elif cycle_result.get("outcome") == "INCONCLUSIVE":
        # API errors — don't touch the workspace at all
        print(f"\n   ℹ️ Cycle inconclusive (likely API issue). Workspace left unchanged.")

    return cycle_result
