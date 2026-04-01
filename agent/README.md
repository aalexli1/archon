# ⚡ Archon

A self-directed AI agent that autonomously plans, builds, tests, and iterates on software projects. Powered by Gemini, it operates as a persistent daemon — decomposing high-level visions into goal trees, executing them cycle by cycle, and learning from each iteration.

## How It Works

```
┌─────────────────────────────────────────────────────────┐
│                   DAEMON (always-on)                    │
│                                                         │
│   ┌─────────┐    ┌──────────┐    ┌──────────────────┐   │
│   │Scheduler│───▶│  Worker   │───▶│  Gemini LLM      │   │
│   │ (loop)  │    │ (cycle)  │◀───│  + Tool Calling   │   │
│   └────┬────┘    └──────────┘    └──────────────────┘   │
│        │              │                                  │
│        │         ┌────▼─────┐                           │
│        │         │  Tools   │  read/write files,        │
│        │         │          │  run commands, git,        │
│        │         │          │  notify human, ...         │
│        │         └──────────┘                           │
│        │                                                │
│   ┌────▼──────────────────────────────────────────┐     │
│   │              SQLite Memory                     │     │
│   │  • Goal Tree    • Cycle History                │     │
│   │  • Knowledge    • Interjections                │     │
│   └────────────────────────────────────────────────┘     │
└─────────────────────────────────────────────────────────┘
```

**Core loop:**
1. **Scheduler** picks the highest-priority active goal
2. **Worker** builds a fresh LLM context from memory (recent cycles, knowledge, conventions)
3. **Gemini** reasons about the goal and calls tools (read/write files, run commands, git commit)
4. **Memory** stores the cycle result, knowledge gained, and goal status updates
5. **Repeat** — or idle-poll if no goals remain

## Quick Start

### 1. Install

```bash
# Install from source
pip install .

# Or install in editable mode for development
pip install -e ".[all]"

# Install Playwright browsers (needed for visual verification)
python -m playwright install chromium
```

### 2. Configure

Copy the example config and fill in your API key:

```bash
cp agent/.env.example agent/.env
# Edit .env with your GEMINI_API_KEY and AGENT_WORKSPACE
```

| Variable | Required | Default | Description |
|---|---|---|---|
| `GEMINI_API_KEY` | ✅ | — | Your Google AI API key |
| `AGENT_WORKSPACE` | ✅ | `~/agent-workspace` | Target project directory |
| `AGENT_MODEL` | | `gemini-2.5-flash` | Gemini model to use |
| `MAX_DAILY_CYCLES` | | `50` | Daily cycle budget |
| `APPROVAL_TIMEOUT_SECONDS` | | `14400` (4h) | How long to wait for human approval |
| `IDLE_POLL_INTERVAL` | | `60` | Seconds between idle polls |
| `TELEGRAM_BOT_TOKEN` | | — | Telegram bot token (optional) |
| `TELEGRAM_CHAT_ID` | | — | Telegram chat ID (optional) |

### 3. Run

```bash
# Option A: Interactive onboarding (asks about your project)
archon onboard

# Option B: Seed from a vision directly
archon plan "Build a modern glassmorphic Personal Wiki in Next.js"

# Start the daemon
archon run
```

## Commands

| Command | Description |
|---|---|
| `archon run` | Start the daemon (runs forever, idle-polls when no goals) |
| `archon plan "vision"` | Decompose a high-level vision into a goal tree |
| `archon onboard` | Interactive onboarding wizard |
| `archon seed` | Seed a demo goal tree (landing page) |
| `archon status` | Print the current goal tree |
| `archon interject "msg"` | Inject a human override into the next cycle |
| `archon dashboard` | Start the web dashboard on port 8080 |

### CLI Flags

```
--cycles N        Max cycles per burst (0 = unlimited, default: 0)
--model NAME      Gemini model (default: from .env)
--parallel N      Max parallel workers (default: 2)
--delay N         Seconds between cycles (default: 5)
--idle-poll N     Seconds between idle polls (default: 60)
```

## Architecture

### Project Structure

