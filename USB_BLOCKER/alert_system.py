"""
alert_system.py — Multi-channel alert dispatcher for USB Blocker
Channels: SMTP email · desktop popup · sound alert
"""

import smtplib
import threading
import platform
import os
import subprocess
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from database import log_alert

# ──────────────────────────────────────────────
# CONFIG — edit these before use
# ──────────────────────────────────────────────
SMTP_CONFIG = {
    "host":     "smtp.gmail.com",
    "port":     587,
    "user":     "your_email@gmail.com",     # sender
    "password": "your_app_password",        # Gmail App Password
    "to":       "admin@yourdomain.com",     # recipient
}

ALERT_THRESHOLDS = {
    "bandwidth_mb_warn":  50.0,   # warn if single transfer > 50 MB
    "bandwidth_mb_crit": 200.0,   # critical if > 200 MB
}

SOUND_ENABLED = True   # set False if no audio device


# ──────────────────────────────────────────────
# SMTP EMAIL CHANNEL
# ──────────────────────────────────────────────
def _send_smtp(subject: str, body: str, severity: str):
    """Send email in a background thread so it never blocks the monitor."""
    def _worker():
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = f"[USB-BLOCKER][{severity}] {subject}"
            msg["From"]    = SMTP_CONFIG["user"]
            msg["To"]      = SMTP_CONFIG["to"]

            html_body = f"""
<html><body style="font-family:monospace;background:#0d0d0d;color:#e0e0e0;padding:24px">
<h2 style="color:#ff4444">[{severity}] USB BLOCKER ALERT</h2>
<table style="border-collapse:collapse;width:100%">
  <tr><td style="color:#888;padding:4px 0">Time</td>
      <td>{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</td></tr>
  <tr><td style="color:#888;padding:4px 0">Subject</td><td>{subject}</td></tr>
</table>
<hr style="border-color:#333;margin:16px 0">
<pre style="color:#ccc">{body}</pre>
<p style="color:#555;font-size:12px;margin-top:24px">USB Blocker · Cybersecurity Internship Project</p>
</body></html>"""

            msg.attach(MIMEText(body, "plain"))
            msg.attach(MIMEText(html_body, "html"))

            with smtplib.SMTP(SMTP_CONFIG["host"], SMTP_CONFIG["port"]) as server:
                server.ehlo()
                server.starttls()
                server.login(SMTP_CONFIG["user"], SMTP_CONFIG["password"])
                server.sendmail(SMTP_CONFIG["user"], SMTP_CONFIG["to"], msg.as_string())

            print(f"  [ALERT][SMTP] ✓ Email sent → {SMTP_CONFIG['to']}")
        except Exception as e:
            print(f"  [ALERT][SMTP] ✗ Failed: {e}")

    threading.Thread(target=_worker, daemon=True).start()


