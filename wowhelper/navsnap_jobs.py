"""Coalesce automatic refresh requests per map without holding the full-map lock."""
from contextlib import closing, contextmanager
import os
import sqlite3
import time
import traceback
import uuid


def _begin_write(db, check):
    if check is None:
        db.execute("BEGIN IMMEDIATE")
        return
    # A foreground order may be cancelled while another writer owns this
    # database. Only acquiring the transaction can be retried: the body may
    # have launched a worker and must run exactly once.
    check()
    timeout_ms = db.execute("PRAGMA busy_timeout").fetchone()[0]
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        remaining_ms = max(0, round((deadline - time.monotonic()) * 1000))
        db.execute("PRAGMA busy_timeout = %d" % min(100, remaining_ms))
        try:
            db.execute("BEGIN IMMEDIATE")
            break
        except sqlite3.OperationalError as exc:
            # Python 3.10 exposes the SQLite error message, not its error code.
            if str(exc) != "database is locked":
                raise
            check()
            if time.monotonic() >= deadline:
                raise
    db.execute("PRAGMA busy_timeout = %d" % timeout_ms)


@contextmanager
def _transaction(cache, check=None):
    os.makedirs(cache, exist_ok=True)
    with closing(sqlite3.connect(os.path.join(cache, "refresh_jobs.sqlite3"))) as db, db:
        _begin_write(db, check)
        db.execute("""CREATE TABLE IF NOT EXISTS job (
                   id INTEGER PRIMARY KEY CHECK(id=1), token TEXT, pid INTEGER, born REAL,
                   revision INTEGER, parent INTEGER, parent_born REAL, incremental INTEGER, full_build INTEGER)""")
        yield db


def _running(pid, born):
    import psutil
    try:
        process = psutil.Process(pid)
        return process.create_time() == born and process.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def request(cache, launch, check=None):
    """Return the pid of a newly launched worker, or None if one already owns the request."""
    import psutil
    parent = psutil.Process()
    options = (int(os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1"),
               int(os.environ.get("NAVMAP_FULL_BUILD") == "1"))
    with _transaction(cache, check) as db:
        if check is not None:
            check()  # A stop may have arrived while the request waited for the transaction.
        row = db.execute("SELECT pid, born FROM job").fetchone()
        if row and _running(*row):
            db.execute("UPDATE job SET revision=revision+1, parent=?, parent_born=?, incremental=?, full_build=?",
                       (parent.pid, parent.create_time(), *options))
            return None
        token = uuid.uuid4().hex
        pid = launch(token)
        born = psutil.Process(pid).create_time()
        db.execute("INSERT OR REPLACE INTO job VALUES (1, ?, ?, ?, 1, ?, ?, ?, ?)",
                   (token, pid, born, parent.pid, parent.create_time(), *options))
        return pid


def run(cache, token, refresh, between_passes):
    """Take the latest request, retire atomically, and recheck any order that ended during refresh."""
    key = (token, os.getpid())
    completed = None
    rc = 0
    while True:
        with _transaction(cache) as db:
            row = db.execute("SELECT revision, parent, parent_born, incremental, full_build "
                             "FROM job WHERE token=? AND pid=?", key).fetchone()
            if row is None:
                return rc
            if row[0] == completed:
                db.execute("DELETE FROM job WHERE token=? AND pid=?", key)
                return rc
        if completed is not None:
            between_passes()
        completed, parent, born, incremental, full_build = row
        try:
            rc = refresh(parent, born, incremental, full_build)
        except Exception:
            with _transaction(cache) as db:
                removed = db.execute("DELETE FROM job WHERE token=? AND pid=? AND revision=?",
                                     (*key, completed)).rowcount
            if removed:
                raise
            # A later order queued work while this pass failed. Give its observations their own pass.
            traceback.print_exc()
            rc = 1
