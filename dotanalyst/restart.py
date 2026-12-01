"""The Settings page's Restart server: a server run with uvicorn from a shell (uv run uvicorn dotanalyst.api:app)
stops as on Ctrl+C and starts again with the same command, in the same console."""
import atexit
import os
import signal
import subprocess
import sys

import uvicorn

# the environment the shell gave, from before api.py's load_env: the new server reads .env afresh, so a changed key counts
SHELL_ENV = dict(os.environ)


def running_server() -> uvicorn.Server | None:
    """The uvicorn server serving this app from a shell: its Ctrl+C handler is a method of it. None in the desktop app,
    which runs uvicorn on a thread, where it handles no signal."""
    owner = getattr(signal.getsignal(signal.SIGINT), "__self__", None)
    return owner if isinstance(owner, uvicorn.Server) else None


def restart_server() -> bool:
    """Stop the server gracefully (poller and parser it started too) and, once the process ends, run its command line
    again and wait for it, so the terminal keeps the new server, its output and Ctrl+C. False when nothing can restart.
    Each restart leaves the old process waiting under the new one until that ends."""
    server = running_server()
    if server is None:
        return False
    # orig_argv, not argv: uvicorn's launcher gives argv[0] without its .exe, a file that does not exist. The interpreter
    # is the venv's (sys.executable), not the base one orig_argv starts with, which has no packages
    atexit.register(subprocess.call, [sys.executable, *sys.orig_argv[1:]], env=SHELL_ENV)
    server.should_exit = True  # not a signal: uvicorn would raise it again once stopped, a KeyboardInterrupt
    return True