# ──────────────────────────────────────────────
# DESKTOP POPUP CHANNEL
# ──────────────────────────────────────────────
def _show_popup(title: str, message: str, severity: str):
    """Cross-platform desktop notification."""
    def _worker():
        try:
            sys = platform.system()
            if sys == "Linux":
                icon = "dialog-warning" if severity == "WARNING" else "dialog-error"
                subprocess.Popen(
                    ["notify-send", f"USB BLOCKER — {severity}", message,
                     "-i", icon, "-u", "critical", "-t", "8000"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
            elif sys == "Darwin":
                script = f'display notification "{message}" with title "USB BLOCKER — {severity}" sound name "Basso"'
                subprocess.Popen(["osascript", "-e", script],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif sys == "Windows":
                from plyer import notification
                notification.notify(
                    title=f"USB BLOCKER — {severity}",
                    message=message,
                    app_name="USB Blocker",
                    timeout=8,
                )
            print(f"  [ALERT][POPUP] ✓ {title}")
        except Exception as e:
            print(f"  [ALERT][POPUP] ✗ {e}")

    threading.Thread(target=_worker, daemon=True).start()


# ──────────────────────────────────────────────
# SOUND ALERT CHANNEL
# ──────────────────────────────────────────────
def _play_sound(severity: str):
    """Play a system beep or audio cue based on severity."""
    if not SOUND_ENABLED:
        return

    def _worker():
        try:
            sys = platform.system()
            if sys == "Linux":
                # Use speaker-test or paplay if available
                subprocess.Popen(
                    ["paplay", "/usr/share/sounds/alsa/Front_Left.wav"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
            elif sys == "Darwin":
                sound = "Sosumi" if severity == "CRITICAL" else "Ping"
                subprocess.Popen(["afplay", f"/System/Library/Sounds/{sound}.aiff"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif sys == "Windows":
                import winsound
                freq = 1200 if severity == "CRITICAL" else 800
                winsound.Beep(freq, 500)
            print(f"  [ALERT][SOUND] ✓ Played ({severity})")
        except Exception as e:
            print(f"  [ALERT][SOUND] ✗ {e}")

    threading.Thread(target=_worker, daemon=True).start()


# ──────────────────────────────────────────────
# PUBLIC API — main dispatch function
# ──────────────────────────────────────────────
def fire_alert(
    severity: str,       # "INFO" | "WARNING" | "CRITICAL"
    alert_type: str,     # e.g. "UNKNOWN_DEVICE" | "BANDWIDTH_ANOMALY" | "DEVICE_CONNECTED"
    message: str,
    detail: str = "",
    vid: str = None,
    pid: str = None,
    channels: list = None,   # None = auto-select by severity
):
    """
    Dispatch an alert through the appropriate channels.

    Severity routing (default):
      INFO     → popup only
      WARNING  → popup + smtp
      CRITICAL → popup + smtp + sound
    """
    if channels is None:
        channels = {
            "INFO":     ["popup"],
            "WARNING":  ["popup", "smtp"],
            "CRITICAL": ["popup", "smtp", "sound"],
        }.get(severity.upper(), ["popup"])

    severity = severity.upper()
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    full_detail = detail + (f"\nVID:{vid} PID:{pid}" if vid else "")

    print(f"\n{'='*55}")
    print(f"  [ALERT] {severity} — {alert_type}")
    print(f"  {message}")
    if full_detail:
        print(f"  Detail: {full_detail}")
    print(f"  Channels: {', '.join(channels)}")
    print(f"{'='*55}")

    # Log to DB first (non-blocking)
    threading.Thread(
        target=log_alert,
        args=(severity, alert_type, ",".join(channels), vid, pid, message, full_detail),
        daemon=True
    ).start()

    subject = f"{alert_type} — {message[:60]}"
    body = f"Alert Type : {alert_type}\nSeverity   : {severity}\nTime       : {ts}\n\n{message}\n\n{full_detail}"

    if "smtp"  in channels: _send_smtp(subject, body, severity)
    if "popup" in channels: _show_popup(subject, message, severity)
    if "sound" in channels: _play_sound(severity)


# ──────────────────────────────────────────────
# BANDWIDTH ANOMALY CHECKER
# ──────────────────────────────────────────────
def check_bandwidth_anomaly(vid: str, pid: str, mb_transferred: float):
    """Call this after each read/write — auto-fires alert if threshold exceeded."""
    if mb_transferred >= ALERT_THRESHOLDS["bandwidth_mb_crit"]:
        fire_alert(
            severity="CRITICAL",
            alert_type="BANDWIDTH_ANOMALY",
            message=f"Mass data transfer detected: {mb_transferred:.1f} MB",
            detail=f"Exceeds critical threshold of {ALERT_THRESHOLDS['bandwidth_mb_crit']} MB. Possible data exfiltration.",
            vid=vid, pid=pid,
        )
    elif mb_transferred >= ALERT_THRESHOLDS["bandwidth_mb_warn"]:
        fire_alert(
            severity="WARNING",
            alert_type="BANDWIDTH_ANOMALY",
            message=f"High bandwidth usage: {mb_transferred:.1f} MB",
            detail=f"Exceeds warning threshold of {ALERT_THRESHOLDS['bandwidth_mb_warn']} MB.",
            vid=vid, pid=pid,
        )
