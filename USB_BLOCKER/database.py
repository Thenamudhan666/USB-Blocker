"""
database.py — SQLite layer for USB Blocker
Tables: devices, activity_logs, alerts
"""

import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "usb_blocker.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript("""
        CREATE TABLE IF NOT EXISTS devices (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            vid         TEXT NOT NULL,
            pid         TEXT NOT NULL,
            serial      TEXT,
            name        TEXT,
            whitelisted INTEGER DEFAULT 0,
            first_seen  TEXT,
            last_seen   TEXT,
            UNIQUE(vid, pid, serial)
        );

        CREATE TABLE IF NOT EXISTS activity_logs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   TEXT NOT NULL,
            event_type  TEXT NOT NULL,
            device_id   INTEGER,
            vid         TEXT,
            pid         TEXT,
            serial      TEXT,
            path        TEXT,
            bytes_read  INTEGER DEFAULT 0,
            bytes_write INTEGER DEFAULT 0,
            bandwidth   REAL DEFAULT 0.0,
            description TEXT,
            FOREIGN KEY(device_id) REFERENCES devices(id)
        );

        CREATE TABLE IF NOT EXISTS alerts (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   TEXT NOT NULL,
            severity    TEXT NOT NULL,
            alert_type  TEXT NOT NULL,
            channel     TEXT NOT NULL,
            vid         TEXT,
            pid         TEXT,
            message     TEXT,
            detail      TEXT,
            resolved    INTEGER DEFAULT 0
        );
    """)
    conn.commit()
    conn.close()
    print(f"[DB] Initialized → {DB_PATH}")


def log_activity(event_type, vid=None, pid=None, serial=None, path=None,
                 bytes_read=0, bytes_write=0, bandwidth=0.0, description="", device_id=None):
    conn = get_conn()
    conn.execute("""
        INSERT INTO activity_logs
            (timestamp, event_type, device_id, vid, pid, serial, path,
             bytes_read, bytes_write, bandwidth, description)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (datetime.now().isoformat(timespec='seconds'), event_type,
          device_id, vid, pid, serial, path,
          bytes_read, bytes_write, round(bandwidth, 2), description))
    conn.commit()
    conn.close()


def log_alert(severity, alert_type, channel, vid=None, pid=None, message="", detail=""):
    conn = get_conn()
    conn.execute("""
        INSERT INTO alerts
            (timestamp, severity, alert_type, channel, vid, pid, message, detail)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (datetime.now().isoformat(timespec='seconds'), severity,
          alert_type, channel, vid, pid, message, detail))
    conn.commit()
    conn.close()


def upsert_device(vid, pid, serial, name="Unknown"):
    now = datetime.now().isoformat(timespec='seconds')
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, whitelisted FROM devices WHERE vid=? AND pid=? AND serial=?",
                (vid, pid, serial))
    row = cur.fetchone()
    if row:
        cur.execute("UPDATE devices SET last_seen=?, name=? WHERE id=?",
                    (now, name, row["id"]))
        conn.commit()
        conn.close()
        return row["id"], bool(row["whitelisted"])
    else:
        cur.execute("""
            INSERT INTO devices (vid, pid, serial, name, whitelisted, first_seen, last_seen)
            VALUES (?, ?, ?, ?, 0, ?, ?)
        """, (vid, pid, serial, name, now, now))
        conn.commit()
        dev_id = cur.lastrowid
        conn.close()
        return dev_id, False


def get_recent_logs(limit=50):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_recent_alerts(limit=20):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_stats():
    conn = get_conn()
    today = datetime.now().date().isoformat()
    stats = {
        "events_today":  conn.execute(
            "SELECT COUNT(*) FROM activity_logs WHERE timestamp LIKE ?", (today + "%",)
        ).fetchone()[0],
        "alerts_today":  conn.execute(
            "SELECT COUNT(*) FROM alerts WHERE timestamp LIKE ?", (today + "%",)
        ).fetchone()[0],
        "blocked_today": conn.execute(
            "SELECT COUNT(*) FROM alerts WHERE timestamp LIKE ? AND severity='CRITICAL'", (today + "%",)
        ).fetchone()[0],
        "total_bytes_read": conn.execute(
            "SELECT COALESCE(SUM(bytes_read),0) FROM activity_logs WHERE timestamp LIKE ?", (today + "%",)
        ).fetchone()[0],
        "total_bytes_write": conn.execute(
            "SELECT COALESCE(SUM(bytes_write),0) FROM activity_logs WHERE timestamp LIKE ?", (today + "%",)
        ).fetchone()[0],
    }
    conn.close()
    return stats
