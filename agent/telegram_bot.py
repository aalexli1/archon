"""
Telegram Bot: Bidirectional communication channel for the autonomous agent.

Runs as a background thread inside the daemon process.
Watches for pending approvals and relays them to the user.
Handles commands from the user (approve, reject, status, interject, pause, resume, kill).

Requires TELEGRAM_BOT_TOKEN in .env. Chat ID is auto-detected on first /start.
"""

import json
import os
import signal
import threading
import time
import requests
from typing import Optional, Callable

# ─── Configuration ───────────────────────────────────────────────────

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")  # Auto-detected on first /start if empty
POLL_INTERVAL = 2  # seconds between polling for updates
APPROVAL_WATCH_INTERVAL = 3  # seconds between checking for pending approvals


def _save_chat_id(chat_id: str):
    """Persist the auto-detected chat ID to .env so it survives restarts."""
    global CHAT_ID
    CHAT_ID = chat_id
    os.environ["TELEGRAM_CHAT_ID"] = chat_id

    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return

    try:
        with open(env_path, "r") as f:
            lines = f.readlines()

        found = False
        for i, line in enumerate(lines):
            if line.startswith("TELEGRAM_CHAT_ID="):
                lines[i] = f"TELEGRAM_CHAT_ID={chat_id}\n"
                found = True
                break

        if not found:
            lines.append(f"TELEGRAM_CHAT_ID={chat_id}\n")

        with open(env_path, "w") as f:
            f.writelines(lines)
        print(f"   Saved TELEGRAM_CHAT_ID={chat_id} to .env")
    except Exception as e:
        print(f"   ⚠️ Could not save chat ID to .env: {e}")


# ─── Telegram API Helpers ────────────────────────────────────────────

def _api_url(method: str) -> str:
    return f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"


def send_message(text: str, chat_id: str = "", parse_mode: str = "Markdown") -> bool:
    """Send a message to the configured Telegram chat."""
    cid = chat_id or CHAT_ID
    if not BOT_TOKEN or not cid:
        return False

    # Telegram has a 4096 char limit per message
    chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]

    for chunk in chunks:
        try:
            resp = requests.post(_api_url("sendMessage"), json={
                "chat_id": cid,
                "text": chunk,
                "parse_mode": parse_mode,
            }, timeout=10)
            if not resp.ok:
                # Retry without parse_mode in case of formatting errors
                requests.post(_api_url("sendMessage"), json={
                    "chat_id": cid,
                    "text": chunk,
                }, timeout=10)
        except Exception as e:
            print(f"⚠️ Telegram send failed: {e}")
            return False
    return True


def send_approval_request(message: str, request_id: str) -> bool:
    """Send an approval request with inline keyboard buttons."""
    cid = CHAT_ID
    if not BOT_TOKEN or not cid:
        return False

    text = f"🔐 *Approval Required* (#{request_id})\n\n{message}\n\nReply with /approve or /reject"

    try:
        resp = requests.post(_api_url("sendMessage"), json={
            "chat_id": cid,
            "text": text,
            "parse_mode": "Markdown",
            "reply_markup": {
                "inline_keyboard": [[
                    {"text": "✅ Approve", "callback_data": f"approve_{request_id}"},
                    {"text": "❌ Reject", "callback_data": f"reject_{request_id}"},
                ]]
            }
        }, timeout=10)
        return resp.ok
    except Exception as e:
        print(f"⚠️ Telegram approval request failed: {e}")
        return False


# ─── Command Handlers ────────────────────────────────────────────────

