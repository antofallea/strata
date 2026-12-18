# STRATA

A branching journal of Boolean measurements for Python 3.11+. SQLite is the
only storage engine. A file belongs to one caller-supplied model identifier.
A revision is an immutable observation or retraction. Branches point to revisions.
Forking shares the previous events.

## Walkthrough

```pycon
>>> from strata import Ledger
>>> log = Ledger(":memory:", "echo-1")
>>> one = log.observe("ping", True, source="sonar", expected=0)
>>> log.fork("alternate", one)
>>> two = log.retract(one, source="review", expected=one, branch="alternate")
>>> log.diff(one, two)
{'added': [], 'removed': [1]}
>>> log.active(log.head("main"))[0].answer
True
>>> log.active(log.head("alternate"))
()
>>> log.close()

```

Use a file path for persistence. The initial branch is `main`, with revision 0
for the empty timeline. Read an immutable snapshot with `history(revision)` or
`active(revision)`. Pass its revision to the next write as `expected`.
A competing writer raises `StaleRevision`. Review the new evidence before retrying.

## Limits

Local trusted files only. A transaction checks the branch tip and appends the
new event atomically. An observation can only be withdrawn along its own ancestry.
History scans are linear in the length of the path. Recording time uses the
system UTC clock. Source names are supplied by the caller. Anyone with direct
write access to SQLite can change the file. There is no remote replication or
source authentication.

Run `python3 -m unittest discover -v` and `python3 -m doctest README.md`.
Install with `python3 -m pip install .`.
