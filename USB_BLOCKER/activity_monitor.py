"""
activity_monitor.py — Real-time USB activity tracker for USB Blocker
Tracks: plug/unplug · read/write bytes · bandwidth · timestamps
Platform: Linux (pyudev) / Windows (WMI polling) / Simulation mode
"""

import os
import sys
import time
import threading
import platform
import random
from datetime import datetime
from collections import defaultdict

from database import init_db, log_activity, upsert_device, get_stats
from alert_system import fire_alert, check_bandwidth_anomaly

# ──────────────────────────────────────────────
# WHITELIST (VID:PID → friendly name)
# Edit this dict to add/remove trusted devices
# ──────────────────────────────────────────────
WHITELIST = {
    ("0951", "1666"): "Kingston DataTraveler 32GB",
    ("0781", "5591"): "SanDisk Ultra USB 3.0",
    ("0BC2", "AB24"): "Seagate Backup Plus",
    ("058F", "6387"): "Generic USB Flash Drive",
}


# ──────────────────────────────────────────────
# BANDWIDTH TRACKER
# ──────────────────────────────────────────────
class BandwidthTracker:
    """Tracks per-device bytes and computes rolling MB/s."""

    def __init__(self):
        self._lock   = threading.Lock()
        self._bytes  = defaultdict(int)     # key = (vid, pid)
        self._window = defaultdict(list)    # sliding window of (ts, bytes)

    def record(self, vid: str, pid: str, nbytes: int):
        key = (vid, pid)
        now = time.monotonic()
        with self._lock:
            self._bytes[key] += nbytes
            self._window[key].append((now, nbytes))
            # keep only last 10 seconds
            self._window[key] = [(t, b) for t, b in self._window[key] if now - t <= 10]

    def get_mbps(self, vid: str, pid: str) -> float:
        key = (vid, pid)
        now = time.monotonic()
        with self._lock:
            recent = [(t, b) for t, b in self._window.get(key, []) if now - t <= 1]
            total_bytes = sum(b for _, b in recent)
        return round(total_bytes / 1_000_000, 2)

    def get_total_mb(self, vid: str, pid: str) -> float:
        with self._lock:
            return round(self._bytes.get((vid, pid), 0) / 1_000_000, 2)

    def snapshot(self) -> dict:
        """Returns {(vid,pid): mbps} for all known devices."""
        out = {}
        for key in list(self._bytes.keys()):
            out[key] = self.get_mbps(*key)
        return out


bw_tracker = BandwidthTracker()


# ──────────────────────────────────────────────
# CORE EVENT HANDLERS
# ──────────────────────────────────────────────
def on_device_connected(vid: str, pid: str, serial: str = "N/A", path: str = ""):
    key = (vid.upper(), pid.upper())
    name = WHITELIST.get(key, "Unknown Device")
    is_whitelisted = key in WHITELIST

    dev_id, _ = upsert_device(vid, pid, serial, name)
    ts = datetime.now().strftime("%H:%M:%S")

    if is_whitelisted:
        desc = f"Whitelisted device connected: {name}"
        print(f"\n  [{ts}] [PLUG] ✓ {name} (VID:{vid} PID:{pid}) — WHITELISTED")
        log_activity("PLUG", vid=vid, pid=pid, serial=serial, path=path,
                     description=desc, device_id=dev_id)
        fire_alert(
            severity="INFO",
            alert_type="DEVICE_CONNECTED",
            message=f"{name} connected",
            detail=f"VID:{vid} PID:{pid} Serial:{serial} — authenticated and whitelisted.",
            vid=vid, pid=pid,
            channels=["popup"],
        )
    else:
        desc = f"UNKNOWN device blocked: VID:{vid} PID:{pid}"
        print(f"\n  [{ts}] [BLOCK] ✗ Unknown device (VID:{vid} PID:{pid}) — BLOCKED")
        log_activity("BLOCKED", vid=vid, pid=pid, serial=serial, path=path,
                     description=desc, device_id=dev_id)
        fire_alert(
            severity="CRITICAL",
            alert_type="UNKNOWN_DEVICE",
            message=f"Unauthorized USB device detected and blocked",
            detail=f"VID:{vid} PID:{pid} Serial:{serial}\nNot in whitelist. Port access denied. Snapshot queued.",
            vid=vid, pid=pid,
        )

    return is_whitelisted, dev_id


