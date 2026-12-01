import signal
import sys

import pytest
import uvicorn

from dotanalyst import restart


@pytest.fixture
def at_exit(monkeypatch):
    found = []
    monkeypatch.setattr(restart.atexit, "register", lambda *args, **kwargs: found.append((args, kwargs)))
    return found


def test_a_server_uvicorn_runs_from_a_shell_stops_and_starts_again_with_the_same_command(at_exit):
    server = uvicorn.Server(uvicorn.Config(app=None))
    before = signal.signal(signal.SIGINT, server.handle_exit)  # what uvicorn.run sets while it serves
    try:
        assert restart.restart_server() is True
    finally:
        signal.signal(signal.SIGINT, before)
    assert server.should_exit  # the graceful stop of Ctrl+C, without the KeyboardInterrupt a signal ends in
    assert at_exit == [((restart.subprocess.call, [sys.executable, *sys.orig_argv[1:]]), {"env": restart.SHELL_ENV})]


def test_without_uvicorn_on_ctrl_c_nothing_restarts(at_exit):
    # the desktop app runs uvicorn on a thread, where it handles no signal
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
    assert restart.restart_server() is False
    assert at_exit == []
