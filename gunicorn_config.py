"""
gunicorn_config.py - Production Gunicorn configuration.

Gunicorn reads this file via: gunicorn -c gunicorn_config.py wsgi:application

Worker formula: 2 * CPU + 1  (standard recommendation for I/O-bound apps).
A t3.micro has 2 vCPUs → 5 workers.  Adjust if instance size changes.

Logs go to stdout/stderr → captured by systemd → journald → CloudWatch agent.
"""
import multiprocessing
import os

# ── Bind ───────────────────────────────────────────────────────────────────────
# Listen on all interfaces on the configured port.
# Nginx (or ALB directly) forwards to this address.
bind = f"0.0.0.0:{os.environ.get('APP_PORT', '8000')}"

# ── Workers ────────────────────────────────────────────────────────────────────
workers = int(os.environ.get("GUNICORN_WORKERS", multiprocessing.cpu_count() * 2 + 1))
worker_class = "sync"      # sync is best for Flask + SQLAlchemy without asyncio
threads = 1                # sync worker = 1 thread per worker
worker_connections = 1000  # max simultaneous clients per worker

# ── Timeouts ───────────────────────────────────────────────────────────────────
timeout = 120              # 2 min - accommodate large file uploads
keepalive = 5              # reuse connections behind ALB
graceful_timeout = 30      # wait for in-flight requests before killing workers

# ── Logging ────────────────────────────────────────────────────────────────────
# Dash '-' means stdout/stderr - systemd/journald captures these automatically.
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info").lower()
access_log_format = '%(h)s "%(r)s" %(s)s %(b)s %(D)sµs'

# ── Process ────────────────────────────────────────────────────────────────────
proc_name = "filevault"
daemon = False             # must be False when managed by systemd
preload_app = True         # load app once before forking - saves memory

# ── Limits ─────────────────────────────────────────────────────────────────────
limit_request_line = 8190
limit_request_fields = 100
