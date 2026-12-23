"""在 muse-cli 的 Python 裡跑：讓 muse-cli 跟專用 Chrome 用同一個身分，並記下 Muse 換發的 cookie。

為什麼（2026-12 實測，詳見 chrome_login.py 最上面）：muse-cli 對 Muse 自稱 Mac 的 Chrome 153（sec-ch-ua 又說 154、macOS），
登入用的卻是 Windows 的 Chrome；同一個登入換來換去，Muse（Meta）會把它作廢。而且 Muse 有時會在回應裡換發新的登入
（Set-Cookie: hatch_sess=…），muse-cli 不會留下來，專用 Chrome 裡留著的就變成舊的，下次拿去用就被登出。

services/muse.py 的 muse_session 用環境變數告訴這支：
  AI_KIT_MUSE_UA        User-Agent（這台電腦的 Chrome，chrome_login.browser_identity）
  AI_KIT_MUSE_HEADERS   其他身分標頭（sec-ch-ua 這類），JSON
  AI_KIT_COOKIE_SINK    回應裡有 Set-Cookie 就一行一個 JSON（{"url", "set_cookie": [...]}）接在這個檔案後面；
                        跑完 muse_session 讀回去寫進專用 Chrome（檔案在暫存資料夾，跟 cookies.txt 一起刪掉）
裝在 curl_cffi 這一層（muse-cli 每個請求、WebSocket 都經過它），不管 muse-cli 在哪裡組標頭都換得到。
muse-cli 改版、這裡裝不上的話照樣跑（只是用回它自己的身分），不會因為這樣不能畫圖。

用法：python -I -X utf8 muse_identity.py <muse-cli 的參數>      （跟 python -m muse_cli 一樣，先裝好再跑）
      muse_upload.py 自己 import 這支、呼叫 install()
"""
import json
import os
import runpy
import sys


def identity_headers() -> dict:
    """要換上的標頭（沒設定就是空的）"""
    headers = {}
    try:
        headers.update(json.loads(os.environ.get("AI_KIT_MUSE_HEADERS") or "{}"))
    except ValueError:
        pass
    if os.environ.get("AI_KIT_MUSE_UA"):
        headers["User-Agent"] = os.environ["AI_KIT_MUSE_UA"]
    return headers


def merge(headers, extra: dict) -> dict:
    """原本的標頭加上 extra（名稱不分大小寫，extra 蓋掉原本的）"""
    out = dict(headers or {})
    lower = {k.lower() for k in extra}
    for key in [k for k in out if str(k).lower() in lower]:
        del out[key]
    out.update(extra)
    return out


def record(sink: str, response) -> None:
    """回應（和中間轉址的回應）裡的 Set-Cookie 接在 sink 後面"""
    for r in [*(getattr(response, "history", None) or []), response]:
        try:
            lines = [v for v in r.headers.get_list("set-cookie") if v]
        except Exception:  # noqa: BLE001  讀不到標頭就算了
            continue
        if lines:
            with open(sink, "a", encoding="utf-8") as f:
                f.write(json.dumps({"url": str(r.url), "set_cookie": lines}) + "\n")


def install() -> list[str]:
    """裝上去；回傳裝好的項目（"identity"、"cookies"；muse-cli 改版裝不上的不會出現）"""
    done = []
    extra = identity_headers()
    sink = os.environ.get("AI_KIT_COOKIE_SINK")
    if not extra and not sink:
        return done
    try:
        from curl_cffi.requests import Session, WebSocket
    except Exception:  # noqa: BLE001
        return done
    try:
        original = Session.request

        def request(self, *args, **kwargs):
            if extra:
                kwargs["headers"] = merge(kwargs.get("headers"), extra)
            response = original(self, *args, **kwargs)
            if sink:
                try:
                    record(sink, response)
                except Exception:  # noqa: BLE001  記不下來不影響 muse-cli
                    pass
            return response

        Session.request = request
        done += (["identity"] if extra else []) + (["cookies"] if sink else [])
    except Exception:  # noqa: BLE001
        return done
    if extra:
        try:
            connect = WebSocket.connect

            def ws_connect(self, *args, **kwargs):
                kwargs["headers"] = merge(kwargs.get("headers"), extra)
                return connect(self, *args, **kwargs)

            WebSocket.connect = ws_connect
        except Exception:  # noqa: BLE001
            pass
    return done


if __name__ == "__main__":
    install()
    sys.argv = ["muse-cli", *sys.argv[1:]]
    runpy.run_module("muse_cli", run_name="__main__", alter_sys=True)
