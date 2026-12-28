"""從「專用的 Chrome 身分」讀出網站的登入狀態（cookie），只放在記憶體裡。

為什麼要這樣：Windows 的 Chrome 把登入資料加密了，別的程式不能直接讀你平常那個 Chrome。
所以另外開一個只給 AI 用的 Chrome 身分（資料夾在 %USERPROFILE%\\.ai-chrome），只在裡面登入 Muse 和 Google。
這支程式在背景開那個身分、從 Chrome 裡面讀出 cookie，讀完就關掉。你平常的 Chrome 完全不碰。

帳號（第幾個身分、狀態）在 accounts.py。

身分（2026-12 實測）：同一個 Muse 登入，網站原本看到三種身分：登入用的 Chrome 視窗（Windows、Chrome 159）、
這支在背景開的 Chrome（User-Agent 寫 HeadlessChrome）、muse-cli（寫死 Mac 的 Chrome 153，sec-ch-ua 又說 154、macOS）。
同一個登入一下 Windows、一下 Mac，很像 cookie 被偷到別台電腦用，Muse（Meta）會把登入作廢：常常「沒有登入」。
所以背景開的 Chrome、muse-cli（muse_identity.py）都用 browser_identity()：這台電腦裝的 Chrome 的身分。
"""
import base64
import contextlib
import functools
import http.cookiejar
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import websocket  # websocket-client

from accounts import claim, folder_in_use, note_login, profile
from locks import file_lock
import login_pending

CHROME_PATHS = [
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
]


START_WAIT = 90   # 等背景的 Chrome 開好最多幾秒：電腦很忙時要很久（2026-12 實測：以前只等 30 秒，一天失敗好幾次）
STARTS = 2        # 開不起來最多試幾次
LEFTOVER_WAIT = 10  # 等留下來的背景 Chrome 自己關好最多幾秒，等不到就強制關掉
CLOSE_WAIT = 30   # 等背景的 Chrome 關好最多幾秒：還沒關好就再開，會被當成「視窗還開著」


class LoginError(Exception):
    """讀不到登入狀態。訊息就是要給使用者看的那句話。"""


class Refused(LoginError):
    """Chrome 開好了，但不接受這個指令（再試一次也一樣）"""


class WindowOpen(LoginError):
    """這個帳號的專用 Chrome 視窗（使用者看得到的那個）還開著"""


def find_chrome() -> str:
    for path in CHROME_PATHS:
        if path.is_file():
            return str(path)
    raise LoginError("找不到 Chrome：請先安裝 Google Chrome")


def chrome_policy_block() -> str | None:
    """公司給 Chrome 的設定（群組原則）禁止遠端偵錯時，回傳給使用者看的說明（跟 doctor.ps1 的 Get-ChromePolicyBlock 一樣）"""
    try:
        import winreg
    except ImportError:
        return None
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Policies\Google\Chrome") as key:
                values = {}
                for name in ("RemoteDebuggingAllowed", "DeveloperToolsAvailability"):
                    try:
                        values[name] = winreg.QueryValueEx(key, name)[0]
                    except OSError:
                        pass
        except OSError:
            continue
        if values.get("RemoteDebuggingAllowed") == 0 or values.get("DeveloperToolsAvailability") == 2:
            return ("這台電腦的 Chrome 被公司設定禁止「遠端偵錯」，懶人包讀不到登入狀態："
                    "需要請 IT 開放 Chrome 的 RemoteDebuggingAllowed 設定（詳細：kit doctor）")
    return None


