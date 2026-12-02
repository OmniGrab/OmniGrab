"""
OmniGrab - download videos, audio, thumbnails and subtitles from YouTube,
Instagram, TikTok, Facebook, X/Twitter, Reddit, Vimeo, Twitch and 1000+ more sites,
convert files, make subtitles, and make clips (the clip studio, in clipping/).

Use it for your own content, Creative Commons content, or content you have
permission to download. Respect each site's terms and copyright law.

Where things are:
  core/        shared settings, helpers, security checks, media tools (ffmpeg), the job queue, AI helper, languages
  download/    downloading from links
  convert/     converting files
  subtitles/   Subtitle Studio and the speech engine
  clipping/    the clip studio
  posting/     connected YouTube / TikTok / Instagram accounts, captions and hashtags
  ui.html      the app's screen; this file runs the local server and opens the window

Setup:   pip install -U yt-dlp        (optional: pip install pywebview)
FFmpeg:  winget install Gyan.FFmpeg
Run:     python app/omnigrab.py   (from the main OmniGrab folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # the feature folders next to this file

from core.app import *  # noqa: E402,F401,F403 - settings, helpers and tools
from core.queue import QueueBase  # noqa: E402
from download.jobs import DownloadJobs  # noqa: E402
from convert.jobs import ConvertJobs  # noqa: E402
from subtitles.jobs import SubtitleJobs  # noqa: E402
from core import update as appupdate  # noqa: E402 - new OmniGrab versions from GitHub Releases
import clipping  # noqa: E402 - The clip studio, the whole clip studio (clipping/engine)


class Engine(DownloadJobs, ConvertJobs, SubtitleJobs, QueueBase):
    """Every kind of job OmniGrab runs, on one queue."""


engine = Engine()


TOKEN = secrets.token_urlsafe(32)      # sent by the page in the X-Token header
SESSION = secrets.token_urlsafe(32)    # HttpOnly + SameSite=Strict cookie, never readable by page scripts
PORT = 0
LAST_PING = time.time()
BYE = False
THUMB_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif", "image/avif", "image/bmp")
SEC_HEADERS = {
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=()",
    "Cache-Control": "no-store",
}
LOCK_CSP = "default-src 'none'; frame-ancestors 'none'"


# ------------------------------------------------------------------ http
class Handler(BaseHTTPRequestHandler):
    server_version = "OmniGrab"
    sys_version = ""
    timeout = 30  # drop slow or stalled connections

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", csp=LOCK_CSP, cookie=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", csp)
        for k, v in SEC_HEADERS.items():
            self.send_header(k, v)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def _guard(self):
        """Blocks DNS-rebinding (Host) and cross-site requests (Origin / Sec-Fetch-Site)."""
        host = (self.headers.get("Host") or "").lower()
        if host not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            self._send(403, {"error": "bad host"})
            return False
        sfs = self.headers.get("Sec-Fetch-Site")
        if sfs and sfs not in ("same-origin", "none"):
            self._send(403, {"error": "cross-site request blocked"})
            return False
        org = self.headers.get("Origin")
        if org and org not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            self._send(403, {"error": "bad origin"})
            return False
        return True

    def _cookie_ok(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "og_session":
                try:
                    return secrets.compare_digest(v, SESSION)
                except TypeError:
                    return False
        return False

    def _authed(self, need_token=True):
        ok = self._cookie_ok()
        if ok and need_token:
            try:
                ok = secrets.compare_digest(self.headers.get("X-Token") or "", TOKEN)
            except TypeError:
                ok = False
        if not ok:
            self._send(401, {"error": "unauthorized"})
        return ok

    def do_GET(self):
        if not self._guard():
            return
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            try:
                with open(os.path.join(RES_DIR, "ui.html"), "r", encoding="utf-8") as f:
                    raw = f.read()
                nonce = secrets.token_urlsafe(16)
                html = raw.replace("__TOKEN__", TOKEN).replace("__NONCE__", nonce)
                csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; "
                       "img-src 'self' data:; media-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
                       "form-action 'none'; frame-ancestors 'none'"
                       + (f"; frame-src http://127.0.0.1:{clipping.state['port']}" if clipping.state["port"] else ""))
                self._send(200, html, "text/html; charset=utf-8", csp=csp,
                           cookie=f"og_session={SESSION}; HttpOnly; SameSite=Strict; Path=/")
            except Exception:
                self._send(500, "The app files are incomplete. Please re-download OmniGrab.", "text/plain")
            return
        if path == "/api/thumb":
            if self._authed(need_token=False):
                self.thumb()
            return
        if path == "/api/lthumb":
            if self._authed(need_token=False):
                tid = (urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("id") or [""])[0]
                fp = os.path.join(THUMB_DIR, tid + ".jpg")
                if re.fullmatch(r"[0-9a-f]{24}", tid) and os.path.isfile(fp):
                    with open(fp, "rb") as f:
                        self._send(200, f.read(), "image/jpeg", csp="default-src 'none'; sandbox")
                else:
                    self._send(404, {"error": "no thumbnail"})
            return
        if not self._authed():
            return
        if path == "/api/state":
            self._send(200, engine.state())
        else:
            self._send(404, {"error": "not found"})




    def thumb(self):
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        try:
            data, ctype = sec.safe_fetch((qs.get("u") or [""])[0], 6_000_000, timeout=10)
            if ctype not in THUMB_TYPES:
                raise sec.ValidationError("not an image")
            self._send(200, data, ctype, csp="default-src 'none'; sandbox")
        except Exception:
            self._send(404, {"error": "no thumbnail"})

    def do_POST(self):
        if not self._guard():
            return
        path = urllib.parse.urlparse(self.path).path
        # the page-close beacon cannot send custom headers, so it is accepted on the cookie alone
        if not self._authed(need_token=path != "/api/bye"):
            return
        if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
            self._send(415, {"error": "JSON only"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._send(400, {"error": "bad length"})
            return
        if n < 0 or n > MAX_BODY:
            self._send(413, {"error": "request too large"})
            return
        try:
            data = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except ValueError:
            self._send(400, {"error": "bad json"})
            return
        if not isinstance(data, dict):
            self._send(400, {"error": "bad request"})
            return
        try:
            res = self.route(path, data)
        except (KeyError, TypeError, AttributeError):
            self._send(400, {"error": "Invalid request."})
            return
        except Exception as e:
            msg, fix = friendly_error(e)
            self._send(400, {"error": msg, "fix": fix, "raw": ANSI_RE.sub("", str(e)).strip()[:600]})
            return
        self._send(200, res)

    @staticmethod
    def _id(d):
        try:
            return int(d.get("id"))
        except (TypeError, ValueError):
            raise ValueError("Invalid request.")

    def route(self, path, d):
        global LAST_PING, BYE
        e = engine
        if path == "/api/ping":
            LAST_PING, BYE = time.time(), False
        elif path == "/api/bye":
            BYE = True
            LAST_PING = time.time()
        elif path == "/api/quit":
            threading.Timer(0.4, lambda: os._exit(0)).start()
        elif path == "/api/update_check":
            # A newer OmniGrab on GitHub Releases? The page asks on start (once a day) and from Settings.
            if not d.get("force") and not e.settings.get("app_updates", True):
                return {"ok": True, "enabled": False, "available": False}
            r = appupdate.check(force=bool(d.get("force")))
            skip = str(e.settings.get("skip_version") or "")
            return dict(r, skipped=bool(not d.get("force") and r.get("latest") and r.get("latest") == skip))
        elif path == "/api/update_skip":
            v = str(d.get("version") or "")[:40]
            e.settings["skip_version"] = v if appupdate.VER_RE.match(v) else ""
            save_json(SETTINGS_FILE, e.settings)
        elif path == "/api/update_install":
            return appupdate.install(log, lambda: os._exit(0))
        elif path == "/api/update_status":
            return appupdate.status()
        elif path == "/api/update_open":
            info = appupdate.build_info()
            if not info["repo"]:
                return {"ok": False}
            import webbrowser
            return {"ok": bool(webbrowser.open(f"https://github.com/{info['repo']}/releases/latest"))}
        elif path == "/api/clipping":
            return clipping.public()
        elif path == "/api/clipping_install":
            # The clip studio's parts (fastapi, uvicorn, SQLAlchemy, ...) from requirements.txt, then it is started again.
            if FROZEN:
                return {"ok": False, "msg": "This app was built without the clip studio parts. Make it again with 'Install on Windows', 'Install on Mac' or 'Install on Linux' in the OmniGrab folder."}
            req = os.path.join(BASE_DIR if FROZEN else os.path.dirname(BASE_DIR), "requirements.txt")   # the main folder
            if not os.path.isfile(req):
                return {"ok": False, "msg": "requirements.txt is missing from the OmniGrab folder. Download OmniGrab again."}
            base = [sys.executable, "-m", "pip", "install", "-U", "-q", "--no-input", "--disable-pip-version-check"]
            flags = 0x08000000 if WIN else 0
            r = subprocess.run(base + ["--only-binary=:all:", "-r", req], capture_output=True, text=True, timeout=1800, creationflags=flags)
            if r.returncode:
                log(f"clip studio install (wheels only) failed: {(r.stderr or r.stdout or '')[-800:]}")
                r = subprocess.run(base + ["-r", req], capture_output=True, text=True, timeout=1800, creationflags=flags)
            importlib.invalidate_caches()
            if r.returncode:
                tail = (r.stderr or r.stdout or "").strip().splitlines()
                log(f"clip studio install failed: {(r.stderr or r.stdout or '')[-1500:]}")
                return {"ok": False, "msg": "The install failed: " + (tail[-1][:200] if tail else "check your internet connection.")}
            clipping.restart()
            return {"ok": True, "msg": "Installed. Starting the clip studio…"}
        elif path == "/api/clipping_open":
            # A link clicked inside the clip studio: websites and account sign-ins open in the computer's browser.
            url = str(d.get("url") or "").strip()
            ck = f"http://127.0.0.1:{clipping.state['port']}/oauth/"
            ok = (len(url) <= 2000 and not any(ch in url for ch in "\r\n\t \\")
                  and (re.match(r"^https://[A-Za-z0-9.-]+(:\d+)?(/|$)", url) or
                       (clipping.state["port"] and re.match(re.escape(ck) + r"(youtube|tiktok|instagram)/start/?$", url))))
            import webbrowser
            return {"ok": bool(ok) and bool(webbrowser.open(url))}
        elif path == "/api/info":
            if not HEAVY.acquire(blocking=False):
                raise ValueError("OmniGrab is busy. Try again in a moment.")
            try:
                return e.info(d["url"], bool(d.get("playlist")))
            finally:
                HEAVY.release()
        elif path == "/api/add":
            return e.add(d.get("urls"), d.get("opts", {}), bool(d.get("start")))
        elif path == "/api/lang_pack":
            pk = langpk.packs(LANG_DIRS).get(str(d.get("code") or ""))
            if not pk:
                raise ValueError("This language is not installed.")
            return pk
        elif path == "/api/lang_make":
            # one AI key for the whole app: the one set in Clips > Clip settings > AI
            if not clipping.ai_ready():
                return {"ok": False, "msg": "Add an AI key first: Clips > Clip settings > AI."}
            with LANG_MAKE_LOCK:
                if langpk.MAKE["state"] == "running":
                    return {"ok": False, "msg": "A language is already being made."}
                langpk.MAKE.update(state="running", done=0, total=0, msg="", code="")
            name = sec.clean_text(d.get("name"), 40)

            def work():
                try:
                    code = langpk.make_pack(name, langpk.load_master(LANG_DIRS), clipping.AI_CFG, LANG_DIRS[1], clipping.ai_post, clipping.AI_BASES,
                                          lambda a, b: langpk.MAKE.update(done=a, total=b))
                    langpk.MAKE.update(state="done", code=code, msg="")
                except Exception as ex:
                    langpk.MAKE.update(state="error", msg=str(ex)[:200])
            threading.Thread(target=work, daemon=True).start()
            return {"ok": True}
        elif path == "/api/lang_make_status":
            return dict(langpk.MAKE)
        elif path == "/api/lang_remove":
            code = str(d.get("code") or "")
            if not code.startswith("xx-") or not langpk.CODE_RE.match(code):
                raise ValueError("Only languages you made can be removed.")
            p = os.path.join(LANG_DIRS[1], code + ".json")
            if os.path.isfile(p):
                os.remove(p)
            return {"ok": True}
        elif path == "/api/pick_files":
            return {"paths": pick_files(sec.clean_text(d.get("kind", "media"), 10), bool(d.get("multi")))}
        elif path == "/api/media_info":
            p = media.clean_media_path(d.get("path"), media.MEDIA_EXT, EXTRA_FORBIDDEN)
            i = media.probe(p)
            i.update(name=os.path.basename(p), path=p, options=media.convert_options(i, p),
                     thumb=e.local_thumb(p) if i.get("has_video") else "")
            return i
        elif path == "/api/convert_add":
            return e.add_convert(d.get("files"), d.get("opts", {}))
        elif path == "/api/sub_engine":
            return e.sub_engine()
        elif path == "/api/speech_prepare":
            return e.speech_prepare(d.get("model") or "base", bool(d.get("fresh")))
        elif path == "/api/install_vcredist":
            if not WIN:
                return {"ok": False}
            return {"ok": run_in_console(["winget", "install", "-e", "--id", "Microsoft.VCRedist.2015+.x64",
                                          "--accept-source-agreements", "--accept-package-agreements"])}
        elif path == "/api/log_tail":
            try:
                with open(LOG_FILE, encoding="utf-8", errors="replace") as f:
                    lines = f.read().splitlines()[-40:]
            except OSError:
                lines = []
            home = os.path.expanduser("~")
            return {"text": "\n".join(l.replace(home, "~") for l in lines)}
        elif path == "/api/sub_install":
            if FROZEN:
                return {"ok": False, "msg": "This is the built app, so the speech engine comes with the build. Make it again with the 'Install on ...' file for your computer."}
            r = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "-q", "--only-binary=:all:", "--no-input", "--disable-pip-version-check",
                                "sherpa-onnx"], capture_output=True, text=True, timeout=1200, creationflags=0x08000000 if WIN else 0)
            importlib.invalidate_caches()
            if r.returncode:
                log(f"speech engine install failed: {(r.stderr or r.stdout or '')[-800:]}")
            return {"ok": r.returncode == 0, "msg": "Speech engine installed." if r.returncode == 0 else "The install failed. Check your internet connection."}
        elif path == "/api/sub_transcribe":
            return e.add_transcribe(d.get("path"), d.get("opts", {}))
        elif path == "/api/sub_result":
            return e.task_result(self._id(d))
        elif path == "/api/sub_rechunk":
            return e.sub_rechunk(d.get("segments"), d.get("words"))
        elif path == "/api/sub_import":
            return e.sub_import(d.get("path"))
        elif path == "/api/sub_export":
            return e.sub_export(d.get("path"), d.get("segments"), d.get("formats"), d.get("style"), d.get("folder"))
        elif path == "/api/sub_preview":
            if not HEAVY.acquire(blocking=False):
                raise ValueError("OmniGrab is busy. Try again in a moment.")
            try:
                return e.sub_preview(d.get("path"), d.get("segment"), d.get("style"), d.get("time"))
            finally:
                HEAVY.release()
        elif path == "/api/sub_burn":
            return e.add_burn(d.get("path"), d.get("segments"), d.get("style"), d.get("opts", {}), d.get("folder"))
        elif path == "/api/cancel":
            e.cancel(self._id(d))
        elif path == "/api/remove":
            e.remove(self._id(d))
        elif path == "/api/retry":
            e.retry(self._id(d))
        elif path == "/api/start_all":
            e.start_all()
        elif path == "/api/cancel_all":
            e.cancel_all()
        elif path == "/api/clear_finished":
            e.clear_finished()
        elif path == "/api/settings":
            e.save_settings(d)
        elif path == "/api/folder_info":
            return folder_info(d.get("path", ""))
        elif path == "/api/pick_folder":
            return {"path": pick_folder(sec.clean_text(d.get("initial", ""), 240))}
        elif path == "/api/open":
            return {"ok": e.open_safe(d.get("path", ""))}
        elif path == "/api/clear_history":
            e.history = []
            save_json(HISTORY_FILE, [])
        elif path == "/api/wipe":
            e.wipe()
        elif path == "/api/diagnose":
            return e.diagnose()
        elif path == "/api/install_deno":
            if WIN:
                run_in_console(["winget", "install", "-e", "--id", "DenoLand.Deno", "--accept-source-agreements", "--accept-package-agreements"])
        elif path == "/api/repair":
            if FROZEN:
                return {"ok": False, "msg": "This is the built app. Turn on the GitHub helper option below, or make it again with the 'Install on ...' file for your computer."}
            ok = pip_install_ytdlp()
            return {"ok": ok, "msg": "Repaired. Restart OmniGrab." if ok else "The repair failed. Check your internet connection."}
        elif path == "/api/install_ffmpeg":
            if WIN:
                run_in_console(["winget", "install", "-e", "--id", "Gyan.FFmpeg", "--accept-source-agreements", "--accept-package-agreements"])
        elif path == "/api/update_ytdlp":
            if FROZEN:
                return {"ok": False, "msg": "This is the built app. Make it again with the 'Install on ...' file for your computer to get the latest yt-dlp."}
            ok = pip_install_ytdlp()
            return {"ok": ok, "msg": "yt-dlp updated. Restart the app." if ok else "Update failed."}
        else:
            raise ValueError("Unknown action")
        return {"ok": True}


# ------------------------------------------------------------------ launch
def find_browser():
    cands = []
    if WIN:
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env, "")
            for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                        r"BraveSoftware\Brave-Browser\Application\brave.exe"):
                cands.append(os.path.join(base, rel))
    elif sys.platform == "darwin":
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    else:
        cands += [shutil.which(x) or "" for x in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")]
    return next((c for c in cands if c and os.path.isfile(c)), None)


def launch_ui(url):
    try:
        import webview  # optional: native window
        webview.create_window(APP_NAME, url, width=1260, height=860, min_size=(980, 680))
        webview.start()
        os._exit(0)
    except ImportError:
        pass
    except Exception as ex:
        log(f"launch_ui: {type(ex).__name__}: {ex}")
    exe = find_browser()
    if exe:
        prof = os.path.join(APP_DIR, "profile")
        os.makedirs(prof, exist_ok=True)
        subprocess.Popen([exe, f"--app={url}", "--window-size=1260,860", f"--user-data-dir={prof}",
                          "--no-first-run", "--no-default-browser-check"])
    else:
        import webbrowser
        webbrowser.open(url)


def auto_update():
    s = engine.settings
    if FROZEN or not s.get("auto_update", True):
        return
    if time.time() - float(s.get("last_update_check", 0)) < 20 * 3600:
        return
    try:
        pip_install_ytdlp()
        s["last_update_check"] = time.time()
        save_json(SETTINGS_FILE, s)
    except Exception as ex:
        log(f"auto_update: {type(ex).__name__}: {ex}")


def main():
    global PORT
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    engine.start()
    clipping.start(APP_DIR, MODEL_DIR, f"http://127.0.0.1:{PORT}", media.tool("ffmpeg"), log, pick_folder)
    threading.Thread(target=auto_update, daemon=True).start()
    launch_ui(f"http://127.0.0.1:{PORT}/")
    while True:  # exit automatically once the window is closed and nothing is downloading
        time.sleep(1)
        idle = time.time() - LAST_PING
        if idle > (8 if BYE else 180) and not engine.active_count() and not clipping.busy():
            os._exit(0)


if __name__ == "__main__":
    main()
