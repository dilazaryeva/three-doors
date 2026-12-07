"""Votes for the Three Doors questionnaire (integralaltruism.com/three_doors).

Kept separate from Career Prism: server.py only registers this blueprint.
Votes are stored in a small SQLite file. On Railway, point VOTES_DB at a
mounted volume (for example /data/votes.db) so votes survive redeploys.

Each browser sends a random voter id it keeps in localStorage, so there are
no accounts: one vote per link per browser, -1, 0 (no vote) or +1.
"""
import os
import re
import sqlite3
import threading

from flask import Blueprint, jsonify, request

votes_bp = Blueprint("votes", __name__)

DB_PATH = os.environ.get("VOTES_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "votes.db"))
MAX_LINKS = 500  # refuse new link ids past this, so the table can't be filled with junk

LINK_RE = re.compile(r"^s-[a-z0-9-]{1,80}$")
VOTER_RE = re.compile(r"^[A-Za-z0-9-]{16,64}$")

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
    return conn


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
    finally:
        conn.close()
    return jsonify({"totals": totals, "mine": mine})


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
