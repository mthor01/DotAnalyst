import hashlib

import httpx
import pytest

from dotanalyst import update

SETUP = b"MZ fake setup"


def client(tag: str, checksum: str, asked: list | None = None) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(request.url.path)
        if request.url == update.RELEASES:
            assets = [{"name": n, "browser_download_url": f"https://example.test/{n}"} for n in (update.SETUP, f"{update.SETUP}.sha256")]
            return httpx.Response(200, json={"tag_name": tag, "assets": assets})
        if request.url.path.endswith(".sha256"):
            return httpx.Response(200, text=f"{checksum}  {update.SETUP}\n")
        return httpx.Response(200, content=SETUP)

    return httpx.Client(transport=httpx.MockTransport(answer))


def test_a_newer_release_is_downloaded(tmp_path):
    path = update.download(client("v0.1.10", hashlib.sha256(SETUP).hexdigest().upper()), "0.1.9", tmp_path / "update")
    assert path.read_bytes() == SETUP


def test_the_same_or_an_older_release_is_not(tmp_path):
    assert update.download(client("v0.1.9", "unused"), "0.1.9", tmp_path) is None
    assert update.download(client("v0.0.99", "unused"), "0.1.9", tmp_path) is None


def test_a_setup_downloaded_before_is_used_again(tmp_path):
    # downloaded at an earlier start whose window never closed (the PC was shut down): not downloaded again
    (tmp_path / update.SETUP).write_bytes(SETUP)
    asked: list = []
    path = update.download(client("v0.1.10", hashlib.sha256(SETUP).hexdigest(), asked), "0.1.9", tmp_path)
    assert path.read_bytes() == SETUP and f"/{update.SETUP}" not in asked
    (tmp_path / update.SETUP).write_bytes(SETUP[:3])  # cut off: downloaded again
    path = update.download(client("v0.1.10", hashlib.sha256(SETUP).hexdigest(), asked), "0.1.9", tmp_path)
    assert path.read_bytes() == SETUP and f"/{update.SETUP}" in asked


def test_the_setup_of_the_installed_version_is_removed(tmp_path):
    (tmp_path / update.SETUP).write_bytes(SETUP)
    assert update.download(client("v0.1.10", "unused"), "0.1.10", tmp_path) is None
    assert not (tmp_path / update.SETUP).exists()


def test_no_update_is_installed_while_windows_shuts_down(monkeypatch, tmp_path):
    runs = []
    monkeypatch.setattr(update.subprocess, "Popen", lambda args, **kw: runs.append(args))
    monkeypatch.setattr(update, "shutting_down", lambda: True)
    assert not update.install(tmp_path / "setup.exe") and runs == []  # the next start installs it


def test_a_setup_that_does_not_match_its_checksum_is_not_kept(tmp_path):
    with pytest.raises(ValueError):
        update.download(client("v0.1.10", "0" * 64), "0.1.9", tmp_path)
    assert not (tmp_path / update.SETUP).exists()


def test_a_run_from_the_repo_never_updates():
    assert update.installed_version() is None


def test_an_update_from_the_tray_tells_the_setup_to_go_back_there(monkeypatch, tmp_path):
    runs = []
    monkeypatch.setattr(update.subprocess, "Popen", lambda args, **kw: runs.append(args))
    monkeypatch.setattr(update, "shutting_down", lambda: False)
    assert update.install(tmp_path / "setup.exe")
    update.install(tmp_path / "setup.exe", tray=True)
    assert "/TRAY" not in runs[0] and runs[1][-1] == "/TRAY"
    assert f"/LOG={tmp_path / 'setup.log'}" in runs[0]  # what went wrong, if an update ever fails
