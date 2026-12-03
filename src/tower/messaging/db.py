# REQ-TOW-005
# db.py — the ONLY file that talks to the database.
# Other files call these functions instead of writing SQL themselves.
# If we ever switch databases, only this file changes.

# sqlite3 is built into Python, so there's nothing extra to install.
import sqlite3

from src.tower.module.constants import ( BLOB, DB )

from src.tower.messaging.query_fetch import load_queries, load_schema

QUERIES = load_queries("queries.sql")


# the databases are disposable between runs. DO NOT DO BACKWARDS COMPATIBILITY!

def init_db():
    """Create (or upgrade) the messages table. Safe to run every time."""
    conn = sqlite3.connect(DB)
    conn.execute(QUERIES.messages_schema)
    conn.commit()
    conn.close()


def save_message(sender, recipient, content, kind=BLOB):
    """Store one message as a new row in the table. Called by send.py."""
    conn = sqlite3.connect(DB)
    conn.execute(QUERIES.send_message, (sender, recipient, content, kind))
    conn.commit()
    conn.close()


def get_messages(recipient):
    """Return every message addressed to `recipient` (oldest first), then add 1 to each one's 'consumed' count."""
    conn = sqlite3.connect(DB)
    with conn:
      rows = conn.execute(QUERIES.default_retrieve, (recipient,)).fetchall()
      conn.executemany(QUERIES.increment_consumed, [(row[0],) for row in rows])
    conn.close()
    return [{"sender": s, "recipient": r, "content": c} for _, s, r, c in rows]
