"""NotebookLM（Google；透過開源的 notebooklm-py，非 Google 官方）：只拿來把錄音轉成逐字稿。

登入跟 Gemini 共用同一個 Google 帳號，不用另外登入（login_key = "gemini"），所以不在 SERVICES 裡：
登入視窗、帳號卡片、剩餘額度都不用多一格。真正連線的是 tools/notebooklm_worker.py（另一個程式，登入狀態從 stdin 給它）。
"""
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

import transcript
from accounts import login_hint
from chrome_login import LoginError, read_cookie_list

from .base import NotLoggedIn, NotReady, Result, Service

WORKER = Path(__file__).resolve().parent.parent / "notebooklm_worker.py"
PACKAGE = "notebooklm-py"
NEXT_MAJOR = "0.9"         # 跟 notebooklm_worker.py 最上面的範圍一樣：這版以後的不自動換
MAX_SIZE = 200 * 1024 * 1024
TIME_LIMIT = 60 * 60       # 整個過程（上傳加轉）最多等多久，比 worker 自己的時限長


class NotebookLM(Service):
    key = "notebooklm"
    name = "NotebookLM"
    login_key = "gemini"   # 登入紀錄跟 Gemini 共用（同一個 Google 帳號）
    has_usage = False      # 看不到還剩多少
    transcribe_rank = 0    # 最快、最完整，先用它
    transcribe_whole = True
    transcribe_note = False
    transcribe_wait = "一小時的錄音大約要等一兩分鐘"

    def transcribe(self, account: int, audio: Path, note: str, out_dir: Path, say) -> Result:
        label = self.label(account)
        if audio.stat().st_size > MAX_SIZE:
            return Result("fail", message=f"{label}：錄音太大了（NotebookLM 最多 {MAX_SIZE // 1024 // 1024} MB）", final=True)
        try:
            cookies = read_cookie_list("https://notebooklm.google.com/", account)
        except LoginError as e:
            raise NotReady(str(e))
        if not any(c["name"] == "__Secure-1PSID" for c in cookies):
            raise NotLoggedIn(f"還沒登入 Google（或登入過期了）：{login_hint(account)}")
        login = json.dumps({"cookies": cookies, "origins": []})
        say(f"{label} 轉逐字稿中（{audio.stat().st_size / 1e6:.0f} MB，整個錄音一次轉），{self.transcribe_wait}…")
        with tempfile.TemporaryDirectory(prefix="ai-kit-nblm-") as work:
            out = Path(work) / "out.txt"
            result = self._run(audio, out, login, label, say)
            if result.get("error") == "tool" and self._newer(result.get("version")):
                say(f"{label}：出錯了，換新版的 NotebookLM 工具再試一次…")
                result = self._run(audio, out, login, label, say, upgrade=True)
            if result.get("ok") and out.is_file():
                return Result("ok", [transcript.save(audio, out.read_text(encoding="utf-8"), out_dir)])
        kind, detail = result.get("error", "tool"), str(result.get("detail") or "")
        if kind == "login":
            raise NotLoggedIn(f"Google 登入過期了：{login_hint(account)}")
        if kind == "limit":
            return Result("limit", message=f"{label}：今天的次數用完了，換下一個帳號")
        if kind == "rejected":  # 換帳號也一樣
            return Result("fail", message=f"{label}：轉不了這個錄音（可能沒有人聲，或格式不支援）", final=True)
        why = {"timeout": "等太久沒有轉好", "network": "連不上 NotebookLM（可能是網路不穩）"}.get(kind) or f"出錯了（{detail[:150]}）"
        return Result("fail", message=f"{label}：{why}，換下一個帳號")

    def _run(self, audio: Path, out: Path, login: str, label: str, say, upgrade: bool = False) -> dict:
        """跑一次 notebooklm_worker.py，把進度說出來，回傳它最後說的結果（加上 version）"""
        from updater import find_uv
        uv = find_uv()
        if not uv:
            return {"error": "setup", "detail": "找不到 uv"}
        env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "AI_KIT_EVENTS")}
        env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        cmd = [uv, "run", "-q", *(["--upgrade"] if upgrade else []), str(WORKER), str(audio), str(out)]
        result, version, errors = {}, None, []
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    encoding="utf-8", errors="replace", env=env,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            return {"error": "setup", "detail": f"執行不了 uv（{e}）"}
        reader = threading.Thread(target=lambda: errors.extend(proc.stderr.read().splitlines()[-3:]), daemon=True)
        reader.start()
        timer = threading.Timer(TIME_LIMIT, proc.kill)
        timer.daemon = True
        timer.start()
        try:
            try:
                proc.stdin.write(login)
                proc.stdin.close()
            except OSError:
                pass  # 程式一開始就結束了：原因在 stderr
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if "version" in event:
                    version = event["version"]
                elif event.get("stage") == "listening":
                    say(f"{label}：上傳好了，NotebookLM 正在聽…")
                elif "ok" in event or "error" in event:
                    result = event
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
        reader.join(timeout=5)
        return {**(result or {"error": "setup", "detail": (errors or ["沒有回應"])[-1]}), "version": version}

    @staticmethod
    def _newer(version: str | None) -> bool:
        """PyPI 有沒有比現在這版新的（同一個大版本）：網站改版時，多半是工具要更新"""
        import updater
        if not version or updater.disabled():
            return False
        try:
            latest = updater.pypi_latest(PACKAGE)
        except Exception:  # noqa: BLE001  沒有網路
            return False
        return updater.newer(latest, version) and updater.newer(NEXT_MAJOR, latest)

    def all_failed_transcript_text(self) -> str:
        return "每個 Google 帳號的 NotebookLM 都沒有轉出逐字稿。"

    def no_account_text(self) -> str:
        return f"NotebookLM 沒有可以用的 Google 帳號：{login_hint()}"
