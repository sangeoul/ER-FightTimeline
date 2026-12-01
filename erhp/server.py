"""Local web GUI: stdlib HTTP server + background analysis worker. No third-party deps, no CDN.

Design notes (so it can be hosted later):
  - clips arrive by upload (never by local path), each job lives in its own folder under the data dir
  - all state is JSON on disk; the server can restart without losing results
  - binds to 127.0.0.1 by default and rejects foreign Host headers (DNS-rebinding guard)
To publish, put this behind a real WSGI/ASGI server or reverse proxy and add auth + per-user data dirs.
"""
import json
import mimetypes
import os
import queue
import re
import shutil
import threading
import time
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import __version__
from . import config as config_mod
from . import ffmpeg_setup, fights, layout
from .core import (Cancelled, analyse, detect_geometry, grab_frame_png, grab_frame_rgb, me_below_50,
                   measure_frame, read_hp,
                   session_summary)
from .report import csv_text, report_html

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".flv", ".ts", ".m4v"}
MAX_UPLOAD = int(os.environ.get("ERHP_MAX_UPLOAD_MB", "4096")) * 1024 * 1024
ID_RE = re.compile(r"^[0-9a-f]{12}$")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
FFMPEG_INSTALLER = ffmpeg_setup.Installer()


class JobStore:
    """Jobs on disk: <data>/jobs/<id>/{clip.ext, job.json}. One worker thread analyses them in order."""

    def __init__(self, data_dir, config_path=None):
        self.dir = os.path.join(data_dir, "jobs")
        self.fights_path = os.path.join(data_dir, "fights.csv")
        self.fights_error = None
        os.makedirs(self.dir, exist_ok=True)
        self.config_path = config_path
        self.lock = threading.RLock()
        self.jobs = {}
        self.q = queue.Queue()
        self.cancel = set()
        for jid in sorted(os.listdir(self.dir)):
            p = os.path.join(self.dir, jid, "job.json")
            if ID_RE.match(jid) and os.path.exists(p):
                try:
                    with open(p, encoding="utf-8-sig") as fh:  # tolerate a BOM from hand-edited files
                        job = json.load(fh)
                except (OSError, ValueError):
                    continue
                if job["status"] in ("queued", "running"):  # interrupted by a restart
                    job.update(status="queued", progress=0)
                    self.q.put(jid)
                self.jobs[jid] = job
        if self.jobs:
            self.write_fights()
        threading.Thread(target=self._worker, daemon=True).start()

    # -- persistence
    def path(self, jid, *parts):
        return os.path.join(self.dir, jid, *parts)

    def _save(self, job):
        p = self.path(job["id"], "job.json")
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(job, fh)
        os.replace(p + ".tmp", p)

    def update(self, jid, persist=True, **kw):
        with self.lock:
            job = self.jobs.get(jid)
            if job is None:
                return None
            job.update(kw)
            if persist:
                self._save(job)
            return job

    # -- public API
    # -- fights.csv (one row per finished clip; manual fields live in job["fight"])
    def fight_row(self, job):
        m = dict(job["metrics"])
        if "me_below_50_s" not in m:  # clips analysed before this column existed
            m["me_below_50_s"] = me_below_50(job["rows"], m["deaths"], job["fps"])
        when = fights.fmt_time(job.get("recorded") or job["created"])
        return fights.row(job["name"], when, m, job.get("fight"))

    def fight_rows(self):
        """Rows for all finished clips with a readable HUD, oldest recording first."""
        with self.lock:
            jobs = [j for j in self.jobs.values()
                    if j["status"] == "done" and not j["metrics"].get("hud_warning")]
        jobs.sort(key=lambda j: (j.get("recorded") or j["created"], j["created"]))
        return [self.fight_row(j) for j in jobs]

    def write_fights(self):
        """Keep <data>/fights.csv in sync. If Excel has it open (locked), keep going and say so."""
        try:
            fights.write(self.fights_path, self.fight_rows())
            self.fights_error = None
        except OSError:
            self.fights_error = "fights.csv is open in another program (Excel?) - close it to update it"

    def create(self, filename, fps, names, recorded=None):
        jid = uuid.uuid4().hex[:12]
        os.makedirs(self.path(jid))
        ext = os.path.splitext(filename)[1].lower()
        job = {"id": jid, "name": os.path.basename(filename)[:200], "clip": "clip" + ext,
               "created": time.time(), "status": "uploading", "progress": 0, "fps": fps,
               "names": names, "error": None, "metrics": None, "rows": None, "config_used": None,
               "recorded": recorded or None, "fight": {}}
        with self.lock:
            self.jobs[jid] = job
        return job

    def enqueue(self, jid):
        self.update(jid, status="queued", progress=0, error=None)
        self.q.put(jid)

    def get(self, jid):
        with self.lock:
            return self.jobs.get(jid)

    def list(self):
        with self.lock:
            jobs = sorted(self.jobs.values(), key=lambda j: j["created"], reverse=True)
            out = [{k: v for k, v in j.items() if k != "rows"} for j in jobs]
        for j in out:
            j["video"] = os.path.exists(self.path(j["id"], j["clip"]))
            j["bytes"] = _dir_size(self.path(j["id"]))
        return out

    def drop_video(self, jid):
        """Delete the stored video copy; keep results (rows, metrics, portraits)."""
        job = self.get(jid)
        if job["status"] in ("queued", "running", "uploading"):
            raise ValueError("clip is still being analysed")
        try:
            os.remove(self.path(jid, job["clip"]))
        except FileNotFoundError:
            pass
        except PermissionError:  # Windows: still being streamed to the browser
            raise ValueError("the video is in use (playing?) - pause it and try again")
        return self.update(jid, video_removed=True)

    def delete(self, jid):
        with self.lock:
            job = self.jobs.pop(jid, None)
            self.cancel.add(jid)
        if job:
            shutil.rmtree(self.path(jid), ignore_errors=True)
            if job["status"] == "done":
                self.write_fights()
        return job is not None

    def _worker(self):
        while True:
            jid = self.q.get()
            job = self.get(jid)
            if job is None or job["status"] != "queued":
                continue
            with self.lock:
                self.cancel.discard(jid)
            self.update(jid, status="running", progress=0)
            try:
                cfg = config_mod.load(self.config_path)
                clip = self.path(jid, job["clip"])
                faces, info = [], {}
                rows, reds = read_hp(
                    clip, job["fps"], cfg,
                    progress=lambda f: self.update(jid, persist=False, progress=f),
                    should_stop=lambda: jid in self.cancel, faces_out=faces, info=info)
                self.update(jid, persist=False, geometry=info.get("geometry"))
                m = analyse(rows, reds, job["fps"], cfg)
                for k, png in enumerate(faces):
                    with open(self.path(jid, f"face{k}.png"), "wb") as fh:
                        fh.write(png)
                self.update(jid, status="done", progress=1, metrics=m, rows=rows, config_used=cfg,
                            faces=len(faces) == 3, finished=time.time())
                self.write_fights()
            except Cancelled:
                if self.get(jid):
                    self.update(jid, status="cancelled", progress=0)
            except Exception as e:  # report any failure in the UI instead of killing the worker
                if self.get(jid):
                    self.update(jid, status="error", error=str(e) or e.__class__.__name__)
            if self.get(jid) is None:  # deleted mid-run: ffmpeg had the file open, clean up now
                shutil.rmtree(self.path(jid), ignore_errors=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "erhp/" + __version__
    store = None          # set in serve()
    config_path = None
    local_only = True

    def log_message(self, fmt, *args):  # quiet console; keep it ASCII
        pass

    # -- helpers
    def _send(self, code, body=b"", ctype="application/json", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        headers = headers or {}
        if "Cache-Control" not in headers:
            self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode("utf-8"))

    def _err(self, code, msg):
        self._json({"error": msg}, code)

    def _body_json(self, limit=1 << 20):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("request too large")
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise ValueError("invalid JSON")

    def _host_ok(self):
        if not self.local_only:
            return True
        host = (self.headers.get("Host") or "").strip().lower()
        if host.startswith("["):
            host = host.split("]")[0] + "]"
        else:
            host = host.split(":")[0]
        return host in LOCAL_HOSTS

    def _route(self, method):
        if not self._host_ok():
            return self._err(403, "forbidden host")
        u = urlparse(self.path)
        parts = [p for p in u.path.split("/") if p]
        qs = {k: v[-1] for k, v in parse_qs(u.query).items()}
        try:
            return self._dispatch(method, parts, qs)
        except ValueError as e:
            return self._err(400, str(e))
        except ConnectionError:
            # Browser hung up mid-response (video seek/switch, tab closed). Covers BrokenPipe,
            # ConnectionReset and Windows' ConnectionAborted [WinError 10053]. Nothing to reply to.
            self.close_connection = True
        except Exception as e:
            return self._err(500, str(e) or e.__class__.__name__)

    def do_GET(self):
        self._route("GET")

    def do_HEAD(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def do_PATCH(self):
        self._route("PATCH")

    def do_DELETE(self):
        self._route("DELETE")

    # -- routes
    def _dispatch(self, method, parts, qs):
        if method == "GET" and not parts:
            return self._static("index.html")
        if method == "GET" and len(parts) == 2 and parts[0] == "static":
            return self._static(parts[1])
        if not parts or parts[0] != "api":
            return self._err(404, "not found")
        p = parts[1:]
        if p == ["status"] and method == "GET":
            have = shutil.which("ffmpeg") is not None
            out = {"version": __version__, "ffmpeg": have, "ffmpeg_install": FFMPEG_INSTALLER.status()}
            if not have:
                out["ffmpeg_offer"] = {"version": ffmpeg_setup.VERSION, "mb": ffmpeg_setup.download_mb(),
                                       "source": ffmpeg_setup.SOURCE_PAGE, "can_download": os.name == "nt"}
            return self._json(out)
        if p == ["ffmpeg", "install"] and method == "POST":
            if shutil.which("ffmpeg"):
                return self._json({"started": False, "already": True})
            if os.name != "nt":
                raise ValueError("automatic download is Windows-only; install ffmpeg with your package manager")
            return self._json({"started": FFMPEG_INSTALLER.start()})
        if p == ["config"]:
            if method == "GET":
                return self._json({"config": config_mod.load(self.config_path),
                                   "default": config_mod.default()})
            if method == "PUT":
                return self._json({"config": config_mod.save(self._body_json(), self.config_path)})
        if p == ["summary"] and method == "GET":
            ids = [i for i in qs.get("ids", "").split(",") if i]
            ms = [j["metrics"] for j in self.store.list()
                  if j["status"] == "done" and (not ids or j["id"] in ids)]
            return self._json(session_summary(ms))
        if p == ["measure"] and method == "POST":
            body = self._body_json()
            job = self._job(body.get("id"))
            if not job:
                return
            if not os.path.exists(self.store.path(job["id"], job["clip"])):
                return self._err(410, "the video copy was removed")
            cfg = config_mod.validate(body.get("config") or {})
            geom = self._geometry(job)
            frame = grab_frame_rgb(self.store.path(job["id"], job["clip"]), float(body.get("t", 0)), geom)
            hp, red = measure_frame(frame, layout.place(cfg, *geom["size"]))
            return self._json({"hp": hp, "portrait_red": round(red, 1)})
        if p == ["jobs"]:
            if method == "GET":
                return self._json(self.store.list())
            if method == "DELETE":  # delete everything
                n = 0
                for j in self.store.list():
                    n += self.store.delete(j["id"])
                return self._json({"deleted": n})
            if method == "POST":
                return self._upload(qs)
        if p == ["fights.csv"] and method == "GET":
            body = ("﻿" + fights.csv_text(self.store.fight_rows())).encode("utf-8")
            return self._send(200, body, "text/csv; charset=utf-8", {"Content-Disposition": _attach("fights.csv")})
        if p == ["fights"] and method == "GET":  # status of the on-disk log + manual field choices
            return self._json({"path": self.store.fights_path, "rows": len(self.store.fight_rows()),
                               "error": self.store.fights_error, "choices": fights.CHOICES})
        if p == ["jobs", "videos"] and method == "DELETE":  # free space, keep results
            n = 0
            for j in self.store.list():
                if j["video"] and j["status"] in ("done", "error", "cancelled"):
                    self.store.drop_video(j["id"])
                    n += 1
            return self._json({"removed": n})
        if len(p) >= 2 and p[0] == "jobs":
            job = self._job(p[1])
            if not job:
                return
            jid, sub = job["id"], p[2:]
            if not sub:
                if method == "GET":
                    return self._json(job)
                if method == "DELETE":
                    self.store.delete(jid)
                    return self._json({"ok": True})
                if method == "PATCH":
                    body = self._body_json()
                    kw = {}
                    if "names" in body:
                        kw["names"] = config_mod.normalise_names(body["names"])
                    if isinstance(body.get("fight"), dict):
                        kw["fight"] = dict(job.get("fight") or {}, **fights.clean_manual(body["fight"]))
                    upd = self.store.update(jid, **kw)
                    if "fight" in kw and job["status"] == "done":
                        self.store.write_fights()
                    return self._json(upd)
            if sub == ["video"] and method == "DELETE":
                self.store.drop_video(jid)
                return self._json({"ok": True})
            has_video = os.path.exists(self.store.path(jid, job["clip"]))
            if sub in (["rerun"], ["video"], ["frame"]) and not has_video:
                return self._err(410, "the video copy was removed; upload the clip again")
            if sub == ["rerun"] and method == "POST":
                if job["status"] in ("queued", "running", "uploading"):
                    raise ValueError("job is still in progress")
                body = self._body_json()
                if body.get("fps"):
                    self.store.update(jid, fps=_fps(body["fps"]))
                self.store.enqueue(jid)
                return self._json(self.store.get(jid))
            if sub == ["cancel"] and method == "POST":
                with self.store.lock:
                    self.store.cancel.add(jid)
                if job["status"] == "queued":
                    self.store.update(jid, status="cancelled")
                return self._json({"ok": True})
            if method == "GET" and sub == ["video"]:
                return self._file(self.store.path(jid, job["clip"]))
            if method == "GET" and len(sub) == 2 and sub[0] == "face" and sub[1] in ("0", "1", "2"):
                p = self.store.path(jid, f"face{sub[1]}.png")
                if not os.path.exists(p):
                    return self._err(404, "no portrait (re-analyse this clip)")
                with open(p, "rb") as fh:  # URL carries ?v=<finished>, so it's safe to cache
                    return self._send(200, fh.read(), "image/png", {"Cache-Control": "private, max-age=86400"})
            if method == "GET" and sub == ["frame"]:
                png = grab_frame_png(self.store.path(jid, job["clip"]), float(qs.get("t", 1)), self._geometry(job))
                return self._send(200, png, "image/png")
            if method == "GET" and sub == ["fight.csv"]:
                if job["status"] != "done":
                    raise ValueError("job is not finished")
                stem = os.path.splitext(job["name"])[0]
                body = ("﻿" + fights.csv_text([self.store.fight_row(job)])).encode("utf-8")
                return self._send(200, body, "text/csv; charset=utf-8",
                                  {"Content-Disposition": _attach(stem + "_fight.csv")})
            if method == "GET" and sub in (["csv"], ["report"]):
                if job["status"] != "done":
                    raise ValueError("job is not finished")
                stem = os.path.splitext(job["name"])[0]
                if sub == ["csv"]:
                    body = ("﻿" + csv_text(job["rows"], job["names"])).encode("utf-8")
                    return self._send(200, body, "text/csv; charset=utf-8",
                                      {"Content-Disposition": _attach(stem + "_hp.csv")})
                faces = None
                if job.get("faces"):
                    faces = []
                    for k in range(3):
                        with open(self.store.path(jid, f"face{k}.png"), "rb") as fh:
                            faces.append(fh.read())
                body = report_html(job["name"], job["rows"], job["metrics"], job["names"],
                                   job["config_used"], faces).encode("utf-8")
                return self._send(200, body, "text/html; charset=utf-8",
                                  {"Content-Disposition": _attach(stem + "_hp.html")})
        return self._err(404, "not found")

    def _geometry(self, job):
        """Decode geometry of a job; detected now (and remembered) if it was never analysed."""
        if job.get("geometry") or job.get("crop") or job.get("status") == "done":
            return layout.legacy(job)
        geom = detect_geometry(self.store.path(job["id"], job["clip"]))
        self.store.update(job["id"], persist=False, geometry=geom)
        return geom

    def _job(self, jid):
        if not isinstance(jid, str) or not ID_RE.match(jid):
            self._err(404, "no such job")
            return None
        job = self.store.get(jid)
        if not job:
            self._err(404, "no such job")
        return job

    def _upload(self, qs):
        name = os.path.basename(qs.get("name", "clip.mp4").replace("\\", "/"))
        if os.path.splitext(name)[1].lower() not in VIDEO_EXT:
            raise ValueError("unsupported file type: " + name)
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            raise ValueError("empty upload")
        if n > MAX_UPLOAD:
            raise ValueError("file too large")
        names = config_mod.normalise_names(qs["names"]) if qs.get("names") else \
            config_mod.load(self.config_path)["names"]
        recorded = None
        try:  # the browser sends the original file's last-modified time (ms) = when it was recorded
            recorded = float(qs["mtime"]) / 1000.0 if qs.get("mtime") else None
            if recorded is not None and not (946684800 < recorded < time.time() + 86400):
                recorded = None  # outside 2000..tomorrow: ignore
        except ValueError:
            recorded = None
        job = self.store.create(name, _fps(qs.get("fps", 15)), names, recorded)
        left = n
        try:
            with open(self.store.path(job["id"], job["clip"]), "wb") as fh:
                while left > 0:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise ValueError("upload interrupted")
                    fh.write(chunk)
                    left -= len(chunk)
        except Exception:
            self.store.delete(job["id"])
            raise
        self.store.enqueue(job["id"])
        return self._json(self.store.get(job["id"]), 201)

    def _static(self, name):
        if "/" in name or "\\" in name or name.startswith("."):
            return self._err(404, "not found")
        path = os.path.join(WEB_DIR, name)
        if not os.path.isfile(path):
            return self._err(404, "not found")
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        with open(path, "rb") as fh:
            self._send(200, fh.read(), ctype)

    def _file(self, path):
        """Serve a file with HTTP Range support so <video> can seek."""
        size = os.path.getsize(path)
        ctype = mimetypes.guess_type(path)[0] or "video/mp4"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        code = 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
            if not m or (not m.group(1) and not m.group(2)):
                return self._send(416, b"", ctype, {"Content-Range": f"bytes */{size}"})
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end:
                return self._send(416, b"", ctype, {"Content-Range": f"bytes */{size}"})
            code = 206
        length = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as fh:
            fh.seek(start)
            while length > 0:
                chunk = fh.read(min(length, 1 << 20))
                if not chunk:
                    break
                self.wfile.write(chunk)
                length -= len(chunk)


def _dir_size(path):
    total = 0
    try:
        for e in os.scandir(path):
            if e.is_file():
                total += e.stat().st_size
    except OSError:
        pass
    return total


def _fps(v):
    v = float(v)
    if not 1 <= v <= 60:
        raise ValueError("fps must be between 1 and 60")
    return v


def _attach(filename):
    from urllib.parse import quote
    ascii_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


class _Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        """Don't print tracebacks when the browser simply hung up; print anything else."""
        import sys
        if isinstance(sys.exc_info()[1], ConnectionError):
            return
        super().handle_error(request, client_address)


def make_server(host="127.0.0.1", port=8765, config_path=None, data_dir=None):
    data_dir = data_dir or os.environ.get("ERHP_DATA") or os.path.join(config_mod.ROOT, "data")
    mimetypes.add_type("application/javascript", ".js")  # Windows registry can map these wrongly
    mimetypes.add_type("text/css", ".css")
    mimetypes.add_type("text/html", ".html")
    mimetypes.add_type("video/mp4", ".mp4")
    mimetypes.add_type("video/x-matroska", ".mkv")
    handler = type("BoundHandler", (Handler,), {
        "store": None,
        "config_path": config_path,
        "local_only": host in LOCAL_HOSTS,
    })
    srv = _Server((host, port), handler)  # bind first: raises OSError if the port is taken
    srv.daemon_threads = True
    handler.store = JobStore(data_dir, config_path)  # only start the worker once we own the port
    return srv


def _already_running(host, port):
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=1) as r:
            return b'"version"' in r.read()
    except Exception:
        return False


def serve(host="127.0.0.1", port=8765, open_browser=True, config_path=None):
    srv = None
    for p in range(port, port + 10):
        try:
            srv = make_server(host, p, config_path)
            break
        except OSError:
            if host in LOCAL_HOSTS and _already_running(host, p):
                url = f"http://127.0.0.1:{p}/"
                print("ER Fight Timeline is already running at", url, "- opening it.")
                if open_browser:
                    webbrowser.open(url)
                return 0
    if srv is None:
        print(f"Could not open a port between {port} and {port + 9}.")
        return 1
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{srv.server_address[1]}/"
    print("ER Fight Timeline GUI running at", url)
    if host not in LOCAL_HOSTS:
        print("WARNING: listening on", host, "- anyone on your network can use it (no login).")
    if shutil.which("ffmpeg") is None:
        print("ffmpeg (video reader) is not installed yet - the browser page offers a one-time download.")
    print("Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        srv.server_close()
    return 0