def on_device_disconnected(vid: str, pid: str, serial: str = "N/A"):
    key = (vid.upper(), pid.upper())
    name = WHITELIST.get(key, "Unknown Device")
    ts = datetime.now().strftime("%H:%M:%S")
    total_mb = bw_tracker.get_total_mb(vid, pid)
    print(f"\n  [{ts}] [UNPLUG] {name} (VID:{vid} PID:{pid}) — {total_mb} MB transferred total")
    log_activity("UNPLUG", vid=vid, pid=pid, serial=serial,
                 description=f"{name} disconnected. Total transferred: {total_mb} MB")


def on_read_event(vid: str, pid: str, nbytes: int, path: str = "", device_id=None):
    bw_tracker.record(vid, pid, nbytes)
    mb = nbytes / 1_000_000
    mbps = bw_tracker.get_mbps(vid, pid)
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"  [{ts}] [READ ] VID:{vid} PID:{pid}  {mb:.2f} MB  @ {mbps} MB/s  ← {path}")
    log_activity("READ", vid=vid, pid=pid, path=path,
                 bytes_read=nbytes, bandwidth=mbps,
                 description=f"Read {mb:.2f} MB from {path or 'device'}",
                 device_id=device_id)
    total_mb = bw_tracker.get_total_mb(vid, pid)
    check_bandwidth_anomaly(vid, pid, total_mb)


def on_write_event(vid: str, pid: str, nbytes: int, path: str = "", device_id=None):
    bw_tracker.record(vid, pid, nbytes)
    mb = nbytes / 1_000_000
    mbps = bw_tracker.get_mbps(vid, pid)
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"  [{ts}] [WRITE] VID:{vid} PID:{pid}  {mb:.2f} MB  @ {mbps} MB/s  → {path}")
    log_activity("WRITE", vid=vid, pid=pid, path=path,
                 bytes_write=nbytes, bandwidth=mbps,
                 description=f"Wrote {mb:.2f} MB to {path or 'device'}",
                 device_id=device_id)
    total_mb = bw_tracker.get_total_mb(vid, pid)
    check_bandwidth_anomaly(vid, pid, total_mb)


# ──────────────────────────────────────────────
# LINUX MONITOR (pyudev)
# ──────────────────────────────────────────────
def _start_linux_monitor():
    try:
        import pyudev
        context = pyudev.Context()
        monitor = pyudev.Monitor.from_netlink(context)
        monitor.filter_by(subsystem="usb")

        def _run():
            print("[MONITOR] Linux udev monitor started.")
            for action, device in monitor:
                vid = device.get("ID_VENDOR_ID", "0000")
                pid = device.get("ID_MODEL_ID",  "0000")
                serial = device.get("ID_SERIAL_SHORT", "N/A")
                path = device.device_path or ""

                if action == "add":
                    on_device_connected(vid, pid, serial, path)
                elif action == "remove":
                    on_device_disconnected(vid, pid, serial)

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        return t
    except ImportError:
        print("[MONITOR] pyudev not available.")
        return None


# ──────────────────────────────────────────────
# WINDOWS MONITOR (WMI polling)
# ──────────────────────────────────────────────
def _start_windows_monitor():
    def _run():
        try:
            import wmi
            c = wmi.WMI()
            watcher = c.Win32_USBControllerDevice.watch_for("creation")
            print("[MONITOR] Windows WMI monitor started.")
            while True:
                try:
                    event = watcher(timeout_ms=2000)
                    if event:
                        dep = event.Dependent
                        vid = "0000"
                        pid = "0000"
                        serial = "N/A"
                        did = dep.DeviceID if hasattr(dep, "DeviceID") else ""
                        parts = did.replace("\\", "&").split("&")
                        for p in parts:
                            if p.startswith("VID_"): vid = p[4:]
                            if p.startswith("PID_"): pid = p[4:]
                        on_device_connected(vid, pid, serial, did)
                except Exception:
                    pass
        except ImportError:
            print("[MONITOR] WMI not available — install pywin32.")

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t


# ──────────────────────────────────────────────
# SIMULATION MODE (for demo / testing)
# ──────────────────────────────────────────────
DEMO_DEVICES = [
    {"vid": "0951", "pid": "1666", "serial": "AA112233", "path": "/dev/sdb1"},
    {"vid": "0781", "pid": "5591", "serial": "BB445566", "path": "/dev/sdc1"},
    {"vid": "0BC2", "pid": "AB24", "serial": "CC778899", "path": "/dev/sdd1"},
]
DEMO_PATHS = ["/documents/report.pdf", "/images/photo.jpg", "/data/backup.zip",
              "/projects/code.py", "/finance/invoice.xlsx"]
