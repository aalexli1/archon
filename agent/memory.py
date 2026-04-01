"""
Memory: SQLite-backed persistent store for the autonomous cycle agent.

Three tables:
  - cycles: Episodic memory (raw log of every cycle)
  - goals: Goal tree (north star → sub-goals)
  - knowledge: Product Knowledge Codex (distilled learnings)
"""

import sqlite3
import json
import os
from datetime import datetime
from typing import Optional


def _default_db_path():
    workspace = os.environ.get("AGENT_WORKSPACE", "")
    if workspace:
        agent_dir = os.path.join(workspace, ".agent")
        os.makedirs(agent_dir, exist_ok=True)
        return os.path.join(agent_dir, "agent.db")
    return os.path.join(os.path.dirname(__file__), "agent.db")

DB_PATH = os.environ.get("AGENT_DB_PATH", _default_db_path())


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """Create tables if they don't exist."""
    conn = _get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS cycles (
            cycle_id        INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp       TEXT NOT NULL,
            sub_goal_id     INTEGER,
            observation     TEXT,
            decision        TEXT,
            hypothesis      TEXT,
            changes_made    TEXT,
            test_results    TEXT,
            deployed        INTEGER DEFAULT 0,
            metric_before   REAL,
            metric_after    REAL,
            outcome         TEXT CHECK(outcome IN ('SUCCESS','FAILURE','INCONCLUSIVE','ROLLED_BACK','STUCK')),
            learnings       TEXT
        );

        CREATE TABLE IF NOT EXISTS goals (
            goal_id         INTEGER PRIMARY KEY AUTOINCREMENT,
            parent_goal_id  INTEGER,
            description     TEXT NOT NULL,
            success_metric  TEXT,
            estimated_impact TEXT CHECK(estimated_impact IN ('HIGH','MEDIUM','LOW')),
            status          TEXT CHECK(status IN ('NOT_STARTED','IN_PROGRESS','COMPLETED','ABANDONED')) DEFAULT 'NOT_STARTED',
            cycles_attempted INTEGER DEFAULT 0,
            metric_delta    REAL DEFAULT 0.0,
            file_paths      TEXT,
            why             TEXT,
            deliverable     TEXT,
            FOREIGN KEY (parent_goal_id) REFERENCES goals(goal_id)
        );

        CREATE TABLE IF NOT EXISTS knowledge (
            insight_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp       TEXT NOT NULL,
            category        TEXT CHECK(category IN ('CODEBASE','USER_BEHAVIOR','INFRASTRUCTURE','STRATEGY')),
            entity          TEXT,
            finding         TEXT NOT NULL,
            recommendation  TEXT,
            confidence      TEXT CHECK(confidence IN ('HIGH','MEDIUM','LOW')),
            evidence_cycles TEXT
        );

        CREATE TABLE IF NOT EXISTS goal_dependencies (
            goal_id         INTEGER,
            depends_on_id   INTEGER,
            reason          TEXT,
            PRIMARY KEY (goal_id, depends_on_id),
            FOREIGN KEY (goal_id) REFERENCES goals(goal_id),
            FOREIGN KEY (depends_on_id) REFERENCES goals(goal_id)
        );

        CREATE TABLE IF NOT EXISTS interjections (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp       TEXT NOT NULL,
            message         TEXT NOT NULL,
            processed       INTEGER DEFAULT 0
        );
    """)
    conn.commit()
    
    # Migrations for existing tables
    import sqlite3
    try:
        conn.execute("ALTER TABLE goals ADD COLUMN why TEXT")
    except sqlite3.OperationalError:
        pass  # Column already exists
    try:
        conn.execute("ALTER TABLE goals ADD COLUMN deliverable TEXT")
    except sqlite3.OperationalError:
        pass  # Column already exists
    try:
        conn.execute("ALTER TABLE cycles ADD COLUMN tokens_used INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass  # Column already exists
        
    conn.commit()
    conn.close()


# ─── Goal Tree ───────────────────────────────────────────────────────

def add_goal(description: str, success_metric: str = "",
             estimated_impact: str = "MEDIUM", parent_goal_id: Optional[int] = None,
             file_paths: Optional[list] = None, why: str = "", deliverable: str = "") -> int:
    conn = _get_conn()
    cur = conn.execute(
        "INSERT INTO goals (parent_goal_id, description, success_metric, estimated_impact, file_paths, why, deliverable) VALUES (?,?,?,?,?,?,?)",
        (parent_goal_id, description, success_metric, estimated_impact,
         json.dumps(file_paths or []), why, deliverable)
    )
    conn.commit()
    goal_id = cur.lastrowid
    conn.close()
    return goal_id


def get_goal_tree() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM goals ORDER BY goal_id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_active_goals() -> list[dict]:
    """Get active sub-goals (not the north star) that are not blocked."""
    conn = _get_conn()
    rows = conn.execute("""
        SELECT * FROM goals g
        WHERE status IN ('NOT_STARTED', 'IN_PROGRESS')
        AND parent_goal_id IS NOT NULL
        AND NOT EXISTS (
            SELECT 1 FROM goal_dependencies gd
            JOIN goals g2 ON gd.depends_on_id = g2.goal_id
            WHERE gd.goal_id = g.goal_id AND g2.status != 'COMPLETED'
        )
        ORDER BY
        CASE estimated_impact WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 END
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_goal(goal_id: int, **kwargs):
    conn = _get_conn()
    for key, value in kwargs.items():
        conn.execute(f"UPDATE goals SET {key} = ? WHERE goal_id = ?", (value, goal_id))
    conn.commit()
    conn.close()


