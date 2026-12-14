"""ASGI process settings and JSON logging, including master-process startup."""

from core.env import Environment
from core.logging import logging_config

bind = "0.0.0.0:8000"
worker_class = "uvicorn_worker.UvicornWorker"
workers = 2
timeout = 60
graceful_timeout = 30
worker_tmp_dir = "/tmp"
errorlog = "-"
accesslog = None
# No administrative control socket is needed in the read-only container.
control_socket_disable = True
logconfig_dict = logging_config(Environment().django_log_level)
