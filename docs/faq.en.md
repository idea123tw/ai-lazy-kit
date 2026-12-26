# FAQ

[繁體中文](常見問題.md) · [Back to the introduction](../README.en.md) · [User guide](guide.en.md) · [How it works](how-it-works.en.md)

Most problems can be solved by telling your AI assistant, in the kit’s folder, **“check this computer”**. It tests Chrome, the network and company restrictions, and tells you what to do. No administrator rights needed.

## Installing

| What you see | What to do |
|---|---|
| “Windows protected your PC” | Click **More info** → **Run anyway** |
| Your antivirus blocks `muse-cli.exe` | Just confirm. That small program is created on your PC during setup, and the kit doesn’t need it. If something else is blocked, add the folder named in the message to your antivirus’s exceptions and run setup again. Don’t turn your antivirus off |
| “Chrome not found” | Install Google Chrome first |
| A company PC refuses to run it | Ask your IT department. “Check this computer” lists exactly what they need to allow |
| After a while the window says it is no longer in use | Versions up to 1.9.3 did this when the window stayed in the background. Close it, open it again from the desktop icon and let it update |
| No desktop icon, or it does nothing | Tell your assistant “create the desktop icon again”, or double-click `AI-Lazy-Kit` (`第一次安裝` if you used the smaller zip) in the kit’s folder. Do this too after moving the kit’s folder |
| The first run is slow | It is downloading what it needs. Later runs are faster |

## Signing in

| What you see | What to do |
|---|---|
| It says the separate Chrome is still open | Close the Chrome window the kit opened, then try again |
| “Not signed in” or “sign-in expired” | Choose **⋯** → **Sign in again** on the card. Sign in in **that new window**, not your everyday Chrome, then close it |
| Muse keeps asking you to sign in | Versions before 1.7.0 did this. Update the kit. If it still happens, ask your assistant to read the sign-in log (`%USERPROFILE%\.ai-image-kit\login.log`; it holds times and events, never sign-in data) |
| An AI asks you to paste cookies or turn on remote debugging | **Don’t.** Tell it to follow AGENTS.md and use the programs in `tools` |

## Accounts and quota

| What you see | What to do |
|---|---|
| An account can’t be removed | Versions before 1.8.0 did this when an antivirus protected the folder. Update, and it leaves the list as soon as you click Remove. The leftover folder is deleted later by itself |
| Only one account is left, but it is called “Account 5” | Versions up to 1.9.0 did this when a removed account’s folder could not be deleted. Update, and it becomes Account 1 again by itself. You don’t need to sign in again |
| The kit was updated but the window still looks old | Up to 1.9.0, close the window and open it again from the desktop icon. Later versions show “AI Lazy Kit has been updated”: click **Switch to the new version** |
| A card says Duplicate | The same account is signed in twice, and it has only one allowance. Click Sign out on that card, then sign in to a different account |
| A number is from earlier because this reading failed | The last known number is kept. You don’t need to sign in again. It retries by itself, or click **Refresh** |
| Two accounts show the same percentage and reset time | They are probably the same Muse account signed in twice. See [Several accounts](guide.en.md#5-several-accounts) |

## Making things

| What you see | What to do |
|---|---|
| A card says “used up” although there is quota left | Versions before 1.9.2 did this after one refused drawing. Update the kit: the card now shows the real number and says how long the account is resting |
| Two computers show different numbers | Check that the email under the account name is the same, then press “Refresh” on both |
| Muse answers with text but no picture | Say clearly that you want a picture, or use Gemini. The quota may also be used up |
| Gemini refuses to draw | The free quota may be used up, or the description was refused (real people, brands) |
| PowerPoint won’t accept a `.webp` | Click **Convert to PNG** in the window |
| Where are the pictures from my other project? | In `img\<project name>` in the kit’s folder. “Recent images” shows them too |
| Your AI assistant doesn’t know how to draw | It isn’t open in the kit’s folder. To use the kit elsewhere, see [Using it from your other projects](guide.en.md#6-using-it-from-your-other-projects) |

Still stuck? [Open an issue](https://github.com/idea123tw/ai-lazy-kit/issues). In the window, **About** → **Copy version info** gives you the version to paste. It contains no account details.