def add_dependency(goal_id: int, depends_on_id: int, reason: str = ""):
    conn = _get_conn()
    conn.execute(
        "INSERT OR IGNORE INTO goal_dependencies (goal_id, depends_on_id, reason) VALUES (?, ?, ?)",
        (goal_id, depends_on_id, reason)
    )
    conn.commit()
    conn.close()


def get_blocked_goals(depends_on_id: int) -> list[dict]:
    """Get goals that are blocked by the given goal ID."""
    conn = _get_conn()
    rows = conn.execute("""
        SELECT g.*, gd.reason FROM goals g
        JOIN goal_dependencies gd ON g.goal_id = gd.goal_id
        WHERE gd.depends_on_id = ?
    """, (depends_on_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Cycles ──────────────────────────────────────────────────────────

def log_cycle(sub_goal_id: int, observation: str, decision: str,
              hypothesis: str, changes_made: str, test_results: str,
              deployed: bool, metric_before: float, metric_after: float,
              outcome: str, learnings: str, tokens_used: int = 0) -> int:
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO cycles
           (timestamp, sub_goal_id, observation, decision, hypothesis,
            changes_made, test_results, deployed, metric_before, metric_after,
            outcome, learnings, tokens_used)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (datetime.utcnow().isoformat(), sub_goal_id, observation, decision,
         hypothesis, changes_made, test_results, int(deployed),
         metric_before, metric_after, outcome, learnings, tokens_used)
    )
    conn.commit()
    cycle_id = cur.lastrowid
    conn.close()

    # Increment cycles_attempted on the goal
    conn2 = _get_conn()
    conn2.execute("UPDATE goals SET cycles_attempted = cycles_attempted + 1 WHERE goal_id = ?",
                  (sub_goal_id,))
    conn2.commit()
    conn2.close()
    return cycle_id


def get_recent_cycles(sub_goal_id: int, limit: int = 5) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM cycles WHERE sub_goal_id = ? ORDER BY cycle_id DESC LIMIT ?",
        (sub_goal_id, limit)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_daily_cycle_count() -> int:
    """Get the number of cycles run today."""
    conn = _get_conn()
    # SQL date() function compares only the YYYY-MM-DD part!
    row = conn.execute("SELECT COUNT(*) FROM cycles WHERE date(timestamp) = date('now')").fetchone()
    count = row[0] if row else 0
    conn.close()
    return count


def get_all_cycles(limit: int = 20) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM cycles ORDER BY cycle_id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Knowledge Codex ─────────────────────────────────────────────────

def add_knowledge(category: str, entity: str, finding: str,
                  recommendation: str = "", confidence: str = "MEDIUM",
                  evidence_cycles: Optional[list[int]] = None) -> int:
    # Normalize category to valid values
    category_map = {
        "CODEBASE": "CODEBASE", "CODE": "CODEBASE", "TECHNICAL": "CODEBASE",
        "USER_BEHAVIOR": "USER_BEHAVIOR", "USER": "USER_BEHAVIOR", "UX": "USER_BEHAVIOR",
        "CONVERSION": "USER_BEHAVIOR", "ENGAGEMENT": "USER_BEHAVIOR",
        "INFRASTRUCTURE": "INFRASTRUCTURE", "INFRA": "INFRASTRUCTURE", "DEVOPS": "INFRASTRUCTURE",
        "STRATEGY": "STRATEGY", "PRODUCT": "STRATEGY", "BUSINESS": "STRATEGY",
        "DESIGN": "USER_BEHAVIOR", "SEO": "STRATEGY", "PERFORMANCE": "INFRASTRUCTURE",
    }
    normalized = category_map.get(str(category).upper(), "STRATEGY")
    # Normalize confidence
    confidence = str(confidence).upper()
    if confidence not in ("HIGH", "MEDIUM", "LOW"):
        confidence = "MEDIUM"
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO knowledge
           (timestamp, category, entity, finding, recommendation, confidence, evidence_cycles)
           VALUES (?,?,?,?,?,?,?)""",
        (datetime.utcnow().isoformat(), normalized, entity, finding,
         recommendation, confidence, json.dumps(evidence_cycles or []))
    )
    conn.commit()
    kid = cur.lastrowid
    conn.close()
    return kid


def get_knowledge(category: Optional[str] = None, limit: int = 20) -> list[dict]:
    conn = _get_conn()
    if category:
        rows = conn.execute(
            "SELECT * FROM knowledge WHERE category = ? ORDER BY insight_id DESC LIMIT ?",
            (category, limit)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM knowledge ORDER BY insight_id DESC LIMIT ?", (limit,)
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Human Interjections ─────────────────────────────────────────────

def add_interjection(message: str):
    conn = _get_conn()
    conn.execute(
        "INSERT INTO interjections (timestamp, message) VALUES (?, ?)",
        (datetime.utcnow().isoformat(), message)
    )
    conn.commit()
    conn.close()


def get_pending_interjections() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM interjections WHERE processed = 0 ORDER BY id"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def mark_interjection_processed(interjection_id: int):
    conn = _get_conn()
    conn.execute("UPDATE interjections SET processed = 1 WHERE id = ?", (interjection_id,))
    conn.commit()
    conn.close()



