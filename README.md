# ALPHA ASSISTANT

<img src="assets/alpha-assistant.png" width="306" alt="ALPHA listening, with a metallic A7 logo and microphone and speaker shortcuts">

Press **Alt+A**, wait for **Listening**, then ask a question. ALPHA shows a live transcript and submits it after a pause. Say **Alpha** during a spoken reply to interrupt it. Click the A7 logo for the full desktop app. **Esc** collapses it and **Alt+A** quits the entire assistant.

<img src="assets/alpha-answer.png" width="403" alt="The floating panel during a study session with separate You and ALPHA sections">

<img src="assets/alpha-chat.png" width="900" alt="ALPHA Assistant desktop app with a University conversation and project, voice, memory, skill and task controls">

ALPHA runs on GNOME with PipeWire. It uses [OpenLive’s voice orb](https://github.com/katipally/openlive/tree/be3e6072979ba3a84eb7e57074521b5d5877f7c6), local Whisper and Piper speech models, and your [OpenCode](https://opencode.ai/docs/) connection. It starts on demand. GNOME handles the shortcuts, so ALPHA needs no login service or global keyboard listener.

| Control | What it does |
| --- | --- |
| Alt+A | Start a conversation or close ALPHA and stop its workers |
| Alt+Z or microphone button | Finish your current prompt and mute the microphone. Press again to listen for a new prompt |
| Alt+X or speaker button | Silence ALPHA’s voice. Press again to hear it. Tasks and on-screen replies continue |
| Alt+Shift+Space | Open chat and focus the text box. GNOME keeps Alt+Space for the window menu |
| Alt+S | Start a reviewed screen analysis |
| Alt+D | Dictate the next utterance into the focused application after review |
| Alt+H | Search, resume or delete conversations in the current project |
| Alt+M | Manage project and shared memories |
| Alt+T | Review, track and cancel simultaneous tasks |
| Alt+Q | Cancel the current review, speech or task, or dismiss an idle result |
| Click or drag A7 | Open or collapse the app, or move the panel for this session |
| Ctrl+N in the app | Start a new conversation in the current project |

For example, say “What time is it?” and press **Alt+Z** before talking to someone else. ALPHA answers the question and keeps the microphone closed until you press **Alt+Z** again. Muting during silence sends nothing.

Press **Alt+X** during a reply to silence it. Unmute before the end to hear the remaining words. New replies are text-only while voice is muted. This leaves other apps’ sound alone. Both toggles are independent, apply to the current session, and do nothing when ALPHA is closed.

## Install on Fedora Workstation

Developed on Fedora 45 with GNOME Wayland, Python 3.12 for the speech engine, Node 22, and OpenCode 2.5.1. You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 22.13 or newer with npm, and a configured [OpenCode v2](https://opencode.ai/docs/) text model. Sign in through OpenCode before you start. Web research also requires a working OpenCode search provider.

Install missing desktop packages using Fedora's package manager.

```bash
sudo dnf install git curl python3-gobject python3-cairo gtk3 webkit2gtk4.1 pipewire-utils wireplumber at-spi2-core playerctl wl-clipboard tesseract tesseract-langpack-eng nodejs npm libreoffice-writer libreoffice-calc libreoffice-impress poppler-utils
```

Run the following in a terminal in your GNOME session. Keep the checkout in place because the shortcuts use its absolute path.

```bash
git clone https://github.com/alizebari320/alpha-assistant.git
cd alpha-assistant
./install.sh
```

The installer sets up the Node client, a separate Python environment, Whisper small, the LJ voice, an application launcher and ten GNOME shortcuts. Allow roughly 2 GB for the base speech environment and models. The installer checks for conflicting custom shortcuts. After updating an earlier checkout, run `python3 shortcuts.py` and restart ALPHA.

### Additional local voices and languages

```bash
./install-voices.sh
./install-languages.sh ckb
./install-languages.sh kmr
```

`install-voices.sh` downloads Amy, Ryan, Alan and Kareem. Pass one or more names to install a subset. English has two female and two male voices. Arabic text uses Kareem. Choose **Badini Kurdish** or **Sorani Kurdish** explicitly in Voice for Kurdish recognition and speech in Arabic script. Automatic language detection uses stock Whisper, which has no dedicated Kurdish token. Badini uses a Badini recognizer with a Northern Kurdish synthesis model. These models have different training data and errors are possible, particularly for short utterances and names.

The Kurdish installer uses a separate CPU PyTorch environment. Allow additional disk space for its dependencies and approximately 370 MB for Sorani (`ckb`) or 2.54 GB for Badini (`kmr`). Retry the command to resume a partial download. Some packs are licensed for noncommercial use. See the model credits below.

ALPHA follows your OpenCode default unless you pin a model. To pin one during the first install, use `./install.sh 'provider/model'` with an ID from `opencode models`. To pin or change it later, edit `~/.config/alpha-assistant/opencode.json` using this format and replace the example ID.

```json
{
  "$schema": "https://opencode.ai/config.json",
  "model": "provider/model"
}
```

Keep credentials in OpenCode. Each user supplies their own connection. Provider usage and charges depend on that account. Settings can override the main model or choose a faster one for short prompts. With `xingchi/gpt-6.3-astra` configured, the fast default is `xingchi/gpt-6.1-sol#low`. Complex requests, skill calls and follow-up reasoning use the main model. A failed fast request falls back to the main model. A catalog listing alone does not guarantee account access.

## Make ALPHA yours

- **Appearance** controls panel position, metallic or original logo, wave motion, accent, surface and text size. Choose which controls, keyboard hints, prompts, replies and progress lines appear. Action reviews stay visible. The session starts with a compact top-center panel.
- **Voice** sets language, voice, speed, pause length, live partials, interruption and startup mute choices. The mic can accept another prompt while a task runs. With “Say Alpha” enabled and the mic on, ALPHA listens locally for the name during playback. Headphones can help when speaker audio reaches the mic.
- **Settings** offers Professional (default), Friendly, Confident, Direct, Adaptive and Custom styles. Save personal instructions here. Set one to four concurrent workers, with two by default. Extra tasks queue. Stopping a task does not reverse actions already applied or guarantee cancellation at a remote provider.
- **Projects** are selected or created with the project menu at the top of the app. Say “Remember that my database exam is on Friday.” Edit, share or remove notes in Memory. Existing chats keep their own content until deleted. History and relevant conversation recall use the selected project.
- **Skills** stores reusable instructions. Try “Teach a skill called review: Quiz me one question at a time”, then type `@review database indexes`. ALPHA can also find `*/SKILL.md` in `~/.agents/skills` and `~/.config/opencode/skills`. It asks before sharing OpenCode skill text with a model. Skill instructions use ALPHA’s available actions and approvals.

## Try it

- “Open Calculator.” Then “What is 17 percent of 460?” and “What is half of that?”
- “Open Files.” “Pause music.” “Set the volume to 35 percent.”
- “Find files with invoice in their name.” “Make a note called weekend.txt in Documents.”
- “Search the web for the latest GNOME release and show me the sources.”
- “Explain the selected text.” “Read the error on my screen.”
- “Type I’ll be there in five minutes.” “Go back.” “Click Save.”
- “Git status in alpha-assistant.” “Search my previous conversations for travel plans.”
- “Draft an email: Can we meet tomorrow?” “Search Gmail for my timetable.”
- “Create a Word document called ~/Documents/revision.docx with a study checklist.”
- “Point to the Save button.” “Ping Downloads.” “Put a box around Export.”

ALPHA processes up to about 29 seconds of continuous speech per turn. For keyboard or mouse actions, focus the target app and use the floating review controls. The Tasks page also shows pending approvals. Chat supports Enter to send and Shift+Enter for a new line.

## What ALPHA can access

- Speech recognition and synthesis run on the laptop. ALPHA keeps audio in memory and does not archive recordings. Model requests include the transcript and a bounded window of recent turns in the selected conversation. Common local commands can run without a model request. Web queries go to the configured search provider.
- The default file locations are `~/Projects`, `~/Documents`, and `~/Downloads`. Reading a path outside those locations prompts for permission. File writes, arbitrary shell commands, typing, keys, and clicks require an on-screen approval. A shell command runs with your normal user privileges and can reach other folders or the network. Review the exact command before allowing it.
- Screen access defaults to **On request**. **Ask during tasks** lets the model request screen access for a step. The portal prompts for a screenshot and may save it in Pictures. Tesseract reads text locally and shows it for review before sharing. English is the base OCR language. Installed `ara` and `kmr` Tesseract data can supplement it. Sorani uses Arabic OCR as an approximation. Clipboard and selection sharing also require review.
- **Live window** is opt-in. It samples exposed text labels from the focused application every two seconds while ALPHA is active. Up to 4,500 characters can accompany each model request in this mode. It depends on application accessibility support. Screen markers appear only after a pointing request and use a unique label or an approved full-desktop screenshot. OCR and accessibility labels do not describe arbitrary visual content.
- Local settings live in `~/.config/alpha-assistant/preferences.json`. History, notes and skills live in `~/.local/share/alpha-assistant/history.sqlite3`. A request may include up to 24 recent exchanges within 20,000 characters, up to 12 ranked memories and up to three relevant prior exchanges from the project. Disable saved memories and conversation recall individually in Memory. Deleting a conversation removes it from the local history database.

## Desktop integration

Direct typing and browser shortcuts require a working `ydotool` installation and its input service. For complex text ALPHA can put the result on the clipboard for manual pasting. Clicking by label depends on AT-SPI support. ALPHA prefers XWayland for precise placement. Native Wayland leaves placement and stacking to the compositor.

Integrations use the default browser, Firefox or Chrome if installed. GitHub, Instagram, Gmail and Calendar support web searches. Email, Calendar, WhatsApp and Telegram open drafts for review. Your browser session handles sign-in and sending. Local Git supports status, log and diff summaries. Small Office documents use LibreOffice and Poppler for text extraction and basic PDF, DOCX, XLSX and PPTX creation. Document exports use new filenames and preserve existing files. Flatpak installation requires a user Flathub remote and an approved app ID. Multi-step computer actions run one reviewed step at a time, up to six per turn.

Choose image and video models in Integrations. Try “Generate an image of a mountain observatory”. The image path can also use a locally installed `create-image` command. Media requests show the prompt and provider before generation and save results in Downloads. The provider must support the requested media type.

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

`alpha.py` owns the per-user socket. `window.py`, `workspace.py` and `settings.py` run the GTK shell. `tasks.py` manages cancellable workers. `speech.py` handles PipeWire and local speech. `engine.py` asks for a structured action using `bridge.mjs` and the [OpenCode client](https://opencode.ai/docs/build/client/). `desktop.py`, `screen.py` and `integrations.py` implement actions. `history.py` uses SQLite FTS5 to rank matching turns.

The window and session tests require a GNOME session. The audio tests need FFmpeg and the installed base speech models. They use synthetic audio devices and temporary data.

```bash
python3 -m unittest -v test_actions
python3 test_window.py
python3 test_session.py
python3 test_speech.py
```

## Credits and license

The [original Alpha 7 Esports logo](assets/alpha7-esports.png) is the source for the [metallic icon](assets/alpha7-metal.png) and [original glow](assets/alpha7-icon.png). The logo belongs to its respective owner and is separate from the software license.

ALPHA is distributed under [Apache-2.0](LICENSE). The orb source and English transcript filters come from [OpenLive](https://github.com/katipally/openlive) by Yashwanth Reddy Katipally, including the [Orb](https://github.com/LerSent001/orb) shader adaptation. See [NOTICE](NOTICE) and [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES). `waveOrb.js` is the browser-ready version of `waveOrb.ts` with TypeScript annotations and module exports stripped.

The installer downloads [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [WebRTC VAD](https://github.com/daanzu/py-webrtcvad-wheels), [Piper](https://github.com/OHF-Voice/piper1-gpl), the [Whisper small model](https://huggingface.co/Systran/faster-whisper-small), and the [LJ Speech English voice](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/ljspeech/medium/MODEL_CARD). These packages and models retain their separate licenses.

Optional downloads include [Piper voices](https://huggingface.co/rhasspy/piper-voices), [computeram’s Badini recognizer](https://huggingface.co/computeram/badini-w2v-bert-normalized) (MIT), [Meta MMS Northern Kurdish via OpenVoiceOS](https://huggingface.co/OpenVoiceOS-Model-Exports/vits-kmr_arab-mms-graphemes), [Vekol Sorani STT](https://huggingface.co/RevgeAI/vekol-stt-ckb-base) and [Vekol Sorani TTS](https://huggingface.co/RevgeAI/vekol-tts-ckb-edge). The MMS and Vekol packs are CC BY-NC 4.0. Model weights are downloaded locally and excluded from this repository.
