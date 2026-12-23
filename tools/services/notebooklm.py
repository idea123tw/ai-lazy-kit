"""NotebookLM（Google；透過開源的 notebooklm-py，非 Google 官方）：只拿來把錄音轉成逐字稿、猜逐字稿裡是誰說的。

登入跟 Gemini 共用同一個 Google 帳號，不用另外登入（login_key = "gemini"），所以不在 SERVICES 裡：
登入視窗、帳號卡片、剩餘額度都不用多一格。真正連線的是 tools/notebooklm_worker.py（另一個程式，登入狀態從 stdin 給它）。
"""
import hashlib
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

import speakers
import transcript
from accounts import login_hint
from chrome_login import LoginError, read_cookie_list

from .base import NotLoggedIn, NotReady, Result, Service

WORKER = Path(__file__).resolve().parent.parent / "notebooklm_worker.py"
PACKAGE = "notebooklm-py"
NEXT_MAJOR = "0.9"         # 跟 notebooklm_worker.py 最上面的範圍一樣：這版以後的不自動換
MAX_SIZE = 200 * 1024 * 1024
TIME_LIMIT = 60 * 60       # 整個過程（上傳加轉）最多等多久，比 worker 自己的時限長
SPEAKER_LIMIT = 40 * 60    # 猜說話的人最多等多久（實測 2 小時 11 分的會議大約 6 分鐘）


