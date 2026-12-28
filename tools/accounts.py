"""帳號：一個帳號一個「專用的 Chrome 身分」，加上每個帳號的狀態（剩餘額度、哪個服務用完了到什麼時候…）。

第 1 個帳號的身分資料夾是 %USERPROFILE%\\.ai-chrome，第 2 個是 .ai-chrome-2，依此類推（kit.ps1 login 2 開第 2 個）。
編號和資料夾不一定一樣（#2）：移除的帳號資料夾刪不掉時，編號照樣給新帳號用，新帳號換一個資料夾，記在狀態的 folders（{"1": 5}＝帳號 1 用 .ai-chrome-5）。
每個身分裡登入一組各服務的帳號（Muse、Google…）。畫圖時有剩的帳號輪流用（最久沒用的先用），快用完的等別的都不行才用；
用完的帳號記下真正恢復的時間（Muse 每週、Gemini 5 小時或每週），在那之前排到最後；確定沒登入的排在最最後，等重新登入。
狀態記在 .ai-chrome-state.json（帳號編號、數字、時間，和每個帳號登入的信箱這類資料；沒有登入資料）。
要換資料夾：設環境變數 AI_CHROME_PROFILE。
"""
import datetime
import hashlib
import itertools
import json
import os
import re
import time
from pathlib import Path

from locks import file_lock

PROFILE = Path(os.environ.get("AI_CHROME_PROFILE") or Path.home() / ".ai-chrome")
MAX_ACCOUNTS = 9
STATE = PROFILE.with_name(PROFILE.name + "-state.json")
LOW = 20  # 剩不到 20% 算「快用完」：別的帳號都不行才用它（20% 以上的帳號輪流用）
# 登入的事（換發、刪掉、檢查的結果變了）記在這裡：時間、哪個帳號、發生什麼事，沒有登入資料。常常被登出時看這個找原因
LOGIN_LOG = Path(os.environ.get("AI_KIT_HOME") or Path.home() / ".ai-image-kit") / "login.log"
LIMIT_LOG = LOGIN_LOG.with_name("limit.log")
LOGIN_LOG_MAX = 256 * 1024
# 狀態裡「每個服務、每個帳號一筆」的資料：{服務: {編號: …}}
PER_SERVICE = ("usage", "spent", "login", "used", "usage_tried", "who", "who_tried", "ids", "visited")


def folder_path(k: int) -> Path:
    """第 k 個專用 Chrome 身分資料夾（k 是資料夾的號碼，平常跟帳號編號一樣，見 folder_of）"""
    return PROFILE if k == 1 else PROFILE.with_name(f"{PROFILE.name}-{k}")


def _folders(state: dict) -> dict[int, int]:
    """資料夾號碼跟編號不一樣的帳號：{帳號: 資料夾號碼}"""
    return {int(n): int(k) for n, k in (state.get("folders") or {}).items()}


def folder_of(account: int, state: dict | None = None) -> int:
    """這個帳號用第幾個資料夾。還沒建立的帳號：同號的資料夾被別的帳號用著、或是移除了刪不掉的，就換一個沒用過的
    （從 MAX_ACCOUNTS 後面開始，不會跟別的編號弄混）"""
    state = load_state() if state is None else state
    folders = _folders(state)
    if account in folders:
        return folders[account]
    taken, gone = set(folders.values()), removed(state)
    if account not in taken and not (account in gone and folder_path(account).exists()):
        return account
    return next(k for k in itertools.count(MAX_ACCOUNTS + 1)
                if k not in taken and k not in gone and not folder_path(k).exists())


def profile(account: int = 1) -> Path:
    """第幾個帳號的專用 Chrome 身分資料夾"""
    return folder_path(folder_of(account))


def accounts(state: dict | None = None) -> list[int]:
    """已經建立過專用 Chrome 身分的帳號編號（照順序）；移除了、只是資料夾還刪不掉的不算"""
    state = load_state() if state is None else state
    folders, gone = _folders(state), removed(state)
    taken = set(folders.values())
    return [n for n in range(1, MAX_ACCOUNTS + 1)
            if (n in folders or (n not in taken and n not in gone)) and folder_path(folders.get(n, n)).is_dir()]


