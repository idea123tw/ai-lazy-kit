# How it works

[繁體中文](程式說明.md) · [Back to the introduction](../README.en.md) · [User guide](guide.en.md) · [FAQ](faq.en.md)

Everything is open source. You can read any of it in Notepad.

## What each program does

| File | What it does |
|---|---|
| `tools/kit.ps1` | The entry point for every command. `setup` installs [uv](https://docs.astral.sh/uv/) (with winget, or uv’s own installer) and muse-cli, and creates the desktop icon |
| `tools/doctor.ps1` | Checks whether this PC can run the kit. It only reads, never changes anything |
| `tools/kit.py` | The Python side of the commands: sign in, draw, status, accounts and so on |
| `tools/app.py`, `tools/ui/` | The window: a small web service that only this PC can reach (127.0.0.1 with a one-time key), shown in Chrome’s app mode |
| `tools/chrome_login.py` | **The important one.** Starts the separate Chrome in the background, reads the site’s sign-in from it, and closes it. Cookies stay in memory. Sign-ins that Muse renews are saved back to that Chrome |
| `tools/login_pending.py` | If a renewed sign-in can’t be saved right away, keeps it encrypted with Windows DPAPI (only your user on this PC can open it) for up to 3 days, then deletes it |
| `tools/accounts.py` | Which accounts exist, how much each has left and when it resets. Stores numbers and times, no sign-in data. When a service says the quota is used up, its message is kept in `limit.log` on your computer |
| `tools/runner.py` | Picks the account to use and moves on to the next one when needed |
| `tools/status.py` | Reads how much is left on each account |
| `tools/services/` | One file per service: Muse, Gemini, NotebookLM |
| `tools/muse_identity.py`, `tools/muse_upload.py` | Make muse-cli present the same browser identity as your Chrome, and attach files the way Muse’s website does |
| `tools/notebooklm_worker.py`, `tools/transcript.py`, `tools/speakers.py`, `tools/audio_split.py` | Transcripts: transcribing, labelling speakers, splitting long recordings and joining audio |
| `tools/ocr.py`, `tools/doc_tools.py` | Images and PDFs to text, and the Word file |
| `tools/speech.py` | Reading aloud: splitting long texts and matching each part to its audio |
| `tools/projects.py` | Puts files made from another project into `img/<project name>`, and prints the instructions to paste there |
| `tools/mcp_server.py`, `tools/mcp_setup.py` | Let AI assistants in other projects use the kit (MCP) |
| `AI-Lazy-Kit.exe`, `runtime/` (no-install download only) | Double-click to open the window. The EXE only runs `tools/kit.ps1 app`; `runtime` holds uv, Python, muse-cli and the packages, so nothing has to be installed. Built by `tools/windows/build.ps1` on GitHub Actions, which opens it on a clean Windows before publishing |
| `tools/updater.py` | Automatic updates. The kit’s own update is compared with its SHA-256 and test-run before it replaces anything, and rolled back if it fails |
| `tools/locks.py` | Makes programs wait for each other when they need the same account |
| `AGENTS.md`, `CLAUDE.md` | Instructions for AI assistants |

## Why a separate Chrome

Chrome on Windows encrypts its sign-in data, so other programs can’t simply read your everyday Chrome. The usual workarounds are worse:

- **Copying cookies by hand** is like handing over the keys to your account, and they leak easily.
- **Turning on remote debugging in your everyday Chrome** lets any program on the PC control it, including your bank and your mail.

So the kit uses another Chrome that is signed in **only to Muse and Google**. Your everyday Chrome is never touched.

## Risks and license

- [muse-cli](https://github.com/nikships/muse-cli) (MIT), gemini-webapi (AGPL-3.0) and notebooklm-py (MIT) are community tools, **not official Muse or Google products**. They connect the way the websites do. The platforms may consider this a violation of their terms, and **your account could be restricted**. Judge the risk yourself and avoid using your most important account.
- The kit doesn’t contain their code. They are downloaded from PyPI during setup.
- **Never give anyone the separate Chrome folders** (`%USERPROFILE%\.ai-chrome`, `.ai-chrome-2`, …). They contain your sign-in.
- Check the terms of Muse and Google before using results commercially.
- Don’t use the kit to depict real people, impersonate anyone, or infringe trademarks or copyrights.

The kit itself is under the [MIT License](../LICENSE), © 2026 創意123.