UNKNOWN_VIDS = [("DEAD", "BEEF"), ("CAFE", "BABE"), ("1337", "0042")]


def _start_simulation():
    """Simulate realistic USB events for demo purposes."""
    print("\n[MONITOR] ── SIMULATION MODE ──")
    print("[MONITOR] Simulating real USB events. Press Ctrl+C to stop.\n")

    connected_devs = {}

    def _run():
        # initial plugs
        for d in DEMO_DEVICES[:2]:
            time.sleep(0.8)
            wl, dev_id = on_device_connected(d["vid"], d["pid"], d["serial"], d["path"])
            if wl:
                connected_devs[d["vid"]] = {**d, "dev_id": dev_id}

        while True:
            time.sleep(random.uniform(1.2, 2.8))
            roll = random.random()

            if connected_devs and roll < 0.45:
                d = random.choice(list(connected_devs.values()))
                nbytes = random.randint(500_000, 40_000_000)
                path = random.choice(DEMO_PATHS)
                if random.random() < 0.5:
                    on_read_event(d["vid"], d["pid"], nbytes, path, d["dev_id"])
                else:
                    on_write_event(d["vid"], d["pid"], nbytes, path, d["dev_id"])

            elif roll < 0.55:
                # plug unknown device
                v, p = random.choice(UNKNOWN_VIDS)
                on_device_connected(v, p, "N/A", "/dev/unknown")

            elif roll < 0.62:
                # mass transfer (exfil simulation)
                if connected_devs:
                    d = random.choice(list(connected_devs.values()))
                    nbytes = random.randint(80_000_000, 300_000_000)
                    on_write_event(d["vid"], d["pid"], nbytes, "/dump/exfil.tar.gz", d["dev_id"])

            elif roll < 0.70:
                # plug a new known device
                remaining = [x for x in DEMO_DEVICES if x["vid"] not in connected_devs]
                if remaining:
                    d = random.choice(remaining)
                    wl, dev_id = on_device_connected(d["vid"], d["pid"], d["serial"], d["path"])
                    if wl:
                        connected_devs[d["vid"]] = {**d, "dev_id": dev_id}

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t


# ──────────────────────────────────────────────
# STATS PRINTER (runs every 10 seconds)
# ──────────────────────────────────────────────
def _stats_printer():
    def _run():
        while True:
            time.sleep(10)
            stats = get_stats()
            bw = bw_tracker.snapshot()
            print(f"\n  ┌─── STATS ───────────────────────────────┐")
            print(f"  │ Events today   : {stats['events_today']:<6}                  │")
            print(f"  │ Alerts today   : {stats['alerts_today']:<6}                  │")
            print(f"  │ Blocked today  : {stats['blocked_today']:<6}                  │")
            print(f"  │ Total read     : {stats['total_bytes_read']/1e6:>7.1f} MB              │")
            print(f"  │ Total written  : {stats['total_bytes_write']/1e6:>7.1f} MB              │")
            if bw:
                print(f"  │ Live bandwidth :                          │")
                for (v, p), mbps in bw.items():
                    name = WHITELIST.get((v.upper(), p.upper()), f"VID:{v}")[:18]
                    print(f"  │   {name:<18} {mbps:>5.1f} MB/s        │")
            print(f"  └─────────────────────────────────────────┘\n")

    t = threading.Thread(target=_run, daemon=True)
    t.start()


# ──────────────────────────────────────────────
# ENTRY POINT
# ──────────────────────────────────────────────
def start_monitor(mode: str = "auto"):
    """
    Start the activity monitor.
    mode: "auto" | "linux" | "windows" | "simulate"
    """
    init_db()
    _stats_printer()

    detected = platform.system()
    if mode == "simulate" or (mode == "auto" and detected not in ("Linux", "Windows")):
        _start_simulation()
    elif mode == "linux" or (mode == "auto" and detected == "Linux"):
        _start_linux_monitor()
    elif mode == "windows" or (mode == "auto" and detected == "Windows"):
        _start_windows_monitor()

    print("[MONITOR] Activity Monitor running. Ctrl+C to stop.\n")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[MONITOR] Stopped by user.")