REST = 30 * 60   # 被說額度用完、但用量還有剩：先休息這麼久再試（不停到隔天，#3）
NEAR_OUT = 5     # 剩這麼多 % 以下，才相信「用完了」要等到用量恢復的時間
OWN_COUNT = {"gemini:video"}  # 次數另外算、用量上看不到的：不能拿用量判斷是不是真的用完


def _tomorrow() -> float:
    """明天 0 點（不知道什麼時候恢復時，先當作隔天）"""
    day = datetime.date.today() + datetime.timedelta(days=1)
    return datetime.datetime.combine(day, datetime.time()).timestamp()


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    """整個檔案一次換掉（先寫暫存檔再改名），別的程式不會讀到寫一半的檔案"""
    try:
        tmp = STATE.with_name(STATE.name + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        for left in range(25, -1, -1):  # 別的程式剛好在讀這個檔時，Windows 不給換：等一下再試，不然這筆紀錄會不見
            try:
                os.replace(tmp, STATE)
                break
            except PermissionError:
                if not left:
                    raise
                time.sleep(0.02)
    except OSError:
        pass  # 記不下來只是下次會先試到用完的帳號，不影響畫圖


def _state_lock():
    """視窗程式和 AI 可能同時改狀態：改之前先鎖住（最多等 5 秒，等不到就照樣改）"""
    return file_lock(STATE.with_name(STATE.name + ".lock"), wait=5)


def update_state(change) -> None:
    """讀出狀態、交給 change(state) 改、再存回去（整段鎖住）"""
    with _state_lock():
        state = load_state()
        change(state)
        save_state(state)


def save_usage(service: str, account: int, usage: dict) -> None:
    """記下這個帳號這個服務的剩餘額度（只有數字和時間，沒有登入資料）"""
    def change(state):
        state.setdefault("usage", {}).setdefault(service, {})[str(account)] = {**usage, "checked_at": time.time()}
    update_state(change)


def cached_usage(service: str, account: int) -> dict | None:
    """上次記下的剩餘額度（沒有就 None）"""
    return load_state().get("usage", {}).get(service, {}).get(str(account))


def _is_midnight(ts: float) -> bool:
    at = datetime.datetime.fromtimestamp(ts)
    return at.time() == datetime.time()


def has_left(service: str, account: int, state: dict | None = None) -> bool:
    """記下的用量明明還有剩嗎（不知道、或快沒了就 False）。service 可以是「muse:video」這種另外記的名字"""
    if service in OWN_COUNT:
        return False
    state = load_state() if state is None else state
    left = remaining(state.get("usage", {}).get(service.split(":")[0], {}).get(str(account)))
    return left is not None and left > NEAR_OUT


def spent_until(service: str, account: int, state: dict | None = None) -> float:
    """這個帳號這個服務「用完了」要到什麼時候（unix 秒；0＝沒有用完的紀錄）"""
    state = load_state() if state is None else state
    value = state.get("spent", {}).get(service, {}).get(str(account))
    if value is not None and has_left(service, account, state) and (
            _is_midnight(float(value)) or (on_extra(service, account, state) and float(value) > time.time() + REST)):
        return 0  # 1.9.1 以前猜的「明天 0 點」、或還不認得額外符元時記的「等每週恢復」，但讀到的還有剩：不算（#3、#7）
    if value is None:  # 舊版的紀錄：{"muse": {"1": "2026-12-13"}}＝那天用完，隔天恢復
        legacy = state.get(service, {}).get(str(account))
        if isinstance(legacy, str):
            try:
                day = datetime.date.fromisoformat(legacy) + datetime.timedelta(days=1)
                return datetime.datetime.combine(day, datetime.time()).timestamp()
            except ValueError:
                return 0
        return 0
    return float(value)


def extra_left(usage: dict | None) -> int:
    """額外的（時段用完才扣，Muse 的額外符元）還剩幾 %；沒有就 0"""
    return int(((usage or {}).get("extra") or {}).get("left") or 0)


def on_extra(service: str, account: int, state: dict) -> bool:
    """時段的額度沒了，現在用的是額外的嗎"""
    usage = state.get("usage", {}).get(service.split(":")[0], {}).get(str(account))
    left = window_left(usage)
    return left is not None and left <= NEAR_OUT and extra_left(usage) > 0


def remaining(usage: dict | None, now: float | None = None) -> int | None:
    """還剩幾 %：時段的（window_left）；時段快沒了、還有額外的就看額外的"""
    left = window_left(usage, now)
    return left if left is None or left > NEAR_OUT else max(left, extra_left(usage))


def window_left(usage: dict | None, now: float | None = None) -> int | None:
    """記下的用量裡最少的那個時段還剩幾 %（已經過了重置時間的時段當作 100）；沒有資料就 None"""
    if not usage or usage.get("unlimited"):
        return None if not usage else 100
    now = now or time.time()
    left = []
    for w in usage.get("windows", []):
        if w.get("used") is None:
            continue
        reset = w.get("resets_at")
        left.append(100 if reset and reset <= now else max(0, 100 - int(w["used"])))
    return min(left) if left else None


def known_no_login(service: str, account: int, state: dict | None = None) -> bool:
    """這個帳號確定沒登入嗎：最近一次檢查是「沒登入」，而且比記下的用量新（之後讀得到用量就是有登入了）。
    重新登入、檢查成功（kit check、畫成功、讀到用量）就不算了。"""
    state = load_state() if state is None else state
    login = last_login(service, account, state)
    if not login or login.get("ok"):
        return False
    usage = state.get("usage", {}).get(service, {}).get(str(account)) or {}
    return login.get("at", 0) >= usage.get("checked_at", 0)


def account_groups(service: str, spent_key: str | None = None, login_key: str | None = None) -> tuple[list[int], list[int]]:
    """畫圖時試帳號的順序，分成兩組：(可以先用的, 最後才試的)。排在前面的先試，失敗就換下一個：
    可以先用的：
    1. 有剩的（20% 以上，或不知道剩多少）輪流用：最久沒用的先用（沒用過的最先），一樣就剩多的、編號小的先。
       剩多少的數字一天才重新讀一次，用「剩最多的先」會一整天都用同一個帳號，所以有剩的就輪流。
    2. 快用完的（不到 20%）：剩多的先。
    3. 每週用完、但還有額外符元的（#7）：額外的不會過期，所以排在每週還有剩的後面；最久沒用的先。
    最後才試的（別的都不行才試；一次畫好幾張時也不會先拿來同時畫）：
    4. 用完的（有用完的紀錄還沒到恢復時間，或記下的用量是 0）：最快恢復的先（全部用完也還是會試，可能已經恢復）。
    5. 確定沒登入的（known_no_login）：最後，等重新登入。
    spent_key：「用完」另外記的名字（影片的次數跟畫圖分開算，例如 "gemini:video"），剩多少、登入、輪流還是看 service 的。
    login_key：登入紀錄看哪個服務的（NotebookLM 跟 Gemini 共用同一個 Google 登入）。"""
    state, now = load_state(), time.time()
    usage = state.get("usage", {}).get(service, {})
    used = state.get("used", {}).get(service, {})
    ready, low, extra, spent, no_login = [], [], [], [], []
    for n in enabled_accounts(state):
        if same_as(login_key or service, n, state):  # 跟前面的帳號是同一個：同一份額度，只用前面那個
            continue
        left = remaining(usage.get(str(n)), now)
        until = spent_until(spent_key or service, n, state)
        last = float(used.get(str(n), 0))
        if known_no_login(login_key or service, n, state):
            no_login.append((n,))
        elif until > now or left == 0:
            spent.append((until, n))
        elif on_extra(service, n, state):
            extra.append((last, n))
        elif left is not None and left < LOW:
            low.append((-left, last, n))
        else:
            ready.append((last, -(100 if left is None else left), n))

    def flat(*groups):
        return [item[-1] for group in groups for item in sorted(group)]
    return flat(ready, low, extra), flat(spent, no_login)


def account_order(service: str, spent_key: str | None = None) -> list[int]:
    """畫一張時試帳號的順序：account_groups 的兩組接起來"""
    first, last = account_groups(service, spent_key)
    return first + last


def _reset_guess(usage: dict | None, now: float) -> float | None:
    """額度用完時，從記下的用量找出「真的用完了」（95% 以上）的時段，取最晚恢復的那個。
    記下的用量沒有顯示用完（數字太舊、或是用量看不到的限制，例如 Gemini 每天能畫幾張）就回 None：當作隔天恢復，
    免得把只是 5 小時用完的帳號停好幾天。"""
    windows = [w for w in (usage or {}).get("windows", [])
               if (w.get("resets_at") or 0) > now and (w.get("used") or 0) >= 95]
    return float(max(w["resets_at"] for w in windows)) if windows else None


def mark_spent(service: str, account: int, until: float | None = None) -> None:
    """記下這個帳號這個服務額度用完了，到 until 才恢復。沒給的話：
    用量還有剩就只休息 REST（回覆可能看錯、或只是暫時的限制）；快沒了就等到用量恢復；看不到用量就當作隔天"""
    now = time.time()
    if not until and has_left(service, account):
        until = now + REST
    usage = None if service in OWN_COUNT else cached_usage(service.split(":")[0], account)
    until = until or _reset_guess(usage, now) or _tomorrow()

    def change(state):
        state.setdefault("spent", {}).setdefault(service, {})[str(account)] = until
        state.get(service, {}).pop(str(account), None)  # 拿掉舊版的紀錄
    update_state(change)


def mark_used(service: str, account: int, spent_key: str | None = None) -> None:
    """這個帳號剛做成功：拿掉用完的紀錄、記下這次用的時間（輪流用）、記下有登入（一次存好）"""
    key, now = str(account), time.time()

    def change(s):
        s.get("spent", {}).get(spent_key or service, {}).pop(key, None)
        legacy = s.get(spent_key or service)
        if isinstance(legacy, dict):  # 舊版的用完紀錄
            legacy.pop(key, None)
        s.setdefault("used", {}).setdefault(service, {})[key] = now
        s.setdefault("login", {}).setdefault(service, {})[key] = {"ok": True, "at": now}
        (s.get("usage_tried") or {}).get(service, {}).pop(key, None)
    update_state(change)


def note_usage_failed(service: str, account: int) -> None:
    """讀不到這個帳號的用量（網站改版、服務不支援、視窗開著…）：記下時間，一天內不再為了挑帳號去讀"""
    update_state(lambda s: s.setdefault("usage_tried", {}).setdefault(service, {}).__setitem__(str(account), time.time()))


def last_usage_try(service: str, account: int, state: dict | None = None) -> float:
    """上次為了這個帳號的用量做了什麼的時間：讀到、讀不到、或確定沒登入（取最新的那個；都沒有就 0）"""
    state = load_state() if state is None else state
    key = str(account)
    times = [(state.get("usage", {}).get(service, {}).get(key) or {}).get("checked_at", 0),
             (state.get("usage_tried") or {}).get(service, {}).get(key, 0)]
    login = last_login(service, account, state)
    if login and not login.get("ok"):
        times.append(login.get("at", 0))
    return float(max(times))


# ---- 帳號管理：名字、停用、移除（kit accounts）----

def name_of(account: int, state: dict | None = None) -> str:
    return ((load_state() if state is None else state).get("names") or {}).get(str(account), "")


def display(account: int, state: dict | None = None) -> str:
    """「帳號 2（公司的）」"""
    name = name_of(account, state)
    return f"帳號 {account}（{name}）" if name else f"帳號 {account}"


def set_name(account: int, name: str) -> None:
    def change(state):
        names = state.setdefault("names", {})
        if name:
            names[str(account)] = name
        else:
            names.pop(str(account), None)
    update_state(change)


def disabled(state: dict | None = None) -> set[int]:
    return {int(n) for n in (load_state() if state is None else state).get("disabled", [])}


def set_disabled(account: int, flag: bool) -> None:
    def change(state):
        items = {int(n) for n in state.get("disabled", [])}
        (items.add if flag else items.discard)(account)
        state["disabled"] = sorted(items)
    update_state(change)


def enabled_accounts(state: dict | None = None) -> list[int]:
    """沒有停用的帳號（畫圖、查用量只用這些）"""
    off = disabled(state)
    return [n for n in accounts() if n not in off]


def next_free() -> int | None:
    """新增帳號用的編號：最小的空號（移除後留下的空號可以再用）；滿了就 None。
    移除了但資料夾還刪不掉的，編號一樣可以用（新帳號會換一個資料夾，見 folder_of）"""
    have = accounts()
    return next((n for n in range(1, MAX_ACCOUNTS + 1) if n not in have), None)


def claim(account: int) -> None:
    """要打開這個帳號的登入視窗了：還沒建立的帳號，先記好它用哪個資料夾"""
    def change(state):
        k = folder_of(account, state)
        (state.get("removed") or {}).pop(str(k), None)  # 資料夾已經不在了、只剩紀錄的
        if k != account:
            state.setdefault("folders", {})[str(account)] = k
    update_state(change)


def in_use(account: int) -> bool:
    """這個帳號的專用 Chrome 現在開著嗎"""
    return folder_in_use(profile(account))


def folder_in_use(folder: Path) -> bool:
    """這個身分資料夾的 Chrome 現在開著嗎（Chrome 開著時會把裡面的 lockfile 鎖住）"""
    lock = folder / "lockfile"
    if not lock.exists():
        return False
    try:
        lock.unlink()  # 沒人用的話刪得掉（Chrome 下次開會再建）
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def record_login(service: str, account: int, ok: bool) -> None:
    """記下最近一次檢查的結果（kit accounts 不用重新檢查就能列出來；沒登入的帳號挑帳號時排最後）。
    登入成功時也拿掉「讀不到用量」的時間：剛重新登入的帳號，下次畫圖前就會讀它的用量。
    結果跟上次不一樣（登入不見了、又登入了）記進 login.log"""
    before = {}

    def change(s):
        before.update(last_login(service, account, s) or {})
        s.setdefault("login", {}).setdefault(service, {})[str(account)] = {"ok": ok, "at": time.time()}
        if ok:
            (s.get("usage_tried") or {}).get(service, {}).pop(str(account), None)
    update_state(change)
    if before and before.get("ok") != ok:
        since = time.strftime("%m-%d %H:%M", time.localtime(before.get("at") or 0))
        note_login(service, account, "檢查：有登入了" if ok else f"檢查：沒有登入（上次檢查 {since} 還有登入）")


def note_login(service: str, account: int | str, text: str) -> None:
    """登入的事記進 login.log（一行：時間、服務、帳號、發生什麼事）"""
    _note(LOGIN_LOG, service, account, text)


def note_limit(service: str, account: int, said: str) -> None:
    """被說額度用完時，那句話記進 limit.log（只留在這台電腦）：顯示不對時查得到為什麼（#3）"""
    left = remaining(cached_usage(service.split(":")[0], account))
    seen = "看不到" if left is None else f"剩 {left}%"
    _note(LIMIT_LOG, service, account, f"被說額度用完（用量{seen}）：{said or '（服務直接回報用完，沒有文字）'}")


def _note(log: Path, service: str, account: int | str, text: str) -> None:
    """紀錄檔加一行。檔案太大就留後面一半"""
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        if log.exists() and log.stat().st_size > LOGIN_LOG_MAX:
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
            log.write_text("\n".join(lines[len(lines) // 2:]) + "\n", encoding="utf-8")
        with log.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {service} 帳號 {account}：{text}\n")
    except OSError:
        pass


def visit_due(service: str, account: int, every: float) -> bool:
    """這個帳號上次在背景打開這個服務的網頁，已經超過 every 秒了（或從來沒有）"""
    seen = ((load_state().get("visited") or {}).get(service) or {}).get(str(account)) or 0
    return time.time() - seen >= every


def mark_visit(service: str, account: int) -> None:
    def change(s):
        s.setdefault("visited", {}).setdefault(service, {})[str(account)] = time.time()
    update_state(change)


def last_login(service: str, account: int, state: dict | None = None) -> dict | None:
    return ((load_state() if state is None else state).get("login") or {}).get(service, {}).get(str(account))


def save_identity(service: str, account: int, value: str) -> None:
    """記下這個帳號在這個服務登入的是哪一個（只存算過的代號，用來比對是不是同一個，見 same_as）。
    跟上次不一樣＝換了別的帳號登入：記下的信箱是上一個的，拿掉重讀"""
    if not value:
        return
    code, key = hashlib.sha256(value.encode()).hexdigest()[:16], str(account)

    def change(s):
        ids = s.setdefault("ids", {}).setdefault(service, {})
        if (ids.get(key) or {}).get("id") != code:
            for group in ("who", "who_tried"):
                (s.get(group) or {}).get(service, {}).pop(key, None)
        ids[key] = {"id": code, "at": time.time()}
    update_state(change)


def identity_at(service: str, account: int, state: dict | None = None) -> float:
    """上次認出這個帳號登入的是哪一個，是什麼時候（沒有就 0）"""
    state = load_state() if state is None else state
    return ((state.get("ids") or {}).get(service, {}).get(str(account)) or {}).get("at", 0)


def twins(service: str, account: int, state: dict | None = None) -> list[int]:
    """在這個服務登入同一個帳號的其他編號（沒登入的、停用的不算）"""
    state = load_state() if state is None else state
    ids = (state.get("ids") or {}).get(service, {})
    mine = (ids.get(str(account)) or {}).get("id")
    if not mine or known_no_login(service, account, state):
        return []
    return [n for n in enabled_accounts(state) if n != account and (ids.get(str(n)) or {}).get("id") == mine
            and not known_no_login(service, n, state)]


def same_as(service: str, account: int, state: dict | None = None) -> int | None:
    """這個帳號重複登入了嗎：跟哪個編號比較小的帳號是同一個（沒有就 None）。
    兩個編號是同一份額度，只用編號小的那個，不要當成兩個帳號輪流、同時用"""
    return next((n for n in twins(service, account, state) if n < account), None)


def who_due(service: str, account: int, every: float = 24 * 3600) -> bool:
    """該去讀登入的是誰了嗎：還不知道，而且一天內沒試過（讀不到的不要每次都試）"""
    state = load_state()
    tried = (state.get("who_tried") or {}).get(service, {}).get(str(account), 0)
    return not who_of(service, account, state) and time.time() - tried > every


def mark_who_tried(service: str, account: int) -> None:
    update_state(lambda s: s.setdefault("who_tried", {}).setdefault(service, {}).__setitem__(str(account), time.time()))


def forget_login(account: int, service: str, also: tuple[str, ...] = ()) -> None:
    """登出了一個服務（runner.sign_out）：清掉它的用量、用完紀錄、登入的是誰，記成沒登入。別的服務不動。
    also：共用這個登入的其他服務（NotebookLM 用 Gemini 的）"""
    key, names = str(account), (service, *also)

    def change(state):
        for group in PER_SERVICE:
            for name, per_service in (state.get(group) or {}).items():
                if name.split(":")[0] in names:  # "gemini:video"：影片另外記的用完紀錄
                    per_service.pop(key, None)
        state.setdefault("login", {}).setdefault(service, {})[key] = {"ok": False, "at": time.time()}
    update_state(change)


def save_who(service: str, account: int, who: str) -> None:
    """記下這個帳號在這個服務登入的是誰（信箱）：卡片、kit accounts 顯示，使用者才分得出是哪個帳號。
    只存在這台電腦的狀態檔裡；換了別的帳號登入，下次檢查就換成新的"""
    if not who:
        return
    def change(s):
        s.setdefault("who", {}).setdefault(service, {})[str(account)] = who
    update_state(change)


def who_of(service: str, account: int, state: dict | None = None) -> str:
    """上次記下的這個帳號在這個服務登入的是誰（沒有就空字串）"""
    return ((load_state() if state is None else state).get("who") or {}).get(service, {}).get(str(account), "")


def _forget(state: dict, account: int) -> None:
    """移除帳號後，把它的名字、停用、用量、用完紀錄、登入紀錄、登入的信箱、用哪個資料夾都清掉"""
    key = str(account)
    for group in ("names", "folders"):
        (state.get(group) or {}).pop(key, None)
    state["disabled"] = [n for n in state.get("disabled", []) if int(n) != account]
    for group in PER_SERVICE:
        for per_service in (state.get(group) or {}).values():
            per_service.pop(key, None)


def renumber(old: int, new: int) -> bool:
    """帳號 old 改叫帳號 new（new 要是空號）：名字、停用、用量、登入紀錄都跟著走，資料夾不動。改好了回 True。
    呼叫的人要先確定沒有人在用它（runner.settle_numbers）"""
    done = []

    def change(state):
        have = accounts(state)
        if old not in have or new in have:
            return
        k = folder_of(old, state)
        _forget(state, new)  # 空號留下的舊資料
        for group in PER_SERVICE:
            for per_service in (state.get(group) or {}).values():
                if str(old) in per_service:
                    per_service[str(new)] = per_service.pop(str(old))
        for group in ("names", "folders"):
            (state.get(group) or {}).pop(str(new), None)
        if (state.get("names") or {}).get(str(old)):
            state["names"][str(new)] = state["names"].pop(str(old))
        if old in disabled(state):
            state["disabled"] = sorted((disabled(state) - {old}) | {new})
        (state.get("folders") or {}).pop(str(old), None)
        if k != new:
            state.setdefault("folders", {})[str(new)] = k
        done.append(True)
    update_state(change)
    return bool(done)


# ---- 移除了、但資料夾刪不掉的帳號（#6）----
# 2026-12 實測：專用 Chrome 身分用過、放幾分鐘後，裡面的 Default 整個變成「存取被拒」（檔案的權限是正常的，重新開機也一樣；
# 多半是防毒軟體在保護瀏覽器的資料），別的程式不能讀、不能刪。不繞過它：先記下「移除了」，帳號就不再出現、不再拿來用；
# 請 Chrome 自己把裡面的登入清掉；剩下的資料夾之後再試著刪（sweep_removed）。

def removed(state: dict | None = None) -> dict[int, dict]:
    """移除了、資料夾還在的：{資料夾號碼（folder_of）: {"at": 什麼時候移除的, "tried": 上次試著刪的時間, "cleared": 登入清掉了嗎}}"""
    items = (load_state() if state is None else state).get("removed") or {}
    return {int(n): info for n, info in items.items() if str(n).isdigit() and isinstance(info, dict)}


def _clear_login(k: int) -> bool:
    """請 Chrome 把第 k 個資料夾裡的登入清掉。清好了回 True"""
    from chrome_login import clear_cookies  # chrome_login 要用這支的 profile()：用到時才載入
    try:
        clear_cookies(folder_path(k))
        return True
    except Exception:  # noqa: BLE001  Chrome 開不起來這類：下次再清
        return False


def _drop_locks(folder: Path) -> None:
    """鎖檔（chrome_login.py 的、runner.py 的帳號鎖）留著也沒關係，刪得掉就刪"""
    for f in [folder.with_name(folder.name + ".lock"), *folder.parent.glob(f"{folder.name}.*.lock")]:
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass


def remove_account(account: int) -> str | None:
    """移除帳號（kit accounts remove、視窗程式共用）：專用 Chrome 身分丟到資源回收筒，再清掉它的狀態。
    None＝整個移除了；"open"＝那個帳號的專用 Chrome 視窗還開著，沒有移除；
    "kept"＝帳號移除了、登入清掉了，只是資料夾刪不掉；"kept_login"＝一樣，但登入也還沒清掉（之後會再試）"""
    k = folder_of(account)
    folder = folder_path(k)
    lock = folder.with_name(folder.name + ".lock")  # chrome_login.py 排隊用的鎖：背景正在讀這個帳號就等它讀完
    with file_lock(lock, wait=120):
        if in_use(account):
            from chrome_login import close_leftover  # 它要用這支：用到時才載入
            if not close_leftover(folder):  # 看不到的背景 Chrome 會關掉；使用者的視窗開著才回 "open"
                return "open"
        import login_pending  # 它要用這支的 LOGIN_LOG：用到時才載入
        gone, now = to_recycle_bin(folder), time.time()

        def change(state):
            if not gone:  # 先記下來：接下來清登入要幾秒，中途被關掉，帳號也不會又跑出來
                state.setdefault("removed", {})[str(k)] = {"at": now, "tried": now, "cleared": False}
            _forget(state, account)
            state["last_remove"] = now
        update_state(change)
        login_pending.drop(account)
    if gone:
        _drop_locks(folder)
        return None
    if not _clear_login(k):
        return "kept_login"
    _note_removed(k, cleared=True)
    return "kept"


def _note_removed(k: int, **info) -> None:
    def change(s):
        if str(k) in (s.get("removed") or {}):
            s["removed"][str(k)].update(info)
    update_state(change)


def sweep_removed(every: float = 24 * 3600) -> list[int]:
    """再試著刪移除了、資料夾還在的帳號（一個帳號 every 秒最多試一次）；登入還沒清掉的也再清一次。回傳這次刪掉的資料夾號碼"""
    done = []
    for n, info in sorted(removed().items()):
        folder = folder_path(n)
        if folder.exists():
            if time.time() - float(info.get("tried") or 0) < every:
                continue
            _note_removed(n, tried=time.time())
            with file_lock(folder.with_name(folder.name + ".lock"), wait=5) as got:
                if not got or n not in removed() or folder_in_use(folder):  # 正在用、或剛剛又拿來用了：不動它
                    continue
                gone = to_recycle_bin(folder)
            if not gone:
                if not info.get("cleared") and _clear_login(n):
                    _note_removed(n, cleared=True)
                continue
        update_state(lambda s, n=n: (s.get("removed") or {}).pop(str(n), None))
        _drop_locks(folder)
        done.append(n)
    return done


def to_recycle_bin(path: Path) -> bool:
    """把資料夾丟到資源回收筒（不是直接刪掉，後悔還拿得回來）。成功回 True"""
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
    op = SHFILEOPSTRUCTW(None, FO_DELETE, str(path) + "\0", None,
                         FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI, False, None, None)
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return rc == 0 and not op.fAnyOperationsAborted and not path.exists()


# 要明確說「額度／次數用完了」才算。只看「limit」「token」「不足」這種單一個字會把別的回覆（光線不足、檔案大小上限…）也當成用完（#3）
_GAP = r"[^。！？.!?\n]{0,24}?"
_WHAT = r"(?:額度|额度|配額|配额|用量|次數|次数|點數|点数|quota|credits?|usage|allowance)"
LIMIT_SAID = re.compile("|".join((
    rf"{_WHAT}{_GAP}(?:用完|用盡|用尽|用光|耗盡|耗尽|不足|不夠|不够|已達|已达|達到|达到|超過|超过)",
    rf"(?:用完|用盡|用尽|用光|耗盡|耗尽|超過|超过){_GAP}{_WHAT}",
    rf"(?:已達|已达|達到|达到|超過|超过|到達|到达){_GAP}(?:生成|產生|产生|建立|使用|每日|每週|每周|每天|今天|今日|方案){_GAP}(?:上限|限制)",
    rf"(?:生成|使用|每日|每週|每周|每天|今天|今日|方案){_GAP}(?:已達|已达|達到|达到|到達|到达){_GAP}(?:上限|限制)",
    rf"(?:今天|今日){_GAP}(?:無法|无法|不能|沒辦法|没办法)(?:再|繼續|继续){_GAP}(?:圖|图|影片|视频)",
    rf"\b(?:reached|exceeded|hit|over){_GAP}\b(?:limits?|quota)\b",
    r"\b(?:usage|rate|daily|weekly|monthly|plan|generation|image|video|message|quota|credit)[ _-]limits?[ _-](?:has been |was |is )?(?:reached|exceeded|hit)",
    r"\bquota[ _-](?:has been |is |was )?(?:exceeded|exhausted|reached)",
    r"\b(?:insufficient|not enough|out of|no more|run out of|no)[ _-](?:remaining[ _-])?(?:usage[ _-])?(?:credits?|quota|tokens?|balance)\b",
)), re.I)


def limit_said(text: str) -> str:
    """回覆裡說額度用完的那一小段（記進 limit.log 用）；沒說就空字串"""
    m = LIMIT_SAID.search(text or "")
    return " ".join(text[max(0, m.start() - 60):m.end() + 60].split()) if m else ""


def looks_like_limit(text: str) -> bool:
    """回覆明確說額度用完（不是描述被拒絕）"""
    return bool(limit_said(text))


def login_hint(account: int = 1) -> str:
    cmd = "tools/kit.ps1 login" if account == 1 else f"tools/kit.ps1 login {account}"
    return f"請跟 AI 說「幫我重新登入」（或執行 {cmd}），在新的 Chrome 視窗裡登入，登入好關掉視窗"
