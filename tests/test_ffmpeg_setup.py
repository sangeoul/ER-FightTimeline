"""ffmpeg one-time download: tested against a local fake server (no internet)."""
import functools
import hashlib
import http.server
import os
import subprocess
import threading
import zipfile

import pytest

from erhp import ffmpeg_setup as fs

pytestmark = pytest.mark.skipif(os.name != "nt", reason="downloader uses Windows curl.exe/tar.exe")
INNER = fs._INNER
FAKE_EXE = b"MZ fake ffmpeg for tests"


@pytest.fixture()
def served(tmp_path):
    """Serve tmp_path/www over http://127.0.0.1:<port>/."""
    www = tmp_path / "www"
    www.mkdir()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(www))
    handler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield www, f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()
    srv.server_close()


def _make_tree(root):
    b = root / INNER / "bin"
    b.mkdir(parents=True)
    (b / "ffmpeg.exe").write_bytes(FAKE_EXE)
    (root / INNER / "LICENSE").write_text("GPL test licence")


def _src(path, url, kind):
    data = path.read_bytes()
    return {"kind": kind, "url": url, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _zip(www, tmp_path):
    tree = tmp_path / "tree_zip"
    _make_tree(tree)
    z = www / "ff.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in tree.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(tree).as_posix())
    return z


def test_zip_download_verify_install(served, tmp_path):
    www, base = served
    z = _zip(www, tmp_path)
    dest = tmp_path / "app" / "ffmpeg"
    stages = []
    exe = fs.install(progress=lambda s, f: stages.append(s), sources=[_src(z, base + "ff.zip", "zip")],
                     dest_dir=str(dest), check_runs=False)
    assert open(exe, "rb").read() == FAKE_EXE
    assert (dest / "LICENSE.txt").exists() and (dest / "ABOUT_FFMPEG.txt").exists()
    assert {"downloading", "verifying", "unpacking"} <= set(stages)
    assert [p.name for p in dest.iterdir() if p.name.startswith("erhp_ffmpeg_")] == []  # temp cleaned


def test_tampered_file_is_rejected(served, tmp_path):
    www, base = served
    z = _zip(www, tmp_path)
    src = _src(z, base + "ff.zip", "zip")
    src["sha256"] = "0" * 64
    dest = tmp_path / "app" / "ffmpeg"
    with pytest.raises(fs.InstallError, match="integrity"):
        fs.install(sources=[src], dest_dir=str(dest), check_runs=False)
    assert not (dest / "ffmpeg.exe").exists()


def test_7z_path_and_fallback_to_zip(served, tmp_path):
    if not fs._tar_reads_7z():
        pytest.skip("this Windows tar can't read 7z")
    www, base = served
    tree = tmp_path / "tree_7z"
    _make_tree(tree)
    seven = www / "ff.7z"
    r = subprocess.run([fs._tool("tar.exe"), "--format", "7zip", "-cf", str(seven), "-C", str(tree), INNER], capture_output=True)
    if r.returncode != 0:
        pytest.skip("this tar can't write 7z: " + r.stderr.decode(errors="replace"))
    dest = tmp_path / "a" / "ffmpeg"
    exe = fs.install(sources=[_src(seven, base + "ff.7z", "7z")], dest_dir=str(dest), check_runs=False)
    assert open(exe, "rb").read() == FAKE_EXE
    # a broken 7z source (404) falls back to the zip
    z = _zip(www, tmp_path)
    broken = {"kind": "7z", "url": base + "missing.7z", "bytes": 10, "sha256": "1" * 64}
    dest2 = tmp_path / "b" / "ffmpeg"
    exe2 = fs.install(sources=[broken, _src(z, base + "ff.zip", "zip")], dest_dir=str(dest2), check_runs=False)
    assert open(exe2, "rb").read() == FAKE_EXE


def test_pinned_sources_look_sane():
    for s in fs.SOURCES:
        assert s["url"].startswith("https://github.com/GyanD/codexffmpeg/releases/download/" + fs.VERSION + "/")
        assert len(s["sha256"]) == 64 and int(s["sha256"], 16) >= 0
