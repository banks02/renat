"""SQLite run store, state machine and single-run lock (spec §11, §15)."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

TERMINAL = {
    "REVIVED", "PARTIALLY_RECOVERED", "NOT_RECOVERED", "ALREADY_HEALTHY", "UNSUPPORTED",
    "NEEDS_OWNER_INPUT", "BLOCKED_INFRA", "MODEL_ERROR", "CANCELLED", "BUDGET_EXHAUSTED",
}

# Allowed transitions. Only the controller calls transition().
TRANSITIONS = {
    "CREATED": {"DISCOVERED", "APPROVED"},
    "DISCOVERED": {"APPROVED"},
    "APPROVED": {"SOURCE_PINNED"},
    "SOURCE_PINNED": {"BASELINE_RUNNING"},
    "BASELINE_RUNNING": {"BASELINE_FAILED", "ALREADY_HEALTHY"},
    "BASELINE_FAILED": {"PLAN_READY"},
    "PLAN_READY": {"REPAIRING"},
    "REPAIRING": {"VERIFYING", "ROLLBACK"},
    "VERIFYING": {"REVIVED", "PARTIALLY_RECOVERED", "NOT_RECOVERED", "ROLLBACK"},
    "ROLLBACK": {"PLAN_READY", "NOT_RECOVERED"},
}
UNIVERSAL_EXITS = {"UNSUPPORTED", "NEEDS_OWNER_INPUT", "BLOCKED_INFRA", "MODEL_ERROR",
                   "CANCELLED", "BUDGET_EXHAUSTED", "NOT_RECOVERED"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, repo_id TEXT, commit_sha TEXT, status TEXT,
  created_at TEXT, budget TEXT, checkpoint_id TEXT);
CREATE TABLE IF NOT EXISTS attempts(run_id TEXT, attempt_no INTEGER, patch_hash TEXT, status TEXT,
  started_at TEXT, finished_at TEXT, PRIMARY KEY(run_id, attempt_no));
CREATE TABLE IF NOT EXISTS checks(run_id TEXT, attempt_no INTEGER, check_id TEXT, phase TEXT, argv_json TEXT,
  exit_code INTEGER, duration_ms INTEGER, log_path TEXT, log_sha256 TEXT);
CREATE TABLE IF NOT EXISTS events(event_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, attempt_no INTEGER,
  type TEXT, timestamp TEXT, payload_json TEXT, idem_key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS artifacts(run_id TEXT, kind TEXT, path TEXT, sha256 TEXT);
CREATE TABLE IF NOT EXISTS locks(name TEXT PRIMARY KEY, run_id TEXT, acquired_at TEXT);
CREATE TABLE IF NOT EXISTS intents(run_id TEXT, attempt_no INTEGER, op TEXT, target TEXT, checkpoint_id TEXT,
  created_at TEXT, resolved TEXT);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class StateError(RuntimeError):
    pass


class Store:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(db_path), isolation_level=None, timeout=10, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # -- runs -----------------------------------------------------------
    def create_run(self, repo_id: str, commit_sha: str, budget: dict) -> str:
        run_id = str(uuid.uuid4())
        self.db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                        (run_id, repo_id, commit_sha, "CREATED", utcnow(), json.dumps(budget), None))
        self.event(run_id, 0, "STATE", {"to": "CREATED"}, idem=f"{run_id}:CREATED")
        return run_id

    def run(self, run_id: str) -> dict:
        row = self.db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            raise StateError(f"unknown run {run_id}")
        return dict(row)

    def runs(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM runs ORDER BY created_at DESC")]

    def transition(self, run_id: str, to: str, payload: dict | None = None) -> None:
        cur = self.run(run_id)["status"]
        if cur in TERMINAL:
            raise StateError(f"run {run_id} already terminal ({cur})")
        allowed = TRANSITIONS.get(cur, set()) | UNIVERSAL_EXITS
        if to not in allowed:
            raise StateError(f"illegal transition {cur} -> {to}")
        n = self.db.execute("SELECT COUNT(*) FROM events WHERE run_id=? AND type='STATE'", (run_id,)).fetchone()[0]
        # Persist state before any external operation that follows.
        self.db.execute("UPDATE runs SET status=? WHERE run_id=?", (to, run_id))
        self.event(run_id, None, "STATE", {"from": cur, "to": to, **(payload or {})}, idem=f"{run_id}:{n}:{to}")

    def set_checkpoint(self, run_id: str, checkpoint_id: str | None) -> None:
        self.db.execute("UPDATE runs SET checkpoint_id=? WHERE run_id=?", (checkpoint_id, run_id))

    # -- events ---------------------------------------------------------
    def event(self, run_id: str, attempt_no, type_: str, payload: dict, idem: str | None = None) -> int:
        idem = idem or str(uuid.uuid4())
        try:
            cur = self.db.execute(
                "INSERT INTO events(run_id, attempt_no, type, timestamp, payload_json, idem_key) VALUES(?,?,?,?,?,?)",
                (run_id, attempt_no, type_, utcnow(), json.dumps(payload, sort_keys=True), idem))
            return cur.lastrowid
        except sqlite3.IntegrityError:
            raise StateError(f"duplicate idempotency key {idem}")

    def events(self, run_id: str, after: int = 0) -> list[dict]:
        rows = self.db.execute("SELECT * FROM events WHERE run_id=? AND event_id>? ORDER BY event_id",
                               (run_id, after))
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json"))
            out.append(d)
        return out

    # -- attempts / checks / artifacts ---------------------------------
    def start_attempt(self, run_id: str, attempt_no: int) -> None:
        self.db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,?)",
                        (run_id, attempt_no, None, "RUNNING", utcnow(), None))

    def finish_attempt(self, run_id: str, attempt_no: int, status: str, patch_hash: str | None) -> None:
        self.db.execute("UPDATE attempts SET status=?, patch_hash=?, finished_at=? WHERE run_id=? AND attempt_no=?",
                        (status, patch_hash, utcnow(), run_id, attempt_no))

    def attempts(self, run_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM attempts WHERE run_id=? ORDER BY attempt_no", (run_id,))]

    def add_check(self, run_id, attempt_no, check_id, phase, argv, exit_code, duration_ms, log_path, log_sha):
        self.db.execute("INSERT INTO checks VALUES(?,?,?,?,?,?,?,?,?)",
                        (run_id, attempt_no, check_id, phase, json.dumps(argv), exit_code, duration_ms,
                         str(log_path), log_sha))

    def checks(self, run_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM checks WHERE run_id=? ORDER BY rowid", (run_id,))]

    def add_artifact(self, run_id, kind, path, sha):
        self.db.execute("INSERT INTO artifacts VALUES(?,?,?,?)", (run_id, kind, str(path), sha))

    def artifacts(self, run_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM artifacts WHERE run_id=?", (run_id,))]

    # -- lock & intents (spec §14) -------------------------------------
    def acquire_lock(self, run_id: str, name: str = "active-run") -> None:
        try:
            self.db.execute("INSERT INTO locks VALUES(?,?,?)", (name, run_id, utcnow()))
        except sqlite3.IntegrityError:
            holder = self.db.execute("SELECT run_id FROM locks WHERE name=?", (name,)).fetchone()[0]
            raise StateError(f"another run holds the lock: {holder}")

    def release_lock(self, run_id: str, name: str = "active-run") -> None:
        self.db.execute("DELETE FROM locks WHERE name=? AND run_id=?", (name, run_id))

    def reconcile_stale(self, alive=lambda run_id: False) -> list[str]:
        """Startup reconcile (audit m): a run left non-terminal by a crashed controller whose process is gone
        is marked BLOCKED_INFRA and its lock released. Worker-side cleanup is reported, not assumed."""
        fixed = []
        for r in self.runs():
            rid = r["run_id"]
            if r["status"] not in TERMINAL and not alive(rid):
                self.db.execute("UPDATE runs SET status=? WHERE run_id=?", ("BLOCKED_INFRA", rid))
                self.event(rid, None, "RECONCILED", {"msg": f"controller gone while {r['status']}; marked "
                           "BLOCKED_INFRA on startup reconcile", "from": r["status"],
                           "unresolved_intents": [i for i in self.unresolved_intents() if i["run_id"] == rid]})
                self.release_lock(rid)
                fixed.append(rid)
        return fixed

    def lock_holder(self, name: str = "active-run") -> str | None:
        row = self.db.execute("SELECT run_id FROM locks WHERE name=?", (name,)).fetchone()
        return row[0] if row else None

    def record_intent(self, run_id, attempt_no, op, target, checkpoint_id) -> int:
        cur = self.db.execute("INSERT INTO intents VALUES(?,?,?,?,?,?,?)",
                              (run_id, attempt_no, op, target, checkpoint_id, utcnow(), None))
        return cur.lastrowid

    def resolve_intent(self, rowid: int, outcome: str) -> None:
        self.db.execute("UPDATE intents SET resolved=? WHERE rowid=?", (outcome, rowid))

    def unresolved_intents(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT rowid, * FROM intents WHERE resolved IS NULL")]