def _handle_command(text: str, chat_id: str) -> str:
    """Process a user command and return response text."""
    workspace = os.environ.get("AGENT_WORKSPACE", "")
    parts = text.strip().split(maxsplit=1)
    cmd = parts[0].lower().replace("@", "").split("@")[0]  # Strip bot username
    arg = parts[1] if len(parts) > 1 else ""

    if cmd in ("/start", "/help"):
        return (
            "🤖 *Autonomous Agent Bot*\n\n"
            "*/status* — Show goal tree\n"
            "*/approve* — Approve pending request\n"
            "*/reject* — Reject pending request\n"
            "*/reply* `data` — Approve with data (e.g. secrets, config)\n"
            "*/interject* `msg` — Override next cycle\n"
            "*/pause* — Pause the daemon\n"
            "*/resume* — Resume the daemon\n"
            "*/kill* — Stop the daemon\n"
            "*/cycles* — Recent cycle history + token usage"
        )

    elif cmd == "/status":
        return _cmd_status(workspace)

    elif cmd in ("/approve", "/yes"):
        return _cmd_approve(workspace, arg)

    elif cmd in ("/reject", "/no"):
        return _cmd_reject(workspace, arg)

    elif cmd == "/interject":
        return _cmd_interject(arg)

    elif cmd == "/pause":
        return _cmd_pause(workspace)

    elif cmd == "/resume":
        return _cmd_resume(workspace)

    elif cmd == "/kill":
        return _cmd_kill()

    elif cmd == "/cycles":
        return _cmd_cycles()

    elif cmd == "/reply":
        return _cmd_reply(workspace, arg)

    else:
        return f"Unknown command: `{cmd}`. Send /help for options."