class NotebookLM(Service):
    key = "notebooklm"
    name = "NotebookLM"
    login_key = "gemini"   # 登入紀錄跟 Gemini 共用（同一個 Google 帳號）
    has_usage = False      # 看不到還剩多少
    transcribe_rank = 0    # 最快、最完整，先用它
    transcribe_whole = True
    transcribe_note = False
    transcribe_wait = "一小時的錄音大約要等一兩分鐘"

    @staticmethod
    def _login(account: int) -> str:
        try:
            cookies = read_cookie_list("https://notebooklm.google.com/", account)
        except LoginError as e:
            raise NotReady(str(e))
        if not any(c["name"] == "__Secure-1PSID" for c in cookies):
            raise NotLoggedIn(f"還沒登入 Google（或登入過期了）：{login_hint(account)}")
        return json.dumps({"cookies": cookies, "origins": []})

    def transcribe(self, account: int, audio: Path, note: str, out_dir: Path, say) -> Result:
        label = self.label(account)
        if audio.stat().st_size > MAX_SIZE:
            return Result("fail", message=f"{label}：錄音太大了（NotebookLM 最多 {MAX_SIZE // 1024 // 1024} MB）", final=True)
        login = self._login(account)
        say(f"{label} 轉逐字稿中（{audio.stat().st_size / 1e6:.0f} MB，整個錄音一次轉），{self.transcribe_wait}…")
        with tempfile.TemporaryDirectory(prefix="ai-kit-nblm-") as work:
            out = Path(work) / "out.txt"
            result = self._run([str(audio), str(out)], login, label, say)
            if result.get("ok") and out.is_file():
                return Result("ok", [transcript.save(audio, out.read_text(encoding="utf-8"), out_dir)])
        return self._failed(result, label, account)

    def speakers(self, account: int, path: Path, note: str, say) -> Result:
        """猜每一句是誰說的，寫回 path（字不改，只在前面加名字）。
        做到一半的（換帳號、中途斷掉）記在暫存資料夾的工作檔，下次接著做"""
        label = self.label(account)
        try:
            lines = speakers.parse(speakers.read(path))
        except (OSError, UnicodeDecodeError) as e:
            return Result("fail", message=f"讀不到逐字稿（{e}）", final=True)
        grouped = speakers.parts_of(lines) > 1
        if grouped:  # Gemini 一段一段轉的：每一段的說話者對到整場的同一個人
            found = speakers.groups(lines)
            said = [line for line in lines if line.who]
            data = {"lines": [line.text for line in said], "groups": [found.index((line.part, line.who)) + 1 for line in said]}
        else:
            lines = speakers.strip_labels(lines)  # 標過的：重新猜
            data = {"lines": [p for _, p in speakers.pieces(lines)]}
        if len(data["lines"]) < 2:
            return Result("fail", message="逐字稿太短了，看不出是誰說的", final=True)
        data["names"] = note.strip()
        job = Path(tempfile.gettempdir()) / f"ai-kit-speakers-{hashlib.sha1(str(path).lower().encode()).hexdigest()[:12]}.json"
        try:  # 同一份逐字稿、同樣的說明做到一半的：接著做
            old = json.loads(job.read_text(encoding="utf-8"))
            if all(old.get(k) == data.get(k) for k in ("lines", "groups", "names")):
                data = old
        except (OSError, ValueError):
            pass
        job.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        login = self._login(account)
        size = len(set(data["groups"])) if grouped else len(data["lines"])
        say(f"{label} 猜每一句是誰說的（{size} {'個說話者' if grouped else '句'}，看文字猜的，不是聽聲音），大約要等幾分鐘…")
        result = self._run(["--speakers", str(job)], login, label, say, limit=SPEAKER_LIMIT)
        if result.get("ok"):
            try:
                done = json.loads(job.read_text(encoding="utf-8"))
                names = {code: p.get("name") or "" for code, p in (done.get("roster") or {}).items()}
                text = (speakers.write_groups if grouped else speakers.write_plain)(lines, done["who"], names)
                speakers.write(path, text)
            except (OSError, ValueError, KeyError) as e:
                return Result("fail", message=f"{label}：存不了標好的逐字稿（{e}）", final=True)
            job.unlink(missing_ok=True)
            who = "、".join(n for n in names.values() if n) or f"{len(names)} 個人"
            return Result("ok", [path], message=f"說話的人：{who}（NotebookLM 看文字猜的，可能會標錯）")
        if result.get("error") == "unclear":
            job.unlink(missing_ok=True)
            return Result("fail", message=f"{label}：看不出是誰說的（可能只有一個人說話，或內容太短）", final=True)
        return self._failed(result, label, account)

    def _failed(self, result: dict, label: str, account: int) -> Result:
        kind, detail = result.get("error", "tool"), str(result.get("detail") or "")
        if kind == "login":
            raise NotLoggedIn(f"Google 登入過期了：{login_hint(account)}")
        if kind == "limit":
            return Result("limit", message=f"{label}：今天的次數用完了，換下一個帳號")
        if kind == "rejected":  # 換帳號也一樣
            return Result("fail", message=f"{label}：轉不了這個錄音（可能沒有人聲，或格式不支援）", final=True)
        why = {"timeout": "等太久沒有轉好", "network": "連不上 NotebookLM（可能是網路不穩）"}.get(kind) or f"出錯了（{detail[:150]}）"
        return Result("fail", message=f"{label}：{why}，換下一個帳號")

    def _run(self, args: list[str], login: str, label: str, say, limit: float = TIME_LIMIT) -> dict:
        """跑 notebooklm_worker.py；出錯而且 PyPI 有新版的話，換新版再跑一次"""
        result = self._run_once(args, login, label, say, limit)
        if result.get("error") == "tool" and self._newer(result.get("version")):
            say(f"{label}：出錯了，換新版的 NotebookLM 工具再試一次…")
            result = self._run_once(args, login, label, say, limit, upgrade=True)
        return result

    def _run_once(self, args: list[str], login: str, label: str, say, limit: float, upgrade: bool = False) -> dict:
        """跑一次 notebooklm_worker.py，把進度說出來，回傳它最後說的結果（加上 version）"""
        from updater import find_uv
        uv = find_uv()
        if not uv:
            return {"error": "setup", "detail": "找不到 uv"}
        env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "AI_KIT_EVENTS")}
        env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        cmd = [uv, "run", "-q", *(["--upgrade"] if upgrade else []), str(WORKER), *args]
        result, version, errors = {}, None, []
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    encoding="utf-8", errors="replace", env=env,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            return {"error": "setup", "detail": f"執行不了 uv（{e}）"}
        reader = threading.Thread(target=lambda: errors.extend(proc.stderr.read().splitlines()[-3:]), daemon=True)
        reader.start()
        timer = threading.Timer(limit, proc.kill)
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
                elif "people" in event:
                    say(f"{label}：看出 {event['people']} 個說話的人，接著一句一句對…")
                elif "asked" in event:
                    if self.progress:
                        self.progress(event["asked"], event.get("of") or 0)
                    else:
                        say(f"  {event['asked']}/{event.get('of')}")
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

    def all_failed_speakers_text(self) -> str:
        return "每個 Google 帳號的 NotebookLM 都沒有標出說話的人：逐字稿還在，可以晚一點再試一次。"

    def no_account_text(self) -> str:
        return f"NotebookLM 沒有可以用的 Google 帳號：{login_hint()}"
