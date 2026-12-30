"""Durable browser suites and their latest portable decisions."""

import json
import sqlite3
import time
from contextlib import closing

MAX_SUITES = 2000
RETENTION_SECONDS = 30 * 24 * 60 * 60
MAX_RECEIPT_BYTES = 64 * 1024
MAX_REVISION = (1 << 53) - 1  # Largest integer browsers can represent exactly.


class SuiteFull(Exception):
    """All active suites contain a decision or own a legacy receipt."""


class SuiteUnavailable(Exception):
    """The session is unknown or expired."""


class StaleRevision(Exception):
    """A newer action already changed the suite."""


def check_deadline(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


class SuiteStore:
    """Store suites in a database already initialized by ReceiptStore."""

    def __init__(self, path):
        self.path = path
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS suites_v2 "
                "(session TEXT PRIMARY KEY, revision INTEGER NOT NULL, touched REAL NOT NULL)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS suite_expiry_v2 ON suites_v2(touched)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS decisions_v2 ("
                "session TEXT PRIMARY KEY REFERENCES suites_v2(session) ON DELETE CASCADE, "
                "body TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TRIGGER IF NOT EXISTS suite_legacy_receipt_expiry_v2 "
                "AFTER DELETE ON receipts BEGIN "
                "DELETE FROM suites_v2 WHERE session=OLD.session AND revision=-1 "
                "AND NOT EXISTS (SELECT 1 FROM receipts WHERE session=OLD.session); END"
            )

    def _connect(self, timeout=2):
        db = sqlite3.connect(self.path, timeout=timeout)
        try:
            db.execute("PRAGMA foreign_keys=ON")
        except sqlite3.Error:
            db.close()
            raise
        return db

    @staticmethod
    def protect_legacy_enrollment(db, session):
        # A v1 run with an unrecognized cookie can still save a receipt. Keep that
        # cookie ineligible for legacy enrollment so it cannot revive an evicted suite.
        db.execute(
            "INSERT OR IGNORE INTO suites_v2 "
            "SELECT ?, -1, ? WHERE NOT EXISTS (SELECT 1 FROM receipts WHERE session=?)",
            (session, float("-inf"), session),
        )

    @staticmethod
    def _read(db, session, now):
        row = db.execute(
            "SELECT revision, body FROM suites_v2 LEFT JOIN decisions_v2 USING (session) "
            "WHERE session=? AND touched>?",
            (session, now - RETENTION_SECONDS),
        ).fetchone()
        if row is None:
            raise SuiteUnavailable
        if row[1] is None:
            return row[0], None
        try:
            receipt = json.loads(row[1])
        except RecursionError as exc:
            raise ValueError("Invalid stored decision") from exc
        if not isinstance(receipt, dict) or receipt.get("version") != 2:
            raise ValueError("Invalid stored decision")
        return row[0], receipt

    def open(self, session, fresh_session):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            try:
                state = self._read(db, session, now)
            except SuiteUnavailable:
                cutoff = now - RETENTION_SECONDS
                # A v1 browser can keep its cookie on its first v2 visit. Retain expired
                # ownership markers while a v1 receipt could otherwise enroll that cookie again.
                legacy = db.execute(
                    "SELECT 1 FROM receipts WHERE session=? AND NOT EXISTS "
                    "(SELECT 1 FROM suites_v2 WHERE session=?) LIMIT 1",
                    (session, session),
                ).fetchone()
                db.execute(
                    "DELETE FROM decisions_v2 WHERE session IN "
                    "(SELECT session FROM suites_v2 WHERE touched<=?)",
                    (cutoff,),
                )
                db.execute(
                    "DELETE FROM suites_v2 WHERE touched<=? AND NOT EXISTS "
                    "(SELECT 1 FROM receipts WHERE receipts.session=suites_v2.session)",
                    (cutoff,),
                )
                if (
                    db.execute(
                        "SELECT COUNT(*) FROM suites_v2 WHERE touched>?", (cutoff,)
                    ).fetchone()[0]
                    >= MAX_SUITES
                ):
                    evicted = db.execute(
                        "DELETE FROM suites_v2 WHERE session=("
                        "SELECT session FROM suites_v2 WHERE touched>? "
                        "AND NOT EXISTS (SELECT 1 FROM decisions_v2 "
                        "WHERE decisions_v2.session=suites_v2.session) "
                        "AND NOT EXISTS (SELECT 1 FROM receipts "
                        "WHERE receipts.session=suites_v2.session) "
                        "ORDER BY touched, session LIMIT 1)",
                        (cutoff,),
                    )
                    if not evicted.rowcount:
                        raise SuiteFull from None
                owner = session if legacy else fresh_session
                db.execute("INSERT INTO suites_v2 VALUES (?, 0, ?)", (owner, now))
                return not legacy, (0, None)
            db.execute("UPDATE suites_v2 SET touched=? WHERE session=?", (now, session))
            return False, state

    def read(self, session, expected, deadline):
        with closing(self._connect(min(2, check_deadline(deadline)))) as db:
            revision, receipt = self._read(db, session, time.time())
            check_deadline(deadline)
            if revision != expected:
                raise StaleRevision
            return receipt

    def save(self, session, expected, receipt, deadline):
        body = None
        if receipt is not None:
            body = json.dumps(receipt, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            if len(body.encode("utf-8")) > MAX_RECEIPT_BYTES:
                raise ValueError("Receipt exceeds its size limit")
        with closing(self._connect(min(2, check_deadline(deadline)))) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check_deadline(deadline)
            now = time.time()
            updated = db.execute(
                "UPDATE suites_v2 SET revision=revision+1, touched=? "
                "WHERE session=? AND revision=? AND touched>?",
                (now, session, expected, now - RETENTION_SECONDS),
            )
            if not updated.rowcount:
                self._read(db, session, now)
                raise StaleRevision
            if body is None:
                # Preserve the new revision for as long as the suite remains available.
                db.execute("DELETE FROM decisions_v2 WHERE session=?", (session,))
            else:
                db.execute(
                    "INSERT INTO decisions_v2 VALUES (?, ?) "
                    "ON CONFLICT(session) DO UPDATE SET body=excluded.body",
                    (session, body),
                )
            check_deadline(deadline)