```
archon/
├── pyproject.toml       # Package config + CLI entrypoint
├── LICENSE
├── README.md
└── agent/               # Python package
    ├── __init__.py
    ├── __main__.py      # python -m agent support
    ├── main.py          # CLI entry point, dotenv loading
    ├── scheduler.py     # Daemon loop — goal selection, parallel workers, lifecycle
    ├── worker.py        # Single cycle — builds LLM context, runs tool loop
    ├── memory.py        # SQLite-backed persistence (goals, cycles, knowledge)
    ├── autodream.py     # Memory consolidation (episodic → semantic knowledge)
    ├── skillify.py      # Procedural learning (successful cycles → reusable skills)
    ├── onboarder.py     # Interactive project onboarding wizard
    ├── dashboard.py     # Read-only web dashboard (localhost:8080)
    ├── mcp_client.py    # MCP (Model Context Protocol) client for external tools
    ├── telegram_bot.py  # Telegram integration for remote control
    ├── .env.example     # Configuration template
    ├── tools/           # Modular tool package
    │   ├── __init__.py  # Unified loader + MCP server discovery
    │   ├── base.py      # Shared utilities, safety gating
    │   ├── file_ops.py  # read_file, write_file, patch_file, search_files
    │   ├── git_tools.py # git_commit, git_push, git_diff, git_checkout, ...
    │   ├── goals.py     # add_goal, complete_goal, list_goals, dependencies
    │   ├── skills.py    # save_skill, list_skills, read_skill, run_skill
    │   ├── system.py    # run_command, start_process, stop_process
    │   └── visual.py    # screenshot, visual_verify (Playwright CLI)
    ├── dashboard_assets/
    │   └── index.html
    └── default_skills/
        ├── git-hygiene/
        ├── python-linter/
        ├── web-metrics/
        └── web-ui-testing/
```

### Memory (SQLite)

The agent stores all state in `<workspace>/.agent/agent.db`:

- **`goals`** — Goal tree (north star → sub-goals) with status, priority, and dependency tracking
- **`cycles`** — Episodic log of every cycle (what was observed, decided, changed, tested)
- **`knowledge`** — Distilled learnings the agent carries across cycles (e.g., "this project uses Tailwind v4")
- **`interjections`** — Human overrides injected between cycles

### Tool Levels

Tools are tiered by risk:

| Level | Tools | Description |
|---|---|---|
| 0 | `read_file`, `read_dir`, `list_goals`, ... | Read-only, always safe |
| 1 | `write_file`, `run_command`, `git_commit`, ... | Mutating, sandboxed to workspace |
| 2 | `git_push` | Production-facing, requires extra caution |
| 3 | `notify_human` | Blocks for human approval via file-based flow |

### Safety Guardrails

- **Blast radius limit**: Git commits fail if > 5 files are staged
- **Daily cycle budget**: Configurable cap prevents runaway loops
- **Stuck detection**: Goals that fail 3 times trigger autonomous re-planning; 6 failures → permanently marked STUCK
- **Pause file**: Create `.agent_pause` in the workspace to freeze the daemon
- **Signal handling**: `SIGTERM` / `SIGINT` → graceful shutdown

### Extensibility

- **Skills**: Markdown-defined reusable procedures in `.agent/skills/`
- **Plugins**: Drop a `.py` file in `.agent/plugins/` to register new tools dynamically
- **MCP Servers**: Configure external tool servers in `.agent/mcp.json`

## Human-in-the-Loop

The agent communicates with humans through:

1. **Level 3 notifications** → Writes `pending_approval.json`, polls for `approval_response.json`
2. **Interjections** → `archon interject "focus on auth instead"`
3. **Pause/Resume** → `touch .agent_pause` / `rm .agent_pause`
4. **Status dashboard** → `archon dashboard` (localhost:8080)
5. **Telegram bot** → Set `TELEGRAM_BOT_TOKEN` in `.env`

## Example Session

```bash
# Set up a new project
export AGENT_WORKSPACE=~/my-wiki
archon plan "Build a modern glassmorphic Personal Wiki in Next.js"

# The agent decomposes this into sub-goals:
#   #1 [HIGH] Build a modern glassmorphic Personal Wiki...
#     #2 [HIGH] Set up Next.js project structure
#     #3 [HIGH] Design glassmorphic UI components
#     #4 [HIGH] Develop wiki page display
#     #5 [HIGH] Implement navigation
#     #6 [MEDIUM] Add search functionality

# Start the daemon — it will work through goals autonomously
archon run

# Check progress anytime
archon status

# Override priorities mid-run
archon interject "Skip search, focus on the editor"
```

## License

MIT