def chrome_version(chrome: str) -> int | None:
    """chrome.exe 的主版本（例如 159）：讀檔案的版本資訊；讀不到就看旁邊的版本資料夾（159.0.8154.112）"""
    try:
        import ctypes
        from ctypes import wintypes
        dll = ctypes.windll.version
        size = dll.GetFileVersionInfoSizeW(chrome, None)
        if size:
            buf = ctypes.create_string_buffer(size)
            ptr, length = ctypes.c_void_p(), wintypes.UINT()
            if dll.GetFileVersionInfoW(chrome, 0, size, buf) and \
                    dll.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)) and length.value >= 52:
                info = ctypes.cast(ptr, ctypes.POINTER(wintypes.DWORD * 13)).contents  # VS_FIXEDFILEINFO
                if info[4] >> 16:
                    return info[4] >> 16  # dwProductVersionMS 的前半
    except (AttributeError, OSError):
        pass
    try:
        found = [int(d.name.split(".")[0]) for d in Path(chrome).parent.iterdir()
                 if d.is_dir() and re.fullmatch(r"\d+(\.\d+){3}", d.name)]
    except OSError:
        found = []
    return max(found) if found else None


_GREASE_CHARS = [" ", "(", ":", "-", ".", "/", ")", ";", "=", "?", "_"]
_GREASE_VERSIONS = ["8", "99", "24"]
_ORDERS = [(0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)]


def sec_ch_ua(major: int) -> str:
    """Chrome 送的 sec-ch-ua（品牌清單）。照 Chromium 的算法（user_agent_utils.cc 的 GenerateBrandVersionList）：
    159 版是 "Google Chrome";v="159", "Not/A)Brand";v="8", "Chromium";v="159"（跟實測的一樣）"""
    grease = (f"Not{_GREASE_CHARS[major % 11]}A{_GREASE_CHARS[(major + 1) % 11]}Brand", _GREASE_VERSIONS[major % 3])
    order = _ORDERS[major % 6]
    brands: list = [None] * 3
    brands[order[0]] = grease
    brands[order[1]] = ("Chromium", str(major))
    brands[order[2]] = ("Google Chrome", str(major))
    return ", ".join(f'"{b}";v="{v}"' for b, v in brands)


