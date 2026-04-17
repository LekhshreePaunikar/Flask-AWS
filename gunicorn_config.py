import multiprocessing
import os

bind = f"0.0.0.0:{os.environ.get('APP_PORT', '8000')}"

workers = int(os.environ.get("GUNICORN_WORKERS", multiprocessing.cpu_count() * 2 + 1))
worker_class = "sync"
threads = 1
worker_connections = 1000

timeout = 120
keepalive = 5
graceful_timeout = 30

accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info").lower()
access_log_format = '%(h)s "%(r)s" %(s)s %(b)s %(D)sµs'

proc_name = "filevault"
daemon = False
preload_app = True

limit_request_line = 8190
limit_request_fields = 100
