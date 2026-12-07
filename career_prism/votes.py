"""Votes for the Three Doors questionnaire (integralaltruism.com/three_doors).

Kept separate from Career Prism: server.py only registers this blueprint.
Votes are stored in a small SQLite file. On Railway, point VOTES_DB at a
mounted volume (for example /data/votes.db) so votes survive redeploys.

Each browser sends a random voter id it keeps in localStorage, so there are
no accounts: one vote per link per browser, -1, 0 (no vote) or +1.

People can also suggest new resources. Suggestions are held as "pending"
and only appear on the page once approved from the review screen
(three_doors/#review), which needs WEBSITE_PASSWORD.
"""
import hmac
import os
import re
import sqlite3
import secrets
import threading

from flask import Blueprint, jsonify, request

votes_bp = Blueprint("votes", __name__)

DB_PATH = os.environ.get("VOTES_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "votes.db"))
MAX_LINKS = 500  # refuse new link ids past this, so the table can't be filled with junk

MAX_PENDING = 200  # refuse new suggestions while this many are waiting for review
MAX_PENDING_PER_VOTER = 5

LINK_RE = re.compile(r"^[su]-[a-z0-9-]{1,80}$")  # s- built-in resources, u- approved suggestions
VOTER_RE = re.compile(r"^[A-Za-z0-9-]{16,64}$")
URL_RE = re.compile(r"^https?://[^\s.]+\.[^\s]+$", re.I)
COLS = ("hand", "head", "heart")
FORMATS = ("article", "book", "community", "directory", "guide", "paper", "podcast", "practice", "site", "talk", "tool")

try:
    from config_local import WEBSITE_PASSWORD
except ImportError:
    WEBSITE_PASSWORD = os.environ.get("WEBSITE_PASSWORD")

_lock = threading.Lock()


def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS votes ("
        " voter TEXT NOT NULL,"
        " link TEXT NOT NULL,"
        " value INTEGER NOT NULL,"
        " updated TEXT DEFAULT CURRENT_TIMESTAMP,"
        " PRIMARY KEY (voter, link))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS suggestions ("
        " id TEXT PRIMARY KEY,"
        " col TEXT NOT NULL,"
        " title TEXT NOT NULL,"
        " url TEXT NOT NULL,"
        " blurb TEXT NOT NULL DEFAULT '',"
        " format TEXT NOT NULL,"
        " voter TEXT NOT NULL,"
        " status TEXT NOT NULL DEFAULT 'pending',"  # pending | approved | rejected
        " created TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    return conn


def _suggestion(row):
    id_, col, title, url, blurb, fmt, status, created = row
    return {"id": id_, "col": col, "t": title, "u": url, "b": blurb, "f": fmt, "status": status, "created": created}


SUGGESTION_COLS = "id, col, title, url, blurb, format, status, created"


def _authorised(body):
    password = body.get("password")
    return bool(WEBSITE_PASSWORD) and isinstance(password, str) and hmac.compare_digest(password, WEBSITE_PASSWORD)


@votes_bp.get("/api/votes")
def get_votes():
    """Totals per link, plus this voter's own votes so the page can show them."""
    voter = request.args.get("voter", "")
    conn = _connect()
    try:
        totals = {link: total for link, total in conn.execute("SELECT link, SUM(value) FROM votes GROUP BY link")}
        mine = {}
        if VOTER_RE.match(voter):
            mine = {link: value for link, value in conn.execute("SELECT link, value FROM votes WHERE voter = ?", (voter,))}
        added = [_suggestion(r) for r in conn.execute(
            f"SELECT {SUGGESTION_COLS} FROM suggestions WHERE status = 'approved' ORDER BY created")]
    finally:
        conn.close()
    return jsonify({"totals": totals, "mine": mine, "added": added})


@votes_bp.post("/api/vote")
def post_vote():
    """Body: {voter, link, value} with value -1, 0 or 1. 0 removes the vote."""
    body = request.get_json(silent=True) or {}
    voter, link, value = body.get("voter"), body.get("link"), body.get("value")
    if (
        not isinstance(voter, str) or not VOTER_RE.match(voter)
        or not isinstance(link, str) or not LINK_RE.match(link)
        or isinstance(value, bool) or value not in (-1, 0, 1)
    ):
        return jsonify({"error": "bad request"}), 400

    with _lock:
        conn = _connect()
        try:
            if value == 0:
                conn.execute("DELETE FROM votes WHERE voter = ? AND link = ?", (voter, link))
            else:
                known = conn.execute("SELECT 1 FROM votes WHERE link = ? LIMIT 1", (link,)).fetchone()
                if not known:
                    count = conn.execute("SELECT COUNT(DISTINCT link) FROM votes").fetchone()[0]
                    if count >= MAX_LINKS:
                        return jsonify({"error": "too many links"}), 400
                conn.execute(
                    "INSERT INTO votes (voter, link, value) VALUES (?, ?, ?) "
                    "ON CONFLICT (voter, link) DO UPDATE SET value = excluded.value, updated = CURRENT_TIMESTAMP",
                    (voter, link, value),
                )
            conn.commit()
        finally:
            conn.close()
    return jsonify({"ok": True})


@votes_bp.post("/api/suggest")
def post_suggestion():
    """Body: {voter, col, t, u, b, f}. Stored as pending until approved."""
    body = request.get_json(silent=True) or {}
    voter, col, fmt = body.get("voter"), body.get("col"), body.get("f")
    title = body.get("t").strip() if isinstance(body.get("t"), str) else ""
    url = body.get("u").strip() if isinstance(body.get("u"), str) else ""
    blurb = body.get("b").strip() if isinstance(body.get("b"), str) else ""
    if (
        not isinstance(voter, str) or not VOTER_RE.match(voter)
        or col not in COLS or fmt not in FORMATS
        or not 0 < len(title) <= 160 or len(url) > 500 or not URL_RE.match(url) or len(blurb) > 400
    ):
        return jsonify({"error": "bad request"}), 400

    with _lock:
        conn = _connect()
        try:
            if conn.execute("SELECT 1 FROM suggestions WHERE url = ? AND status != 'rejected'", (url,)).fetchone():
                return jsonify({"error": "duplicate"}), 409
            pending = conn.execute("SELECT COUNT(*) FROM suggestions WHERE status = 'pending'").fetchone()[0]
            mine = conn.execute(
                "SELECT COUNT(*) FROM suggestions WHERE status = 'pending' AND voter = ?", (voter,)).fetchone()[0]
            if pending >= MAX_PENDING or mine >= MAX_PENDING_PER_VOTER:
                return jsonify({"error": "too many pending"}), 429
            conn.execute(
                "INSERT INTO suggestions (id, col, title, url, blurb, format, voter) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("u-" + secrets.token_hex(6), col, title, url, blurb, fmt, voter),
            )
            conn.commit()
        finally:
            conn.close()
    return jsonify({"ok": True})


@votes_bp.post("/api/suggestions")
def list_suggestions():
    """Body: {password}. Pending and approved suggestions, for the review screen."""
    body = request.get_json(silent=True) or {}
    if not _authorised(body):
        return jsonify({"error": "unauthorised"}), 401
    conn = _connect()
    try:
        rows = [_suggestion(r) for r in conn.execute(
            f"SELECT {SUGGESTION_COLS} FROM suggestions WHERE status != 'rejected' ORDER BY created DESC")]
    finally:
        conn.close()
    return jsonify({"suggestions": rows})


@votes_bp.post("/api/suggestions/review")
def review_suggestion():
    """Body: {password, id, action} with action "approve" or "reject" (rejecting also removes an approved one)."""
    body = request.get_json(silent=True) or {}
    if not _authorised(body):
        return jsonify({"error": "unauthorised"}), 401
    id_, action = body.get("id"), body.get("action")
    if not isinstance(id_, str) or not LINK_RE.match(id_) or action not in ("approve", "reject"):
        return jsonify({"error": "bad request"}), 400
    with _lock:
        conn = _connect()
        try:
            cur = conn.execute("UPDATE suggestions SET status = ? WHERE id = ?",
                               ("approved" if action == "approve" else "rejected", id_))
            conn.commit()
        finally:
            conn.close()
    if not cur.rowcount:
        return jsonify({"error": "not found"}), 404
    return jsonify({"ok": True})
