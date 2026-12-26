# Privacy and code signing

[繁體中文](隱私和簽章.md) · [Back to the introduction](../README.en.md)

## Code signing policy

**Status: not signed yet.** `AI-Lazy-Kit.exe` has no digital signature at the moment, so Windows may show “Windows protected your PC”. We plan to apply for the free certificate that SignPath Foundation offers to open-source projects. This page will be updated if it is granted.

If the application is approved, this statement will apply: *Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).* **It does not apply yet.**

- **What would be signed**: only `AI-Lazy-Kit.exe`, which is built from this repository. Python, uv and the other bundled tools come unchanged from their own projects.
- **How it is built**: GitHub Actions builds the release from the tagged source ([build script](https://github.com/idea123tw/ai-lazy-kit/blob/main/tools/windows/build.ps1), [workflow](https://github.com/idea123tw/ai-lazy-kit/blob/main/.github/workflows/windows.yml)) and opens it on a clean Windows before publishing. Nobody uploads files by hand.
- **Team**: author, reviewer and approver is [idea123tw](https://github.com/idea123tw).
- **Reporting a problem with a release**: [open an issue](https://github.com/idea123tw/ai-lazy-kit/issues).

## Privacy policy

The kit has no server of its own, and it sends no usage statistics to its author.

- **When you ask for something**, your description, recording, document or reference image is sent to the service that does the work, under **your own account**: Muse (muse.ai, Meta) or Google (Gemini, NotebookLM). Their privacy policies apply.
- **To show what is left and which account is signed in**, the kit reads your usage and email address from those services. They stay on your computer.
- **Once a day** it looks for new versions on GitHub and PyPI, and downloads them if there are any. To turn this off, set the environment variable `AI_KIT_NO_AUTO_UPDATE` to `1`.
- **Downloads**: packages the kit needs come from PyPI, uv from GitHub or astral.sh.

## What it puts on your computer

| Where | What |
|---|---|
| The kit’s folder | The program and your results (`img`) |
| Desktop | One icon |
| `%USERPROFILE%\.ai-chrome*` | The separate Chrome profiles that hold your sign-ins |
| `%USERPROFILE%\.ai-image-kit` | Settings, usage numbers and logs |
| `%LOCALAPPDATA%\uv` | Package cache |

It needs no administrator rights and does not change Windows settings. To remove it, remove your accounts in the window, then delete the folder and the desktop icon. You can delete the other folders above too.
