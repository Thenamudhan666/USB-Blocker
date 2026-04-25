"""
main.py — USB Blocker: Activity Monitor + Alert System
Entry point. Run with:
    python main.py              # auto-detect platform
    python main.py simulate     # simulation / demo mode
    python main.py logs         # view recent logs from DB
    python main.py alerts       # view recent alerts from DB
"""

import sys
from datetime import datetime


def print_banner():
    print("""
╔══════════════════════════════════════════════════════╗
║          USB BLOCKER — SECURITY TOOL                ║
║    Activity Monitor + Alert System                  ║
║    Cybersecurity Internship Project                 ║
╚══════════════════════════════════════════════════════╝
""")


def view_logs():
    from database import init_db, get_recent_logs
    init_db()
    logs = get_recent_logs(30)
    if not logs:
        print("No activity logs yet.")
        return
    print(f"\n{'─'*80}")
    print(f"{'#':<4} {'TIME':<20} {'TYPE':<8} {'VID':<6} {'PID':<6} {'MB_R':>6} {'MB_W':>6}  DESCRIPTION")
    print(f"{'─'*80}")
    for i, l in enumerate(logs, 1):
        ts = l["timestamp"][:19]
        mb_r = f"{l['bytes_read']/1e6:.1f}"   if l['bytes_read']  else " —"
        mb_w = f"{l['bytes_write']/1e6:.1f}"  if l['bytes_write'] else " —"
        desc = (l["description"] or "")[:38]
        print(f"{i:<4} {ts:<20} {l['event_type']:<8} {l['vid'] or '—':<6} {l['pid'] or '—':<6} {mb_r:>6} {mb_w:>6}  {desc}")
    print(f"{'─'*80}\n")


def view_alerts():
    from database import init_db, get_recent_alerts
    init_db()
    alerts = get_recent_alerts(20)
    if not alerts:
        print("No alerts yet.")
        return
    print(f"\n{'─'*80}")
    print(f"{'#':<4} {'TIME':<20} {'SEV':<9} {'TYPE':<22} {'CHANNEL':<14} MESSAGE")
    print(f"{'─'*80}")
    sev_icon = {"CRITICAL": "🔴", "WARNING": "🟡", "INFO": "🟢"}
    for i, a in enumerate(alerts, 1):
        ts  = a["timestamp"][:19]
        sev = f"{sev_icon.get(a['severity'], ' ')} {a['severity']}"
        msg = (a["message"] or "")[:28]
        print(f"{i:<4} {ts:<20} {sev:<9} {a['alert_type']:<22} {a['channel']:<14} {msg}")
    print(f"{'─'*80}\n")


if __name__ == "__main__":
    print_banner()

    cmd = sys.argv[1].lower() if len(sys.argv) > 1 else "auto"

    if cmd == "logs":
        view_logs()
    elif cmd == "alerts":
        view_alerts()
    elif cmd in ("simulate", "sim", "demo"):
        from activity_monitor import start_monitor
        start_monitor(mode="simulate")
    elif cmd == "linux":
        from activity_monitor import start_monitor
        start_monitor(mode="linux")
    elif cmd == "windows":
        from activity_monitor import start_monitor
        start_monitor(mode="windows")
    else:
        from activity_monitor import start_monitor
        start_monitor(mode="auto")
