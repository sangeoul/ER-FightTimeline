"""HTTP API smoke tests (no ffmpeg needed)."""
import http.client
import json
import threading

import pytest

from erhp.server import make_server


@pytest.fixture()
def srv(tmp_path):
    s = make_server("127.0.0.1", 0, config_path=str(tmp_path / "hud.json"), data_dir=str(tmp_path / "data"))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def req(srv, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
    c.request(method, path, body=body, headers=headers or {})
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, (json.loads(data) if r.getheader("Content-Type", "").startswith("application/json") else data)


def test_index_and_static(srv):
    code, body = req(srv, "GET", "/")
    assert code == 200 and b"ER Fight Timeline" in body
    assert req(srv, "GET", "/static/app.js")[0] == 200
    assert req(srv, "GET", "/static/..%2Fserver.py")[0] == 404


def test_status_and_config_roundtrip(srv):
    code, s = req(srv, "GET", "/api/status")
    assert code == 200 and "ffmpeg" in s
    code, c = req(srv, "GET", "/api/config")
    cfg = c["config"]
    cfg["bars"][1]["x0"] = 1056
    code, r = req(srv, "PUT", "/api/config", cfg)
    assert code == 200 and r["config"]["bars"][1]["x0"] == 1056
    cfg["bars"][1]["x0"] = -5
    assert req(srv, "PUT", "/api/config", cfg)[0] == 400


def test_upload_validation(srv):
    assert req(srv, "POST", "/api/jobs?name=evil.exe", b"x")[0] == 400
    assert req(srv, "GET", "/api/jobs/zzz")[0] == 404
    assert req(srv, "GET", "/api/jobs")[1] == []


def test_remove_video_and_delete_all(srv):
    import time
    code, job = req(srv, "POST", "/api/jobs?name=fake.mp4", b"not really a video")
    assert code == 201
    jid = job["id"]
    for _ in range(50):  # wait until the worker has given up on it
        st = req(srv, "GET", f"/api/jobs/{jid}")[1]["status"]
        if st not in ("queued", "running"):
            break
        time.sleep(0.1)
    j = req(srv, "GET", "/api/jobs")[1][0]
    assert j["video"] is True and j["bytes"] >= len(b"not really a video")
    assert req(srv, "DELETE", f"/api/jobs/{jid}/video")[0] == 200
    j = req(srv, "GET", "/api/jobs")[1][0]
    assert j["video"] is False
    assert req(srv, "GET", f"/api/jobs/{jid}/video")[0] == 410
    assert req(srv, "POST", f"/api/jobs/{jid}/rerun", {})[0] == 410
    assert req(srv, "DELETE", "/api/jobs")[1] == {"deleted": 1}
    assert req(srv, "GET", "/api/jobs")[1] == []


def test_client_hangup_is_silent(srv, capsys):
    """Browser aborting a video download mid-stream must not print tracebacks."""
    import socket, time
    code, job = req(srv, "POST", "/api/jobs?name=big.mp4", b"\0" * (8 << 20))
    jid = job["id"]
    for _ in range(50):
        if req(srv, "GET", f"/api/jobs/{jid}")[1]["status"] not in ("queued", "running"):
            break
        time.sleep(0.1)
    for _ in range(5):
        s = socket.create_connection(("127.0.0.1", srv.server_address[1]))
        s.sendall(f"GET /api/jobs/{jid}/video HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n".encode())
        s.recv(1000)  # read a little, then hang up like a seeking <video> element
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
        s.close()
    time.sleep(0.5)
    assert req(srv, "GET", "/api/status")[0] == 200  # server still fine
    err = capsys.readouterr().err
    assert "Traceback" not in err and "ConnectionAborted" not in err


def test_foreign_host_rejected(srv):
    assert req(srv, "GET", "/api/status", headers={"Host": "attacker.example"})[0] == 403


def test_summary_empty(srv):
    code, s = req(srv, "GET", "/api/summary")
    assert code == 200 and s["clips"] == 0