@functools.lru_cache(maxsize=1)
def browser_identity() -> dict | None:
    """這台電腦的 Chrome 對網站的身分：{"ua": User-Agent, "headers": {sec-ch-ua 這類標頭}}。
    背景開的 Chrome 用 ua（--user-agent，不然會寫 HeadlessChrome）；muse-cli 兩個都用（muse_identity.py）。找不到 Chrome 是 None"""
    try:
        major = chrome_version(find_chrome())
    except LoginError:
        return None
    if not major:
        return None
    return {"ua": f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  f"Chrome/{major}.0.0.0 Safari/537.36",
            "headers": {"sec-ch-ua": sec_ch_ua(major), "sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"Windows"'}}


@contextlib.contextmanager
def _debug_chrome(account: int, url: str, folder: Path | None = None):
    """在背景開第 account 個帳號的專用 Chrome（看不到視窗），回傳 DevTools 的 port；離開時關掉。
    folder：直接指定身分資料夾（已經移除的帳號，編號可能給別人用了）"""
    chrome = find_chrome()
    blocked = chrome_policy_block()
    if blocked:
        raise LoginError(blocked)
    folder = folder or profile(account)
    if not folder.is_dir():
        if account == 1:
            raise LoginError("還沒有專用的 Chrome 身分：請跟 AI 說「幫我設定」（或執行 tools/kit.ps1 login），登入好再關掉視窗")
        raise LoginError(f"還沒有第 {account} 個帳號的 Chrome 身分：執行 tools/kit.ps1 login {account}，登入好再關掉視窗")
    # 同一個身分同時只能開一個 Chrome：別的指令（例如背景的自動更新）正在用就先排隊，最多等 2 分鐘
    with file_lock(folder.with_name(folder.name + ".lock"), wait=240) as mine:
        if not mine:  # 照樣開的話只會開不起來，還會誤說「視窗還開著」
            raise LoginError(f"第 {account} 個帳號正在忙（別的指令正在用它的 Chrome），等一下再試一次")
        try:
            yield from _run_debug_chrome(chrome, folder, account, url)
        except (websocket.WebSocketException, urllib.error.URLError, TimeoutError, ConnectionError) as e:
            # Chrome 開好了但沒回應：不是沒登入，也不要讓整個指令停下來（換下一個帳號、等一下再試）
            raise LoginError(f"Chrome 沒有回應（電腦可能太忙），等一下再試一次（{e or type(e).__name__}）") from e


def _browsers_using(folder: Path) -> list[dict] | None:
    """正在用這個身分資料夾的 Chrome：[{"pid", "headless", "ports"}]（headless＝背景開的，看不到視窗）。查不到是 None"""
    script = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "$all = @(Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" -ErrorAction Stop | "
        "Where-Object { $_.CommandLine -match '--user-data-dir' -and $_.CommandLine -notmatch '--type=' }); "
        "ConvertTo-Json -Compress -Depth 3 @($all | ForEach-Object { $p = $_.ProcessId; @{ pid = $p; cmd = $_.CommandLine; "
        "ports = @(Get-NetTCPConnection -State Listen -OwningProcess $p -ErrorAction SilentlyContinue | "
        "ForEach-Object { [int]$_.LocalPort }) } })")
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        rows = json.loads(done.stdout.decode("utf-8", "replace").strip().lstrip("\ufeff") or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if done.returncode:
        return None
    want, found = os.path.normcase(os.path.normpath(folder)), []
    for row in rows if isinstance(rows, list) else [rows]:
        # "--user-data-dir=C:\\a b"、--user-data-dir="C:\\a b"、--user-data-dir=C:\\ab 三種寫法
        m = re.search(r'"--user-data-dir=([^"]+)"|--user-data-dir="([^"]+)"|--user-data-dir=(\S+)', row.get("cmd") or "")
        # 完整比對：.ai-chrome 和 .ai-chrome-4 是不同的帳號
        if m and os.path.normcase(os.path.normpath(next(g for g in m.groups() if g))) == want:
            found.append({"pid": int(row["pid"]), "headless": bool(re.search(r"--headless\b", row["cmd"])),
                          "ports": [str(p) for p in row.get("ports") or []]})
    return found


def close_leftover(folder: Path) -> bool:
    """關掉留下來的背景 Chrome。回傳這個身分資料夾現在能不能用（False＝使用者的登入視窗開著，或查不到是誰在用）。
    懶人包讀完登入就會關掉背景的 Chrome，但是電腦重新開機時 Windows 會把它又打開（2026-12-28 實測，命令列多了 --restart），
    指令讀到一半被停掉時也會留著。使用者看不到它，叫他「關掉視窗」他也找不到。
    呼叫前要先拿到這個資料夾的鎖（.lock）：沒有別的指令在用，還開著的背景 Chrome 才一定是留下來的。看得到的視窗絕對不關。"""
    if not folder_in_use(folder):
        return True
    browsers = _browsers_using(folder)
    if browsers is None or any(not b["headless"] for b in browsers):
        return False
    for b in browsers:
        for port in b["ports"]:
            _close_browser(port)
    # 沒辦法請它關的（沒有 DevTools 的 port）不用等那麼久
    can_ask = not browsers or any(b["ports"] for b in browsers)
    deadline = time.time() + (LEFTOVER_WAIT if can_ask else min(LEFTOVER_WAIT, 1))
    while folder_in_use(folder):  # 沒有找到 Chrome＝正在關，也等一下
        if time.time() >= deadline:
            break
        time.sleep(0.2)
    else:
        if browsers:
            note_login("chrome", folder.name, "關掉了留在背景、看不到的 Chrome")
        return True
    # 請它關、它不關：再查一次才強制關（這段時間裡 pid 可能換人用了）
    pids = {b["pid"] for b in browsers}
    for b in _browsers_using(folder) or []:
        if b["headless"] and b["pid"] in pids:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(b["pid"])], capture_output=True, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    time.sleep(1)
    free = not folder_in_use(folder)
    note_login("chrome", folder.name, "強制關掉了留在背景、看不到的 Chrome" if free else "留在背景的 Chrome 關不掉")
    return free


def _read_port(port_file: Path) -> str:
    """Chrome 寫好的 port；還沒寫（或寫到一半）是空字串"""
    try:
        lines = port_file.read_text().splitlines()
    except OSError:
        return ""
    return lines[0].strip() if lines and lines[0].strip().isdigit() else ""


def _start_chrome(chrome: str, folder: Path, account: int, url: str) -> tuple[subprocess.Popen, str]:
    """開背景的 Chrome、等它開好：(程式, DevTools 的 port)。開不起來就關掉再試（STARTS 次）"""
    port_file = folder / "DevToolsActivePort"
    ident = browser_identity()
    close_leftover(folder)
    for _ in range(STARTS):
        port_file.unlink(missing_ok=True)
        proc = subprocess.Popen(
            [chrome, "--headless=new", f"--user-data-dir={folder}", "--remote-debugging-port=0",
             "--no-first-run", "--no-default-browser-check", *([f"--user-agent={ident['ua']}"] if ident else []), url],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + START_WAIT
        while time.time() < deadline:
            port = _read_port(port_file)
            if port:
                return proc, port
            if proc.poll() is not None:
                break
            time.sleep(0.2)
        # 同一個身分的視窗還開著時，Chrome 會把工作交給那個視窗、自己馬上結束
        if proc.poll() is not None and not close_leftover(folder):
            which = "" if account == 1 else f"第 {account} 個帳號的"
            raise WindowOpen(f"{which}專用的 Chrome 視窗還開著：請先關掉那個視窗（登入好就要關掉），再試一次")
        _stop(proc, wait=0)
    raise LoginError("Chrome 開不起來（電腦可能太忙）：等一下再試一次；還是不行的話，執行 kit doctor 看原因")


def _stop(proc: subprocess.Popen, wait: float) -> None:
    """等 Chrome 自己關好，等不到就強制關掉"""
    try:
        proc.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass


def _run_debug_chrome(chrome: str, folder: Path, account: int, url: str):
    proc, port = _start_chrome(chrome, folder, account, url)
    try:
        yield port
    finally:
        _close_browser(port)
        _stop(proc, wait=CLOSE_WAIT)


def _close_browser(port: str) -> None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=10) as res:
            ws = websocket.create_connection(json.load(res)["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
        ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
        ws.close()
    except Exception:  # noqa: BLE001  已經關了也沒關係
        pass


class _Session:
    """一個分頁的 DevTools 連線：送指令、等回覆，順便把途中的事件交給 on_event"""

    def __init__(self, ws_url: str):
        self.ws = websocket.create_connection(ws_url, timeout=60, suppress_origin=True)
        self.next_id = 0

    def call(self, method: str, params: dict | None = None, on_event=None, check: bool = False) -> dict:
        """送一個指令、等它的回覆。check：Chrome 回錯誤時丟 LoginError（平常當作沒有結果）"""
        self.next_id += 1
        self.ws.send(json.dumps({"id": self.next_id, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.next_id:
                if check and "error" in msg:
                    raise Refused(f"Chrome 不接受 {method}：{(msg['error'] or {}).get('message', '')}")
                return msg.get("result", {})
            if on_event and "method" in msg:
                on_event(msg["method"], msg.get("params", {}))

    def wait(self, until, timeout: float = 60) -> None:
        """一直讀事件，直到 until(method, params) 為真"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = json.loads(self.ws.recv())
            if "method" in msg and until(msg["method"], msg.get("params", {})):
                return
        raise TimeoutError

    def pump(self, on_event, seconds: float) -> None:
        """在 seconds 秒內把收到的事件都交給 on_event（沒事件也不會卡住超過 seconds）"""
        deadline = time.time() + seconds
        self.ws.settimeout(0.5)
        try:
            while time.time() < deadline:
                try:
                    msg = json.loads(self.ws.recv())
                except websocket.WebSocketTimeoutException:
                    continue
                if "method" in msg:
                    on_event(msg["method"], msg.get("params", {}))
        finally:
            self.ws.settimeout(60)

    def close(self) -> None:
        self.ws.close()


class NoLogin(LoginError):
    """這個帳號的專用 Chrome 裡沒有登入那個網站"""


def probe_page(url: str, account: int, want, need_cookie: tuple[str, str] | None = None,
               timeout: float = 30, then=None) -> tuple[str | None, str]:
    """用第 account 個帳號的專用 Chrome（背景）打開 url，等網頁自己發出的 POST 回應裡有 want(內容) 為真的那一筆。
    回傳 (那筆回應的內容，沒等到就是 None, 頁面上的文字)。只讀資料，不按任何按鈕。
    need_cookie＝(網址, cookie 名稱)：開網頁前先確認有登入，沒有就丟 NoLogin（不用白等）。
    then(read)：讀完、Chrome 關掉之前，順便再讀別的（失敗不影響這次的結果）。read(js, url=None, wait=0)＝
    在頁面裡跑 js 回傳結果；有 url 就先換到那一頁，最多等 wait 秒，直到 js 的結果不是空的"""
    with _debug_chrome(account, "about:blank") as port:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as res:
            page = next(t for t in json.load(res) if t.get("type") == "page")
        session = _Session(page["webSocketDebuggerUrl"])
        try:
            posts, finished = set(), []

            def on_event(method, params):
                if method == "Network.requestWillBeSent" and params["request"].get("method") == "POST":
                    posts.add(params["requestId"])
                elif method == "Network.loadingFinished" and params["requestId"] in posts:
                    finished.append(params["requestId"])

            session.call("Network.enable", on_event=on_event)
            if need_cookie:
                cookies = session.call("Network.getCookies", {"urls": [need_cookie[0]]}, on_event=on_event).get("cookies", [])
                if not any(c["name"] == need_cookie[1] for c in cookies):
                    raise NoLogin("還沒登入（或登入過期了）")
            session.call("Page.navigate", {"url": url}, on_event=on_event)
            found, checked, deadline = None, set(), time.time() + timeout
            while found is None and time.time() < deadline:
                session.pump(on_event, 1)
                for rid in finished:
                    if rid in checked:
                        continue
                    checked.add(rid)
                    body = session.call("Network.getResponseBody", {"requestId": rid}, on_event=on_event).get("body", "")
                    if want(body):
                        found = body
                        break
            text = session.call("Runtime.evaluate", {"expression": "document.body ? document.body.innerText : ''",
                                                     "returnByValue": True}, on_event=on_event)
            if then:
                def read(js: str, url: str | None = None, wait: float = 0):
                    if url:
                        session.call("Page.navigate", {"url": url})
                    until = time.time() + wait
                    while True:
                        got = session.call("Runtime.evaluate", {"expression": js, "awaitPromise": True, "returnByValue": True})
                        value = got.get("result", {}).get("value")
                        if value or time.time() >= until:
                            return value
                        time.sleep(1)
                try:
                    then(read)
                except Exception:  # noqa: BLE001  順便讀的，讀不到就算了
                    pass
            return found, (text.get("result", {}).get("value") or "")
        finally:
            session.close()


def _cookies(url: str, keep, account: int, visit: bool = True) -> list[dict]:
    """用第 account 個帳號的身分開 url 一次（讓會過期的 cookie 更新），回傳 keep(domain) 為真、還沒過期的 cookie。
    visit=False：不開網頁（開空白頁），直接讀身分裡現有的 cookie"""
    with _debug_chrome(account, url if visit else "about:blank") as port:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=10) as res:
            ws_url = json.load(res)["webSocketDebuggerUrl"]
        if visit:
            time.sleep(5)  # 等網頁載入，讓 Chrome 照平常的方式更新 cookie
        session = _Session(ws_url)
        try:
            cookies = session.call("Storage.getCookies").get("cookies", [])
        finally:
            session.close()
    now = time.time()
    return [c for c in cookies if keep(c["domain"]) and not (c.get("expires", -1) > 0 and c["expires"] < now)]


def read_cookies(url: str, keep, account: int = 1, visit: bool = True) -> dict:
    """keep(domain) 為真的 cookie：{名稱: 值}。同名的以 url 這個網站自己的為準：
    Google 的每個網站各有一個 OSID，拿到 NotebookLM 的那個，Gemini 會當成沒登入。
    visit=False：不打開 url（直接讀現有的 cookie，比較快，網站也比較少看到背景開的 Chrome）"""
    return pick_cookies(_cookies(url, keep, account, visit), urllib.parse.urlsplit(url).hostname or "")


def pick_cookies(cookies: list[dict], host: str) -> dict:
    """[{name, value, domain}] → {名稱: 值}。同名時：host 用得到的優先，其中網域寫得最完整的最優先"""
    def rank(c: dict) -> tuple[bool, int]:
        domain = c["domain"].lstrip(".")
        return host == domain or (c["domain"].startswith(".") and host.endswith("." + domain)), len(domain)
    return {c["name"]: c["value"] for c in sorted(cookies, key=rank)}  # 後面的蓋掉前面的


def default_path(url: str) -> str:
    """Set-Cookie 沒寫 Path 時，瀏覽器用的路徑：網址的「資料夾」（/api/auth/check → /api/auth）。
    Chrome 的 DevTools 不會這樣算（一律 /），所以自己算"""
    path = urllib.parse.urlsplit(url).path
    if not path.startswith("/") or path.count("/") == 1:
        return "/"
    return path[:path.rfind("/")]


def parse_set_cookie(line: str, url: str, now: float | None = None) -> dict | None:
    """一行 Set-Cookie（網站在 url 的回應裡給的）→ DevTools 的 CookieParam，照瀏覽器的規則：
    Max-Age 比 Expires 優先、沒寫 Path 用網址的資料夾、Domain 要是這個網站（或它的上層）才收、過期的＝刪掉。
    瀏覽器不會收的（讀不懂、Domain 是別的網站）回 None"""
    now = time.time() if now is None else now
    head, *attrs = line.split(";")
    name, sep, value = head.partition("=")
    name, value = name.strip(), value.strip()
    if not sep or not name:
        return None
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    cookie: dict = {"name": name, "value": value, "url": url, "path": default_path(url)}
    expires = max_age = None
    for attr in attrs:
        key, _, val = attr.strip().partition("=")
        key, val = key.strip().lower(), val.strip()
        if key == "domain" and val:
            domain = val.lstrip(".").lower()
            if host != domain and not host.endswith("." + domain):
                return None
            cookie["domain"] = "." + domain
        elif key == "path" and val.startswith("/"):
            cookie["path"] = val
        elif key == "expires":
            expires = http.cookiejar.http2time(val)
        elif key == "max-age" and re.fullmatch(r"-?\d+", val):
            max_age = int(val)
        elif key == "secure":
            cookie["secure"] = True
        elif key == "httponly":
            cookie["httpOnly"] = True
        elif key == "samesite" and val.lower() in ("strict", "lax", "none"):
            cookie["sameSite"] = val.capitalize()
    if max_age is not None:
        cookie["expires"] = now + max_age if max_age > 0 else now - 3600
    elif expires is not None:
        cookie["expires"] = float(expires)
    return cookie


def save_cookies(account: int, cookies: list[dict]) -> None:
    """把 cookie（parse_set_cookie 的結果）寫進第 account 個帳號的專用 Chrome，跟瀏覽器自己收到 Set-Cookie 一樣：
    同名的換成新的、已經過期的等於刪掉。寫不進去丟 LoginError（例如那個帳號的 Chrome 視窗開著）"""
    if not cookies:
        return
    with _debug_chrome(account, "about:blank") as port:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=10) as res:
            ws_url = json.load(res)["webSocketDebuggerUrl"]
        session = _Session(ws_url)
        try:
            session.call("Storage.setCookies", {"cookies": cookies}, check=True)
        finally:
            session.close()


def clear_cookies(folder: Path) -> None:
    """把這個專用 Chrome 身分裡的登入（全部的 cookie）清掉。沒清乾淨丟 LoginError。
    移除帳號時資料夾刪不掉就用這個（#6）：留下的資料夾不會再有登入"""
    with _debug_chrome(0, "about:blank", folder) as port:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=10) as res:
            ws_url = json.load(res)["webSocketDebuggerUrl"]
        session = _Session(ws_url)
        try:
            session.call("Storage.clearCookies", check=True)
            if session.call("Storage.getCookies", check=True).get("cookies"):
                raise LoginError("登入沒有清乾淨")
        finally:
            session.close()


def sign_out(account: int, sites: str, origins: list[str]) -> None:
    """只登出一個服務：清掉網域符合 sites（正規表示式）的 cookie，和 origins 這些網站存的資料；別的網站的登入不動。
    沒清乾淨丟 LoginError"""
    def mine(c: dict) -> bool:
        return bool(re.search(sites, c["domain"].lstrip(".")))
    with _debug_chrome(account, "about:blank") as port:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as res:
            page = next(t for t in json.load(res) if t.get("type") == "page")
        session = _Session(page["webSocketDebuggerUrl"])
        try:
            for c in session.call("Storage.getCookies", check=True).get("cookies", []):
                if mine(c):
                    session.call("Network.deleteCookies", {
                        "name": c["name"], "domain": c["domain"], "path": c.get("path", "/"),
                        **({"partitionKey": c["partitionKey"]} if c.get("partitionKey") else {})}, check=True)
            for origin in origins:
                session.call("Storage.clearDataForOrigin", {"origin": origin, "storageTypes": "all"})
            if any(mine(c) for c in session.call("Storage.getCookies", check=True).get("cookies", [])):
                raise LoginError("登入沒有清乾淨")
        finally:
            session.close()


def read_cookie_list(url: str, account: int = 1) -> list[dict]:
    """Google 的 cookie，每個都留著網域和路徑（Playwright storage state 的格式；notebooklm-py 要這種）"""
    def google(domain: str) -> bool:
        host = domain.lstrip(".")
        return any(host == d or host.endswith("." + d) for d in ("google.com", "googleusercontent.com"))
    return [{"name": c["name"], "value": c["value"], "domain": c["domain"], "path": c.get("path", "/"),
             "expires": c.get("expires", -1), "httpOnly": bool(c.get("httpOnly")), "secure": bool(c.get("secure")),
             "sameSite": c.get("sameSite") or "None"} for c in _cookies(url, google, account)]


def fetch_with_chrome(url: str, account: int = 1, referer: str | None = None) -> tuple[int, str, bytes]:
    """用第 account 個帳號的專用 Chrome 打開網址、取回內容：(狀態碼, 類型, 內容)。
    有些網址（例如 Gemini 畫好的圖）只有瀏覽器自己去拿才給，別的程式直接下載會被拒（403）。"""
    with _debug_chrome(account, "about:blank") as port:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as res:
            page = next(t for t in json.load(res) if t.get("type") == "page")
        session = _Session(page["webSocketDebuggerUrl"])
        try:
            state = {"req": None, "status": 0, "mime": "", "done": False}

            def on_event(method, params):
                if method == "Network.requestWillBeSent" and params.get("type") == "Document" and state["req"] is None:
                    state["req"] = params["requestId"]
                elif method == "Network.responseReceived" and params.get("requestId") == state["req"]:
                    state["status"] = params["response"]["status"]
                    state["mime"] = params["response"].get("mimeType", "")
                elif method in ("Network.loadingFinished", "Network.loadingFailed") and params.get("requestId") == state["req"]:
                    state["done"] = True
                return state["done"]

            session.call("Network.enable")
            if referer:
                session.call("Network.setExtraHTTPHeaders", {"headers": {"Referer": referer}})
            session.call("Page.navigate", {"url": url}, on_event=on_event)
            if not state["done"]:
                session.wait(on_event, timeout=60)
            if not state["req"] or state["status"] != 200:
                return state["status"], state["mime"], b""
            body = session.call("Network.getResponseBody", {"requestId": state["req"]})
            data = base64.b64decode(body["body"]) if body.get("base64Encoded") else (body.get("body") or "").encode()
            return state["status"], state["mime"], data
        finally:
            session.close()


def download_with_chrome(url: str, account: int, dest: Path, origin: str | None = None) -> tuple[int, str, int]:
    """用第 account 個帳號的專用 Chrome 下載一個（可能很大的）檔案存到 dest：(狀態碼, 類型, 位元組數)。
    影片這類檔案 fetch_with_chrome 拿不到內容（Chrome 不會留著影片的內容），改用 DevTools 的
    Network.loadNetworkResource：由 Chrome 帶著自己的登入狀態去下載，一段一段讀回來寫進檔案。
    origin：先打開這個網站（例如 https://gemini.google.com/），下載時才算同一個網站、帶得到登入狀態。"""
    with _debug_chrome(account, origin or "about:blank") as port:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as res:
            page = next(t for t in json.load(res) if t.get("type") == "page")
        session = _Session(page["webSocketDebuggerUrl"])
        try:
            deadline = time.time() + 30
            want = "/".join(origin.split("/")[:3]) if origin else ""
            while want and time.time() < deadline:  # 等真的開到那個網站（一開始的空白頁也算「載入完成」，不能只看 readyState）
                state = session.call("Runtime.evaluate", {
                    "expression": "location.origin + ' ' + document.readyState", "returnByValue": True})
                where, _, ready = str((state.get("result") or {}).get("value", "")).partition(" ")
                if where == want and ready in ("interactive", "complete"):
                    break
                time.sleep(0.5)
            frame = session.call("Page.getFrameTree")["frameTree"]["frame"]["id"]
            res = session.call("Network.loadNetworkResource", {
                "frameId": frame, "url": url, "options": {"disableCache": True, "includeCredentials": True}}).get("resource") or {}
            status = int(res.get("httpStatusCode") or 0)
            mime = next((v for k, v in (res.get("headers") or {}).items() if k.lower() == "content-type"), "")
            if not res.get("success") or not res.get("stream"):
                return status, mime, 0
            size = 0
            tmp = dest.with_name(dest.name + ".part")
            try:
                with tmp.open("wb") as f:
                    while True:
                        chunk = session.call("IO.read", {"handle": res["stream"], "size": 1 << 20})
                        data = chunk.get("data") or ""
                        data = base64.b64decode(data) if chunk.get("base64Encoded") else data.encode("latin-1")
                        f.write(data)
                        size += len(data)
                        if chunk.get("eof") or not chunk:
                            break
                session.call("IO.close", {"handle": res["stream"]})
                os.replace(tmp, dest)
            finally:
                tmp.unlink(missing_ok=True)
            return status, mime.split(";")[0].strip(), size
        finally:
            session.close()


def open_window(account: int, urls: list[str]) -> subprocess.Popen:
    """打開第 account 個帳號的專用 Chrome「看得到的視窗」（讓使用者登入）。不等它關掉；程式結束後視窗也會留著。"""
    chrome = find_chrome()
    claim(account)
    folder = profile(account)
    if folder_in_use(folder):  # 背景的 Chrome 還在用這個身分的話，視窗不會跳出來：等它用完，留下來的就關掉
        with file_lock(folder.with_name(folder.name + ".lock"), wait=15) as mine:
            if mine:
                close_leftover(folder)
    login_pending.drop(account)  # 要重新登入了：之前沒存成功的舊登入不要再蓋上去
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(
        [chrome, f"--user-data-dir={profile(account)}", "--no-first-run", "--no-default-browser-check", *urls],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True,
    )