def _cmd_status(workspace: str) -> str:
    """Return the current goal tree as formatted text."""
    try:
        from .memory import get_goal_tree
        goals = get_goal_tree()
        if not goals:
            return "📊 No goals in the tree yet."

        lines = ["📊 *Goal Tree*\n"]
        for g in goals:
            indent = "  " if g["parent_goal_id"] else ""
            status_emoji = {
                "NOT_STARTED": "⬜",
                "IN_PROGRESS": "🔄",
                "COMPLETED": "✅",
                "STUCK": "🛑",
                "ABANDONED": "❌",
            }.get(g["status"], "❓")
            lines.append(
                f"{indent}{status_emoji} #{g['goal_id']} "
                f"[{g['estimated_impact']}] {g['description'][:55]}"
                f" _(cycles: {g['cycles_attempted']})_"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"⚠️ Error reading goals: {e}"


def _cmd_approve(workspace: str, message: str) -> str:
    """Write approval response to the file the agent is polling."""
    agent_dir = os.path.join(workspace, ".agent")
    response_path = os.path.join(agent_dir, "approval_response.json")
    pending_path = os.path.join(agent_dir, "pending_approval.json")

    if not os.path.exists(pending_path):
        return "ℹ️ No pending approval requests."

    try:
        with open(response_path, "w") as f:
            json.dump({"approved": True, "message": message or "Approved via Telegram"}, f)
        return "✅ Approved! The agent will continue."
    except Exception as e:
        return f"⚠️ Failed to write approval: {e}"


def _cmd_reject(workspace: str, message: str) -> str:
    """Write rejection response."""
    agent_dir = os.path.join(workspace, ".agent")
    response_path = os.path.join(agent_dir, "approval_response.json")
    pending_path = os.path.join(agent_dir, "pending_approval.json")

    if not os.path.exists(pending_path):
        return "ℹ️ No pending approval requests."

    try:
        with open(response_path, "w") as f:
            json.dump({"approved": False, "message": message or "Rejected via Telegram"}, f)
        return "❌ Rejected. The agent will handle accordingly."
    except Exception as e:
        return f"⚠️ Failed to write rejection: {e}"


def _cmd_reply(workspace: str, data: str) -> str:
    """Approve and provide data (secrets, config, env vars, etc.) back to the agent."""
    if not data:
        return "Usage: `/reply YOUR_DATA_HERE`\nExample: `/reply CLIENT_ID=abc CLIENT_SECRET=xyz`"

    agent_dir = os.path.join(workspace, ".agent")
    response_path = os.path.join(agent_dir, "approval_response.json")
    pending_path = os.path.join(agent_dir, "pending_approval.json")

    if not os.path.exists(pending_path):
        return "ℹ️ No pending approval requests. Use `/interject` instead to send data outside of approvals."

    try:
        with open(response_path, "w") as f:
            json.dump({"approved": True, "message": data, "has_data": True}, f)
        return f"✅ Approved with data. The agent will receive:\n`{data[:200]}`"
    except Exception as e:
        return f"⚠️ Failed to write reply: {e}"


def _cmd_interject(message: str) -> str:
    """Add a human interjection to the next cycle."""
    if not message:
        return "Usage: `/interject Your override message here`"

    try:
        from .memory import add_interjection
        add_interjection(message)
        return f"📨 Interjection queued: _{message}_"
    except Exception as e:
        return f"⚠️ Failed to add interjection: {e}"


def _cmd_pause(workspace: str) -> str:
    """Create .agent_pause file to freeze the daemon."""
    pause_file = os.path.join(workspace, ".agent_pause")
    try:
        with open(pause_file, "w") as f:
            f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        return "⏸️ Daemon paused. Send /resume to continue."
    except Exception as e:
        return f"⚠️ Failed to pause: {e}"


def _cmd_resume(workspace: str) -> str:
    """Remove .agent_pause file to unfreeze the daemon."""
    pause_file = os.path.join(workspace, ".agent_pause")
    if not os.path.exists(pause_file):
        return "ℹ️ Daemon is not paused."
    try:
        os.remove(pause_file)
        return "▶️ Daemon resumed!"
    except Exception as e:
        return f"⚠️ Failed to resume: {e}"


def _cmd_kill() -> str:
    """Send SIGTERM to own process for graceful shutdown."""
    send_message("🛑 Kill command received. Shutting down gracefully...")
    # Give the message time to send before killing
    threading.Timer(1.0, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
    return "🛑 Shutdown initiated."


def _cmd_cycles() -> str:
    """Show recent cycle history with token usage."""
    try:
        from .memory import get_all_cycles
        cycles = get_all_cycles(limit=5)
        if not cycles:
            return "📜 No cycles recorded yet."

        total_tokens = sum(c.get("tokens_used", 0) or 0 for c in cycles)
        lines = [f"📜 *Recent Cycles* (total tokens: {total_tokens:,})\n"]
        for c in cycles:
            outcome = c.get("outcome", "?")
            goal_id = c.get("sub_goal_id", "?")
            ts = c.get("timestamp", "?")[:16]
            tokens = c.get("tokens_used", 0) or 0
            lines.append(f"  `{ts}` Goal #{goal_id}: {outcome} ({tokens:,} tok)")
        return "\n".join(lines)
    except Exception as e:
        return f"⚠️ Error reading cycles: {e}"


# ─── Callback Query Handler (inline buttons) ─────────────────────────

def _handle_callback(callback_data: str, callback_query_id: str) -> str:
    """Handle inline keyboard button presses."""
    workspace = os.environ.get("AGENT_WORKSPACE", "")

    if callback_data.startswith("approve_"):
        result = _cmd_approve(workspace, "Approved via button")
        # Answer the callback to remove the loading spinner
        try:
            requests.post(_api_url("answerCallbackQuery"), json={
                "callback_query_id": callback_query_id,
                "text": "✅ Approved!"
            }, timeout=5)
        except Exception:
            pass
        return result

    elif callback_data.startswith("reject_"):
        result = _cmd_reject(workspace, "Rejected via button")
        try:
            requests.post(_api_url("answerCallbackQuery"), json={
                "callback_query_id": callback_query_id,
                "text": "❌ Rejected"
            }, timeout=5)
        except Exception:
            pass
        return result

    return ""


# ─── Approval Watcher Thread ─────────────────────────────────────────

def _approval_watcher(stop_event: threading.Event):
    """
    Watch for new pending_approval.json files and relay them to Telegram.
    Runs as a background thread.
    """
    workspace = os.environ.get("AGENT_WORKSPACE", "")
    agent_dir = os.path.join(workspace, ".agent")
    pending_path = os.path.join(agent_dir, "pending_approval.json")
    last_request_id = None

    while not stop_event.is_set():
        try:
            if os.path.exists(pending_path):
                with open(pending_path, "r") as f:
                    data = json.load(f)
                request_id = data.get("request_id", "unknown")

                # Only send once per unique request
                if request_id != last_request_id:
                    last_request_id = request_id
                    send_approval_request(
                        data.get("message", "Approval needed"),
                        request_id
                    )
            else:
                last_request_id = None
        except Exception:
            pass

        stop_event.wait(timeout=APPROVAL_WATCH_INTERVAL)


# ─── Main Polling Loop ──────────────────────────────────────────────

def _poll_updates(stop_event: threading.Event):
    """
    Long-poll the Telegram Bot API for new messages.
    Runs as a background thread.
    """
    offset = 0

    while not stop_event.is_set():
        try:
            resp = requests.get(_api_url("getUpdates"), params={
                "offset": offset,
                "timeout": 30,  # long-poll
                "allowed_updates": json.dumps(["message", "callback_query"]),
            }, timeout=35)

            if not resp.ok:
                time.sleep(5)
                continue

            data = resp.json()
            for update in data.get("result", []):
                offset = update["update_id"] + 1

                # Handle text messages
                if "message" in update and "text" in update["message"]:
                    msg = update["message"]
                    text = msg["text"]
                    chat_id = str(msg["chat"]["id"])

                    # Auto-pair: capture chat ID from first /start
                    if not CHAT_ID:
                        if text.strip().startswith("/start"):
                            _save_chat_id(chat_id)
                            print(f"🔗 Telegram paired with chat ID: {chat_id}")
                            send_message(
                                "🔗 *Paired!* This chat is now linked to the agent daemon.\n\n"
                                "Send /help to see available commands.",
                                chat_id
                            )
                        continue  # Ignore all other messages until paired

                    # Security: only respond to the paired chat
                    if chat_id != CHAT_ID:
                        continue

                    if text.startswith("/"):
                        response = _handle_command(text, chat_id)
                        if response:
                            send_message(response, chat_id)

                # Handle callback queries (inline keyboard buttons)
                elif "callback_query" in update:
                    cq = update["callback_query"]
                    chat_id = str(cq["message"]["chat"]["id"])

                    if chat_id != CHAT_ID:
                        continue

                    response = _handle_callback(
                        cq["data"],
                        cq["id"]
                    )
                    if response:
                        send_message(response, chat_id)

        except requests.exceptions.Timeout:
            continue  # Normal for long-polling
        except Exception as e:
            print(f"⚠️ Telegram polling error: {e}")
            time.sleep(5)


# ─── Public API ──────────────────────────────────────────────────────

_stop_event = threading.Event()
_threads: list[threading.Thread] = []


def is_configured() -> bool:
    """Check if Telegram bot token is set (chat ID is auto-detected)."""
    return bool(BOT_TOKEN)


def start_bot():
    """Start the Telegram bot threads (polling + approval watcher)."""
    global _stop_event, _threads

    if not is_configured():
        print("ℹ️  Telegram bot not configured (set TELEGRAM_BOT_TOKEN in .env)")
        return False

    _stop_event.clear()

    # Verify the token works
    try:
        resp = requests.get(_api_url("getMe"), timeout=10)
        if resp.ok:
            bot_info = resp.json().get("result", {})
            bot_name = bot_info.get("first_name", "Unknown")
            print(f"🤖 Telegram bot connected: {bot_name} (@{bot_info.get('username', '?')})")
        else:
            print(f"⚠️ Telegram bot auth failed: {resp.text}")
            return False
    except Exception as e:
        print(f"⚠️ Telegram connection failed: {e}")
        return False

    # Start background threads
    poll_thread = threading.Thread(target=_poll_updates, args=(_stop_event,), daemon=True, name="tg-poll")
    watch_thread = threading.Thread(target=_approval_watcher, args=(_stop_event,), daemon=True, name="tg-approval")

    poll_thread.start()
    watch_thread.start()

    _threads = [poll_thread, watch_thread]

    if CHAT_ID:
        send_message("🚀 Agent daemon started. Send /help for commands.")
    else:
        print("   🔗 Telegram bot in pairing mode — send /start to the bot to link your account")
    return True


def stop_bot():
    """Stop the Telegram bot threads."""
    global _stop_event, _threads

    _stop_event.set()
    send_message("🏁 Agent daemon stopped.")

    for t in _threads:
        t.join(timeout=5)
    _threads = []


# ─── Notification Helpers (called by scheduler/tools) ────────────────

def notify_goal_completed(goal_id: int, description: str):
    """Notify the user that a goal was completed."""
    send_message(f"✅ *Goal #{goal_id} completed*\n{description}")


def notify_goal_stuck(goal_id: int, description: str, cycles: int):
    """Notify the user that a goal is stuck."""
    send_message(f"🛑 *Goal #{goal_id} stuck* after {cycles} cycles\n{description}")


def notify_cycle_complete(goal_id: int, outcome: str, cycle_num: int):
    """Brief per-cycle notification."""
    emoji = "✅" if outcome == "SUCCESS" else "❌" if outcome == "FAILURE" else "🔄"
    send_message(f"{emoji} Cycle {cycle_num} for Goal #{goal_id}: {outcome}")


def notify_scheduler_event(event: str):
    """Notify about scheduler lifecycle events."""
    send_message(f"📡 {event}")
