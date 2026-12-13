# ALPHA ASSISTANT

<img src="assets/alpha-assistant.png" width="450" alt="ALPHA listening, with an orange wave around the Alpha 7 Esports logo and separate microphone and speaker controls">

Press **Alt+A**, wait for **Listening**, and ask a question or give a command in English. ALPHA shows the transcript and speaks a short reply. Ask follow-up questions without pressing the shortcut again. Press **Alt+A** again to quit.

ALPHA runs on GNOME with PipeWire. It uses [OpenLive’s voice orb](https://github.com/katipally/openlive/tree/be3e6072979ba3a84eb7e57074521b5d5877f7c6), local Whisper and Piper speech models, and your [OpenCode](https://opencode.ai/docs/) connection. It starts on demand. GNOME handles the shortcuts, so ALPHA needs no login service or global keyboard listener.

| Control | What it does |
| --- | --- |
| Alt+A | Start a conversation or close ALPHA and stop its workers |
| Alt+Z or microphone button | Finish your current prompt and mute the microphone. Press again to listen for a new prompt |
| Alt+X or speaker button | Silence ALPHA’s voice. Press again to hear it. Tasks and on-screen replies continue |
| Square button | Stop the current reply or task. Changes already applied stay in effect |
| History button | Pause listening, search earlier turns, resume a conversation, or delete it |
| Drag the A7 logo or title | Move the floating panel |

For example, say “What time is it?” and press **Alt+Z** before talking to someone else. ALPHA answers the question and keeps the microphone closed until you press **Alt+Z** again. Muting during silence sends nothing.

Press **Alt+X** during a reply to silence it. Unmute before the end to hear the remaining words. New replies are text-only while voice is muted. This leaves other apps’ sound alone. Both toggles are independent, apply to the current session, and do nothing when ALPHA is closed.

## Install on Fedora Workstation

Developed on Fedora 45 with GNOME Wayland, Python 3.12 for the speech engine, Node 22, and OpenCode 2.5.1. You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 22.13 or newer with npm, and a configured [OpenCode v2](https://opencode.ai/docs/) text model. Sign in through OpenCode before you start. Web research also requires a working OpenCode search provider.

Install missing desktop packages using Fedora's package manager.

```bash
sudo dnf install git python3-gobject gtk3 webkit2gtk4.1 pipewire-utils wireplumber at-spi2-core playerctl wl-clipboard tesseract tesseract-langpack-eng nodejs npm
```

Run the following in a terminal in your GNOME session. Keep the checkout in place because the shortcuts use its absolute path.

```bash
git clone https://github.com/alizebari320/alpha-assistant.git
cd alpha-assistant
./install.sh
```

The installer sets up the Node client, a separate Python environment, local speech models, and three GNOME shortcuts. The first download needs an internet connection. Allow roughly 2 GB for the environment and cached models. It preserves unrelated shortcuts and stops if another custom shortcut already owns one of the keys. After updating an earlier checkout, run `python3 shortcuts.py` and restart ALPHA to pick up new shortcuts.

ALPHA follows your OpenCode default unless you pin a model. To pin one during the first install, use `./install.sh 'provider/model'` with an ID from `opencode models`. To pin or change it later, edit `~/.config/alpha-assistant/opencode.json` using this format and replace the example ID.

```json
{
  "$schema": "https://opencode.ai/config.json",
  "model": "provider/model"
}
```

Keep credentials in OpenCode. Each user supplies their own connection. Provider usage and charges depend on that account.

## Try it

- “Open Calculator.” Then “What is 17 percent of 460?” and “What is half of that?”
- “Open Files.” “Pause music.” “Set the volume to 35 percent.”
- “Find files with invoice in their name.” “Make a note called weekend.txt in Documents.”
- “Search the web for the latest GNOME release and show me the sources.”
- “Explain the selected text.” “Read the error on my screen.”
- “Type I’ll be there in five minutes.” “Go back.” “Click Save.”
- “Run git status in my project.” “Search my previous conversations for travel plans.”

The assistant listens again after a reply if the microphone is on. A brief pause ends a turn. It processes up to about 29 seconds of continuous speech in a single turn. The Stop button cancels an active task or reply. Use the mouse to review actions without moving focus from the target app.

## What ALPHA can access

- Speech recognition and synthesis run on the laptop. ALPHA keeps audio in memory and does not archive recordings. Model requests include the transcript and a bounded window of recent turns in the selected conversation. Common local commands can run without a model request. Web queries go to the configured search provider.
- The default file locations are `~/Projects`, `~/Documents`, and `~/Downloads`. Reading a path outside those locations prompts for permission. File writes, arbitrary shell commands, typing, keys, and clicks require an on-screen approval. A shell command runs with your normal user privileges and can reach other folders or the network. Review the exact command before allowing it.
- Screen, selection, and clipboard requests have a separate review step. Select a screen region with the desktop portal. Tesseract extracts English text locally, and you choose whether to share the text. The portal may save the screenshot in your Pictures folder. ALPHA does not automatically attach your screen, active window title, or clipboard to prompts.
- History is stored locally in `~/.local/share/alpha-assistant/history.sqlite3` with user-only permissions. Use History to resume or delete a session. Voice searches of past sessions preview matching text before sharing it with the model. Starting a new session opens a fresh context. The model receives at most 24 recent exchanges within a 20,000-character conversation budget.

## Desktop integration

Direct typing and browser shortcuts require a working `ydotool` installation and its input service. For complex text ALPHA can put the result on the clipboard for manual pasting. Clicking a button by its label depends on the target app exposing accessibility controls through AT-SPI. Browser support varies. On Wayland the compositor decides window placement and stacking. Screen reading uses OCR, so it works best with clear, visible text.

If the shortcut appears unresponsive, check **Settings → Keyboard → View and Customize Shortcuts → Custom Shortcuts**. Run these from the project folder to inspect the session or start with the microphone muted.

```bash
python3 alpha.py status
python3 alpha.py start-muted
```

To stop ALPHA and remove its shortcuts, run the following. Local history and downloaded models remain on disk.

```bash
python3 alpha.py stop
python3 shortcuts.py --remove
```

## Development

`alpha.py` owns the per-user control socket. `window.py` runs the GTK shell. `speech.py` handles PipeWire and local speech. `engine.py` asks for a structured action using `bridge.mjs` and the [OpenCode client](https://opencode.ai/docs/build/client/). `desktop.py` implements the actions and review prompts. `history.py` uses SQLite FTS5 to rank matching turns.

Run the first test in any environment with the system dependencies. The other two require a GNOME session. The session test also needs FFmpeg and the installed speech models. It substitutes synthetic input and output devices and uses a temporary history database.

```bash
python3 -m unittest -v test_actions
python3 test_window.py
python3 test_session.py
```

## Credits and license

The [original Alpha 7 Esports logo](assets/alpha7-esports.png) is the source for the [glowing panel and window icon](assets/alpha7-icon.png). The logo belongs to its respective owner and is separate from the software license.

ALPHA is distributed under [Apache-2.0](LICENSE). The orb source and English transcript filters come from [OpenLive](https://github.com/katipally/openlive) by Yashwanth Reddy Katipally, including the [Orb](https://github.com/LerSent001/orb) shader adaptation. See [NOTICE](NOTICE) and [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES). `waveOrb.js` is the browser-ready version of `waveOrb.ts` with TypeScript annotations and module exports stripped.

The installer downloads [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [WebRTC VAD](https://github.com/daanzu/py-webrtcvad-wheels), [Piper](https://github.com/OHF-Voice/piper1-gpl), the [Whisper small model](https://huggingface.co/Systran/faster-whisper-small), and the [LJ Speech English voice](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/ljspeech/medium/MODEL_CARD). These packages and models retain their separate licenses.
