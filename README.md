# USB Blocker — Activity Monitor & Alert System
> Cybersecurity Internship Project · SRMIST

A Python-based USB security tool that monitors device plug/unplug events, tracks read/write activity, and dispatches real-time alerts through SMTP email, desktop popups, and sound.

---

## Project Structure

```
usb_blocker/
├── main.py               # Entry point + CLI log viewer
├── activity_monitor.py   # Core USB event tracker (Linux / Windows / Simulation)
├── alert_system.py       # Multi-channel alert dispatcher
├── database.py           # SQLite persistence layer
└── usb_blocker.db        # Auto-created on first run
```

---

## Architecture Overview

```
GUI Layer (Tkinter/PyQt)
        ↓
   Auth Module
        ↓
┌──────────────────────────────────┐
│         CORE ENGINE              │
│  USB Monitor · Whitelist Engine  │
│      Intruder Detection          │
└──────────────────────────────────┘
        ↓
┌─────────────────────┬────────────────────┐
│   Activity Monitor  │   Alert System     │  ← THIS MODULE
│  (activity_monitor) │  (alert_system)    │
└─────────────────────┴────────────────────┘
        ↓
   Database Layer (SQLite)
        ↓
   OS / Hardware Layer
```

---

## Modules

### `activity_monitor.py`
Detects and logs all USB activity in real time.

| Feature | Detail |
|---|---|
| Device plug/unplug | Captured via `pyudev` (Linux) or `WMI` (Windows) |
| Whitelist check | Compares VID:PID against `WHITELIST` dict |
| Read/Write tracking | Logs bytes, path, timestamp per event |
| Bandwidth | Rolling MB/s computed per device over a 10-second window |
| Anomaly detection | Triggers alert if transfer exceeds 50 MB (warn) or 200 MB (critical) |
| Stats printer | Prints live summary every 10 seconds |
| Simulation mode | Generates realistic fake events for demo/testing |

### `alert_system.py`
Dispatches alerts through three channels based on severity.

| Severity | Channels |
|---|---|
| INFO | Desktop popup |
| WARNING | Desktop popup + SMTP email |
| CRITICAL | Desktop popup + SMTP email + Sound |

**Alert types fired automatically:**
- `DEVICE_CONNECTED` — whitelisted device plugged in
- `UNKNOWN_DEVICE` — unrecognized VID/PID detected and blocked
- `BANDWIDTH_ANOMALY` — mass data transfer threshold exceeded

### `database.py`
SQLite persistence with three tables.

| Table | Stores |
|---|---|
| `devices` | VID, PID, serial, name, whitelist status, first/last seen |
| `activity_logs` | Every read/write/plug/block event with bytes and bandwidth |
| `alerts` | Every fired alert with severity, channel, message, timestamp |

---

## Setup

### Requirements

```bash
pip install pyudev plyer
```

| Package | Purpose | Platform |
|---|---|---|
| `pyudev` | USB event detection | Linux |
| `pywin32` / `wmi` | USB event detection | Windows |
| `plyer` | Desktop notifications | Windows |
| `smtplib` | SMTP email | Built-in |
| `sqlite3` | Database | Built-in |

### SMTP Email Configuration

Open `alert_system.py` and edit the `SMTP_CONFIG` block:

```python
SMTP_CONFIG = {
    "host":     "smtp.gmail.com",
    "port":     587,
    "user":     "your_email@gmail.com",      # sender Gmail address
    "password": "your_app_password",          # Gmail App Password (not your login password)
    "to":       "admin@yourdomain.com",       # recipient address
}
```

> **Gmail App Password:** Go to Google Account → Security → 2-Step Verification → App Passwords. Generate one for "Mail".

### Whitelist Configuration

Open `activity_monitor.py` and add trusted devices to the `WHITELIST` dict:

```python
WHITELIST = {
    ("0951", "1666"): "Kingston DataTraveler 32GB",
    ("0781", "5591"): "SanDisk Ultra USB 3.0",
    # Add your devices: ("VID", "PID"): "Device Name"
}
```

To find your device's VID and PID:
- **Linux:** Run `lsusb` after plugging in the device
- **Windows:** Device Manager → USB devices → Properties → Details → Hardware IDs

---

## Usage

```bash
# Auto-detect platform and start monitoring
python main.py

# Run simulation/demo mode (no real USB hardware needed)
python main.py simulate

# Force Linux udev monitor
python main.py linux

# Force Windows WMI monitor
python main.py windows

# View recent activity logs from database
python main.py logs

# View recent alerts from database
python main.py alerts
```

---

## Sample Output

```
╔══════════════════════════════════════════════════════╗
║          USB BLOCKER — SECURITY TOOL                ║
║    Activity Monitor + Alert System                  ║
╚══════════════════════════════════════════════════════╝

[MONITOR] Simulation mode started.

  [09:14:22] [PLUG ] ✓ Kingston DataTraveler 32GB (VID:0951 PID:1666) — WHITELISTED
  [09:14:24] [READ ] VID:0951 PID:1666  12.40 MB  @ 12.4 MB/s  ← /documents/report.pdf
  [09:14:26] [WRITE] VID:0951 PID:1666  8.10 MB   @ 8.1 MB/s   → /backup/archive.zip

=======================================================
  [ALERT] CRITICAL — UNKNOWN_DEVICE
  Unauthorized USB device detected and blocked
  Detail: VID:DEAD PID:BEEF — not in whitelist. Port locked.
  Channels: popup, smtp, sound
=======================================================

  ┌─── STATS ───────────────────────────────┐
  │ Events today   : 14                      │
  │ Alerts today   : 3                       │
  │ Blocked today  : 1                       │
  │ Total read     :    48.3 MB              │
  │ Total written  :    22.7 MB              │
  └─────────────────────────────────────────┘
```

---

## Bandwidth Thresholds

Configurable in `alert_system.py`:

```python
ALERT_THRESHOLDS = {
    "bandwidth_mb_warn":  50.0,    # WARNING alert above 50 MB
    "bandwidth_mb_crit": 200.0,    # CRITICAL alert above 200 MB
}
```

---

## Platform Notes

| Feature | Linux | Windows | macOS |
|---|---|---|---|
| USB detection | `pyudev` (udev) | `WMI` polling | Simulation only |
| Desktop popup | `notify-send` | `plyer` | `osascript` |
| Sound alert | `paplay` | `winsound.Beep` | `afplay` |
| SMTP email | ✓ | ✓ | ✓ |
| SQLite logging | ✓ | ✓ | ✓ |

---

## Connecting to the Full USB Blocker System

This module slots into the larger architecture as follows:

- **Input:** Receives device events from the USB Monitor and Whitelist Engine
- **Output:** Feeds logs into the SQLite Database layer
- **Triggers:** Calls the Alert System on whitelist violations or bandwidth anomalies
- **Consumed by:** GUI Dashboard layer for live display

To integrate with the GUI layer, import and call the event handlers directly:

```python
from activity_monitor import on_device_connected, on_read_event, on_write_event
from alert_system import fire_alert
```

---

## Author

Thenamudhan · SRMIST · Cybersecurity Internship Project
