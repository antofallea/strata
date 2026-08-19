"""One SQLite file per immutable case definition."""

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone


class StaleRevision(RuntimeError):
    """Another writer moved the branch since it was read."""


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError("expected text of length 1–256")
    return value


_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    id INTEGER PRIMARY KEY CHECK(id=1),
    model TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    revision INTEGER PRIMARY KEY,
    parent INTEGER REFERENCES events,
    recorded TEXT NOT NULL,
    source TEXT NOT NULL,
    probe TEXT,
    answer INTEGER,
    retracts INTEGER REFERENCES events,
    CHECK ((probe IS NOT NULL AND answer IS NOT NULL AND answer IN (0,1) AND retracts IS NULL)
        OR (probe IS NULL AND answer IS NULL AND retracts IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS branches (
    name TEXT PRIMARY KEY,
    tip INTEGER REFERENCES events
);
"""


@dataclass(frozen=True)
class Event:
    revision: int
    parent: int
    recorded: str
    source: str
    probe: str | None
    answer: bool | None
    retracts: int | None


class Ledger:
    def __init__(self, path, model: str):
        self.db = sqlite3.connect(path, isolation_level=None)
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.executescript(_SCHEMA)
            with self._transaction():
                self.db.execute("INSERT OR IGNORE INTO meta VALUES (1, ?)", (_text(model),))
                if self.db.execute("SELECT model FROM meta").fetchone()[0] != model:
                    raise ValueError("ledger belongs to another model")
                self.db.execute("INSERT OR IGNORE INTO branches VALUES ('main', NULL)")
        except BaseException:
            self.close()
            raise

    @contextmanager
    def _transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def head(self, branch="main") -> int:
        row = self.db.execute("SELECT tip FROM branches WHERE name=?", (_text(branch),)).fetchone()
        if row is None:
            raise ValueError(f"unknown branch: {branch}")
        return row[0] or 0

    def branches(self):
        return dict(self.db.execute("SELECT name, coalesce(tip,0) FROM branches ORDER BY name"))

    def _append(self, branch, expected, source, probe=None, answer=None, retracts=None):
        if type(expected) is not int or expected < 0:
            raise ValueError("expected a nonnegative revision")
        with self._transaction():
            if self.head(branch) != expected:
                raise StaleRevision(f"{branch} has advanced, reload before writing")
            now = datetime.now(timezone.utc).isoformat()
            row = self.db.execute(
                "INSERT INTO events(parent,recorded,source,probe,answer,retracts) VALUES(?,?,?,?,?,?)",
                (expected or None, now, _text(source), probe, answer, retracts),
            )
            self.db.execute("UPDATE branches SET tip=? WHERE name=?", (row.lastrowid, branch))
            return row.lastrowid

    def observe(self, probe, answer, *, source, expected, branch="main"):
        if type(answer) is not bool:
            raise ValueError("expected a Boolean reading")
        return self._append(branch, expected, source, _text(probe), answer)

    def _check(self, revision):
        if type(revision) is not int or not 0 <= revision < 2**63:
            raise ValueError("invalid revision")
        if revision and not self.db.execute(
            "SELECT 1 FROM events WHERE revision=?", (revision,)
        ).fetchone():
            raise ValueError(f"unknown revision: {revision}")

    def fork(self, name, revision):
        """Share an existing prefix. The new branch points at its last event."""
        with self._transaction():
            self._check(revision)
            if _text(name) in self.branches():
                raise ValueError(f"branch already exists: {name}")
            self.db.execute("INSERT INTO branches VALUES (?,?)", (name, revision or None))

    def history(self, revision) -> tuple[Event, ...]:
        """Read only the ancestry of a revision, in recording order."""
        self._check(revision)
        rows = self.db.execute("""
            WITH RECURSIVE path AS (
                SELECT * FROM events WHERE revision=?
                UNION ALL
                SELECT e.* FROM events e JOIN path p ON p.parent=e.revision
            ) SELECT * FROM path ORDER BY revision
        """, (revision,))
        return tuple(Event(seq, parent or 0, timestamp, source, probe,
                           None if answer is None else bool(answer), target)
                     for seq, parent, timestamp, source, probe, answer, target in rows)

    def active(self, revision) -> tuple[Event, ...]:
        path = self.history(revision)
        withdrawn = {r.retracts for r in path if r.retracts is not None}
        return tuple(r for r in path if r.probe is not None and r.revision not in withdrawn)

    def retract(self, target, *, source, expected, branch="main"):
        # Ancestry at an immutable revision cannot change. _append rechecks the head.
        if type(target) is not int or target not in {e.revision for e in self.active(expected)}:
            raise ValueError(f"observation {target} is not active on this path")
        return self._append(branch, expected, source, retracts=target)

    def diff(self, before, after):
        left = {event.revision for event in self.active(before)}
        right = {event.revision for event in self.active(after)}
        return {"added": sorted(right - left), "removed": sorted(left - right)}
