# User guide

[繁體中文](使用說明.md) · [Back to the introduction](../README.en.md) · [FAQ](faq.en.md) · [How it works](how-it-works.en.md)

Step-by-step setup, how to use each feature, and using the kit from your other projects.
If you don’t use an AI assistant, the [three steps in the introduction](../README.en.md#get-started-in-three-steps) are enough. Skip to section 3.
That download (`ai-lazy-kit-windows.zip`, about 90 MB) needs no installation: extract it and double-click **AI-Lazy-Kit**. It also puts an icon on your desktop. If you move the folder, open AI-Lazy-Kit once and the icon follows. To get rid of the kit, remove your accounts in the window, then delete the folder and the icon (your pictures are in `img`).

- [1. What you need](#1-what-you-need)
- [2. Let your AI assistant set it up](#2-let-your-ai-assistant-set-it-up)
- [3. The window](#3-the-window)
- [4. Asking your AI assistant](#4-asking-your-ai-assistant)
- [5. Several accounts](#5-several-accounts)
- [6. Using it from your other projects](#6-using-it-from-your-other-projects)
- [7. Updates](#7-updates)
- [8. Using the command line](#8-using-the-command-line)

> The window is available in 14 languages. The setup screen, the command line and the “Details” messages are in Traditional Chinese. An AI assistant will translate them for you if you ask it to speak your language.

## 1. What you need

- **Windows 10 or 11** and **Google Chrome**.
- **A Muse account**: sign up at <https://muse.ai/>.
- **A Google account**, only if you want Gemini or NotebookLM (transcripts and image-to-text use Google).
- Optional: an AI assistant that can run commands on your PC, such as [Claude Code](https://claude.com/claude-code) or [OpenCode](https://opencode.ai/).

Muse, Gemini and NotebookLM are reached through **unofficial** tools. Please read [Risks and license](how-it-works.en.md#risks-and-license) first.

## 2. Let your AI assistant set it up

1. Paste this to your assistant:

   > Please download https://github.com/idea123tw/ai-lazy-kit/releases/latest/download/ai-lazy-kit.zip , extract it to C:\ai-lazy-kit, read the AGENTS.md inside, and set it up for me. Talk to me in English.

2. When it asks whether it may run commands or open that folder, choose **Allow**. Installing takes 1 to 3 minutes the first time.
3. It opens a **new Chrome window** with a Muse tab and a Gemini tab. This Chrome is only for AI and separate from yours, so it is normal that nothing is signed in.
   - Sign in on the Muse tab. For Gemini, sign in to Google on the Gemini tab.
   - If Chrome asks whether to sign in to Chrome or turn on sync, decline.
   - **Close that whole Chrome window when you are done.** The kit can’t read the sign-in while it is open.
4. Tell your assistant you are done. It checks the sign-in, and then you can start.

Later, open your assistant **in the `C:\ai-lazy-kit` folder**. That is where it finds the instructions.

You only sign in once. Muse often renews its sign-in, and the kit saves the renewed one for you. If it really expires, ask your assistant to “sign me in again”.

## 3. The window

Double-click **AI Lazy Kit** on your desktop.

- **Draw** and **Video**: describe what you want, pick a shape, and for pictures choose 1 to 4. Results are saved in the `img` folder and appear under “Recent images”. You can convert `.webp` pictures to PNG with one click.
- **Transcribe**: choose a recording and start. By default NotebookLM transcribes the whole recording at once, then each line is labelled with who said it. The transcript is a `.txt` file next to the recording.
  - The names are **guesses** made from the text. Click a name to correct one line or the whole transcript.
  - Use **Fix a word** to replace a misheard word everywhere.
- **To text**: choose images or PDFs (several at once is fine, and you can reorder them). You get a Word file and a text file next to the first file.
- **Read aloud**: paste text or choose a text file, pick a speed and, if you like, a voice. Long texts are split up, read by several accounts at the same time and joined into one mp3.
- **My accounts**: each card shows how much is left. **The fuller the bar, the more is left.** Every card says when it was last updated, and it refreshes by itself after an account has been used, or when you come back to the window. The numbers show what is **left**; Gemini’s own page shows what is **used**. “Couldn’t read it this time” means the number is from an earlier check. You don’t need to sign in again.
- **Email addresses on a card** show which Muse and Google account is signed in. **Duplicate** means the same account is already on another card, so this one isn’t used: click Sign out, then sign in to a different account.
- **⋯ on a card**: rename, sign in again, turn off for now, sign out of just Muse or just Gemini, or remove the account.
- **Top right**: change the language, or open **About** for the version, links and **Check for updates**.

## 4. Asking your AI assistant

Open it in the kit’s folder and use plain words.

| You want | Say something like |
|---|---|
| A picture | “Draw an orange cat sunbathing by the window, warm and realistic, landscape 16:9, no text in the picture” |
| Several versions | “Draw 4 of them” |
| A picture based on another | “Redraw C:\pics\sketch.png as a watercolor” (up to 4 reference images) |
| A video | “Make a video of a Shiba Inu running on the beach at sunset, landscape” |
| A transcript | “Transcribe C:\recordings\weekly.m4a. The speakers are Emma and Daniel.” |
| Correct a speaker | “In that transcript, Speaker 2 is Sophie” |
| Text from a scan | “Turn D:\scans\contract.pdf into text” |
| An mp3 | “Read C:\article.txt aloud, a bit slower” |
| What is left | “How much is left on each account?” |

Good to know:

- **Descriptions**: say what is in the picture, the style, and the shape. AI-drawn letters are often wrong, so add “no text or logos in the picture” unless you need them. Real people and brand logos are refused.
- **Time**: a picture takes 20 to 60 seconds, a video 1 to 3 minutes. A 2 h 11 min meeting took about 3.5 minutes to transcribe and about 6 more to label the speakers.
- **Muse or Gemini**: the kit tries Muse first. Say “use Gemini” to choose. Muse pictures are `.webp`, Gemini pictures are `.jpg`.
- **Recordings**: m4a, mp3, wav and most other formats, up to 500 MB. They are uploaded to **your own** Google or Muse account and removed afterwards. Think twice before uploading confidential recordings or documents.
- **Scans**: up to 50 files or 300 pages at a time, handled by Gemini. **Check numbers, amounts and names against the original.**
- **Reading aloud** uses Muse and reads the text word for word. If a word is mispronounced, spell it the way it sounds and run it again with the same name. Only the changed parts are read again.

## 5. Several accounts

Click **＋ Add account** in the window, or tell your assistant “I have another account”. Each account gets its own separate Chrome.

- **Extra Muse tokens** (from an invite code; they never expire) are only used after the weekly limit runs out. The card then says “Using extra tokens”. The kit uses accounts with weekly quota left first.
- Accounts with plenty left **take turns**. Those with less than 20% left are kept for last, and used-up accounts wait until they reset (weekly for Muse, every 5 hours and weekly for Gemini).
- With several accounts, several pictures are drawn at the same time.
- If two accounts always show the same percentage and the same reset time, they are probably the same Muse account signed in twice. Choose **⋯** → **Sign in again**, sign out of Muse first, then sign in with the other account.
- Removing an account takes it off the list right away and clears its sign-in on this PC. Your Muse or Google account itself and your pictures are not touched.

## 6. Using it from your other projects

**Connect Claude Code and OpenCode.** In the kit’s folder, tell your assistant “let my other projects use this kit”. It registers the kit as an MCP server. Restart Claude Code or OpenCode, and in any project you can say “use AI Lazy Kit to draw … and put it in this project’s images folder”.

**One folder per project.** Pictures, videos and audio made from another project go into `img\<project name>` inside the kit, so projects don’t get mixed up. The name is the project’s folder name. Existing pictures are not moved.

**The assistant over there doesn’t know how to use the kit?** Print ready-made instructions and paste them into that project’s `CLAUDE.md` or `AGENTS.md`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\ai-lazy-kit\tools\kit.ps1 howto "my-website"
```

They cover the full commands, where files are saved, how long to wait and how to ask for several pictures. The text is in Chinese, which AI assistants read without trouble.

## 7. Updates

The kit and the tools it uses check for updates once a day in the background. A new version is **tried first** and only used if it works. Your `img` folder and your accounts are never touched. If the window is open when an update arrives, it shows “AI Lazy Kit has been updated”: click **Switch to the new version** and whatever you were typing stays. To update right away, open **About** and click **Check for updates**, or tell your assistant “update the kit”.

If you downloaded the kit with git, use `git pull` instead.

## 8. Using the command line

Open PowerShell in `C:\ai-lazy-kit`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 setup
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 login
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 check
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 draw --count 4 "an orange cat sunbathing by the window, landscape 16:9"
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 draw --project "my-website" "a banner of a mountain lake at dawn"
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 gemini --image "C:\pics\sketch.png" "same composition, watercolor"
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 video "a Shiba Inu running on the beach at sunset"
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 transcribe "C:\recordings\weekly.m4a"
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 speakers "C:\recordings\weekly.txt" --rename "Emma" "Sophie"
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 ocr "D:\scans\contract.pdf"
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 speak --text "C:\article.txt" --speed 90
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 status
powershell -NoProfile -ExecutionPolicy Bypass -File tools/kit.ps1 doctor
```
