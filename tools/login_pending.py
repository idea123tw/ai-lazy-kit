"""還沒存回專用 Chrome 的新登入（#9）。

Muse 會一直換發新的登入，要存回那個帳號的專用 Chrome。存的時候 Chrome 開不起來（電腦太忙），以前就丟掉了，
專用 Chrome 留著舊的登入，之後就變成「沒有登入」。現在先收在這裡，下次用那個帳號之前再存一次。

登入資料不能明文放在硬碟上：用 Windows 的資料保護（DPAPI，Chrome 自己也是用這個）加密，只有這台電腦的這個使用者解得開；
加密不了就不存。存好、重新登入、移除帳號、超過 MAX_AGE 就刪掉。
"""
import ctypes
import json
import os
import time
from pathlib import Path

from accounts import LOGIN_LOG

MAX_AGE = 3 * 24 * 3600


def _file(account: int) -> Path:
    return LOGIN_LOG.with_name(f"pending-login-{account}.bin")


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _dpapi(name: str, data: bytes) -> bytes | None:
    """CryptProtectData／CryptUnprotectData；做不到（不是 Windows、別人加密的）回 None"""
    try:
        call = getattr(ctypes.WinDLL("crypt32"), name)
        free = ctypes.WinDLL("kernel32").LocalFree
    except (AttributeError, OSError):
        return None
    free.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = _Blob(len(data), ctypes.cast(buf, ctypes.c_void_p)), _Blob()
    if not call(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):  # 1＝不要跳出視窗
        return None
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        free(dst.data)


def keep(account: int, cookies: list[dict]) -> bool:
    """收好這些 cookie（chrome_login.save_cookies 的格式）。收好了回 True"""
    sealed = _dpapi("CryptProtectData", json.dumps({"at": time.time(), "cookies": cookies}).encode())
    if not sealed:
        return False
    path = _file(account)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(sealed)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def load(account: int) -> list[dict]:
    """還沒存回去的 cookie；沒有、解不開、太舊是空的"""
    try:
        data = json.loads(_dpapi("CryptUnprotectData", _file(account).read_bytes()) or b"{}")
    except (OSError, ValueError):
        return []
    if time.time() - data.get("at", 0) > MAX_AGE:
        drop(account)
        return []
    return data.get("cookies") or []


def move(old: int, new: int) -> None:
    """帳號 old 改叫帳號 new 了（accounts.renumber）"""
    drop(new)
    try:
        os.replace(_file(old), _file(new))
    except OSError:
        pass  # 沒有還沒存回去的


def drop(account: int) -> None:
    try:
        _file(account).unlink(missing_ok=True)
    except OSError:
        pass
