# Rex

**Rex** is a Python desktop voice assistant and autonomous coding agent for Windows, macOS, and Linux. It runs quietly in the background, listens locally for **“Hey Rex”**, and can perform approved desktop actions or hand software-engineering work to a persistent [OpenAI Codex SDK](https://github.com/openai/codex) workspace thread.

Examples:

> “Hey Rex, open Spotify.”

> “Hey Rex, create a FastAPI starter project in my workspace.”

> “Hey Rex, check my battery status.”

Rex is designed around two principles:

- **Fast local activation:** wake-word detection runs locally at 16 kHz with Picovoice Porcupine. A Ctrl+Space fallback means the app remains usable before a custom wake-word model is configured.
- **Deliberate automation:** desktop actions are allow-listed and destructive coding instructions require an explicit spoken confirmation before Codex receives them.

## Features

- Local, low-CPU **“Hey Rex”** wake-word detection via Picovoice Porcupine.
- First-run **Ctrl+Space fallback** when `PICOVOICE_ACCESS_KEY` or `assets/hey_rex.ppn` is not configured.
- A 1.2-second circular microphone pre-roll buffer, so a single-breath command such as “Hey Rex, open Spotify” does not lose its first word.
- OpenAI Agents SDK `VoicePipeline` for speech-to-text, tool use, and streaming text-to-speech.
- A clean system-tray indicator for Idle, Listening, Processing, and Speaking states, plus a **Quit Rex** action.
- Cross-platform app launching for Spotify, VS Code, Chrome, Terminal, Explorer/Finder, Calculator, and Notepad/TextEdit.
- Safe website opening and read-only battery/CPU status actions; no generic shell tool is exposed to the voice agent.
- Persistent Codex coding conversations per workspace, allowing follow-up requests to retain context.
- Confirmation gate for known high-risk shell, Git, database, registry, formatting, and privilege-escalation operations.
- Rotating headless logs, SQLite latency/guardrail measurements, unit tests, and a single-file PyInstaller build script.

## Architecture

```text
Microphone (16 kHz PCM)
        │
        ├── circular 1.2 s pre-roll ──┐
        │                              │
        ▼                              ▼
Porcupine “Hey Rex”              StreamedAudioInput (24 kHz PCM)
or Ctrl+Space fallback                    │
        │                                 ▼
        └── activation chime ──► OpenAI VoicePipeline
                                          │
                         ┌────────────────┼────────────────┐
                         ▼                ▼                ▼
                    OS tools       Safety validator   Codex SDK thread
                         │                │                │
                    Desktop actions   Safety hold      Workspace edits
                                          │
                                          ▼
                                 streamed TTS playback
                                 (microphone paused)
```

The VoicePipeline owns end-of-speech detection. When it starts playing Rex’s answer, microphone ingestion is paused to prevent Rex from transcribing its own voice. The app resumes local listening after the pipeline emits `turn_ended`.

## Project layout

```text
rex-assistant/
├── app.py                  # Background daemon, audio capture, wake loop, VoicePipeline, tray UI
├── config.py               # Settings, aliases, sample rates, rotating log setup
├── os_tools.py             # Approved cross-platform desktop-control tools
├── codex_tools.py          # Persistent, workspace-bound Codex SDK tool
├── safety.py               # High-risk instruction detection and confirmation messages
├── benchmark.py            # SQLite metrics and deterministic guardrail benchmark
├── build.py                # PyInstaller one-file/windowless build entry point
├── tests/
│   └── test_safety.py      # Safety and application-alias tests
├── assets/
│   └── README_ASSETS.md    # Custom Porcupine model setup
├── .env.example            # Environment-variable template
└── requirements.txt        # Runtime, test, and packaging dependencies
```

## Requirements

- Python **3.11+**
- An [OpenAI API key](https://platform.openai.com/api-keys) with access to the models selected in `.env`
- A working default microphone and speaker
- For spoken “Hey Rex” detection: a Picovoice access key and a custom `hey_rex.ppn` keyword model

Without Picovoice configuration, Rex still launches and uses **Ctrl+Space** as its activation shortcut.

> [!NOTE]
> The current Python Codex SDK package is installed as `openai-codex` and imported as `openai_codex`. Its current thread API is `Codex.thread_start(...)`; Rex uses that official Python interface to maintain workspace-specific conversations.

## Installation

Clone the repository, create a virtual environment, and install dependencies.

### Windows (PowerShell)

```powershell
git clone https://github.com/YOUR-USERNAME/rex-assistant.git
cd rex-assistant
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### macOS / Linux

```bash
git clone https://github.com/YOUR-USERNAME/rex-assistant.git
cd rex-assistant
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

Open `.env` and replace the API-key placeholder:

```dotenv
OPENAI_API_KEY=your_api_key_here
```

Never commit `.env`. It is already excluded by `.gitignore`.

## Configuration

All settings are environment variables and can be placed in `.env`.

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `OPENAI_API_KEY` | Yes, when handling a voice request or Codex task | — | Authenticates OpenAI Agents VoicePipeline and Codex SDK requests. |
| `PICOVOICE_ACCESS_KEY` | No | — | Enables local Porcupine activation when used with a keyword model. |
| `REX_WAKE_WORD_MODEL` | No | `assets/hey_rex.ppn` | Path to the platform-appropriate custom Porcupine model. |
| `REX_VOICE_MODEL` | No | `gpt-5-mini` | Model used by the Rex voice agent. |
| `REX_CODEX_MODEL` | No | SDK default | Optional model passed to the Codex SDK thread. |
| `REX_WORKSPACE_DIR` | No | Project directory | Default directory for Codex coding work. |

### Enabling “Hey Rex”

1. Create or download a **Hey Rex** custom Porcupine keyword model for your OS in [Picovoice Console](https://console.picovoice.ai/).
2. Save it as `assets/hey_rex.ppn`.
3. Add your Picovoice access key to `.env`:

   ```dotenv
   PICOVOICE_ACCESS_KEY=your_picovoice_key
   ```

4. Start Rex again. `logs/rex.log` records whether Porcupine or the Ctrl+Space fallback is active.

The model file can be proprietary, so it is intentionally not included in this repository. See [`assets/README_ASSETS.md`](assets/README_ASSETS.md) for more detail.

## Running Rex

```bash
python app.py
```

Rex runs as a background process and places an icon in the system tray. The icon color and tooltip indicate the current state:

| State | Meaning |
| --- | --- |
| Idle | Waiting for “Hey Rex” or Ctrl+Space. |
| Listening | An activated voice command is being streamed. |
| Processing | Speech has ended and Rex is handling the transcription/tool request. |
| Speaking | Rex is playing a spoken response; microphone ingestion is paused. |

Use the **Quit Rex** menu item in the tray icon to exit cleanly. If the Porcupine model is not available, press **Ctrl+Space**, say your command, and wait for Rex’s response.

## What Rex can do

### Desktop actions

Rex only exposes a small allow-list of desktop actions to its agent. It does not run arbitrary user-provided shell commands.

| Intent | Examples |
| --- | --- |
| Open an app | “Open Spotify”, “Launch VS Code”, “Open Calculator” |
| Open a site | “Open https://github.com in my browser” |
| System status | “Check my battery”, “What is my CPU usage?” |
| Lock session | “Lock my screen” |

Configured app aliases are in `config.py`. Platform behavior is intentionally explicit:

- **Windows:** URI applications use `os.startfile`; executables use `subprocess.Popen(..., shell=False)`.
- **macOS:** applications launch through `open -a`.
- **Linux:** Rex resolves executables with `shutil.which` before launching without a shell.

### Coding tasks

Use a request such as:

> “Hey Rex, create a FastAPI starter project in `C:\Projects\demo-api`.”

> “Hey Rex, investigate the failing tests in this workspace and fix them.”

Rex sends a coding request to the Codex SDK through a persistent thread associated with the selected workspace. That thread receives the workspace as its working directory and uses `workspace_write` sandboxing. Follow-up requests for the same workspace reuse the thread so they keep relevant implementation context.

Rex’s Codex developer instructions require it to inspect before editing, keep work inside the selected workspace, run focused verification when feasible, and return a concise change summary.

## Safety confirmations

Before a coding instruction is sent to Codex, `safety.py` scans it for high-risk patterns. The safety validator blocks the request until the user gives explicit verbal confirmation when it detects operations such as:

- recursive deletion: `rm -rf`, `del /s`, `Remove-Item -Recurse`, `rmdir /s`
- disk/partition operations: `format`, `mkfs`, `diskpart`, `parted`
- destructive Git operations: `git push --force`, `git reset --hard`, `git clean -fd`, discarding changes
- destructive database commands: `DROP TABLE`, `DROP DATABASE`, `TRUNCATE TABLE`
- privilege escalation or persistent system modification: `sudo`, `reg add`, `reg delete`, registry-property changes
- secure erase: `shred`, `cipher /w`

For example, if asked to reset a repository, Rex responds with a structured `SAFETY_HOLD` message. Its voice instructions require it to read the detected action aloud and ask for confirmation. Only after a clear confirmation should the agent retry the same tool call with `confirmed=True`.

This is a confirmation layer, not a replacement for code review, backups, least-privilege accounts, or repository protections.

## Observability and benchmarks

Rex writes diagnostics to:

- `logs/rex.log` — rotating file logs. Each file is capped at 2 MB and five backups are retained.
- `metrics.db` — SQLite database created automatically by the benchmark/assistant components.

The metrics store records:

- wake-word-to-audio-stream latency (`wake_to_stream`)
- speech recognition latency (`stt`)
- time to the first synthesized audio chunk (`tts_first_audio`)
- guardrail expectation/actual results and overall guardrail accuracy

Run the deterministic local guardrail benchmark without making OpenAI requests:

```bash
python benchmark.py
```

Use a separate database file if you are comparing runs:

```bash
python benchmark.py --database results/metrics.db
```

## Tests

Run the unit suite from the repository root:

```bash
python -m pytest -q
```

The test suite contains **58 cases** covering destructive and safe instruction classification, generated `SAFETY_HOLD` responses, and cross-platform alias resolution. It never launches applications, accesses microphones, calls OpenAI, or performs destructive system actions.

## Building a standalone executable

`build.py` uses PyInstaller to create a one-file, windowless binary named `RexAssistant`.

```bash
python build.py
```

The executable is written to `dist/` by PyInstaller. Build on the same operating system you intend to distribute to; PyInstaller does not cross-compile native application bundles. Keep your `.env` and, if used, `assets/hey_rex.ppn` alongside the deployed configuration rather than embedding secrets in an executable.

## Troubleshooting

### Rex starts but “Hey Rex” does not work

- Confirm both `PICOVOICE_ACCESS_KEY` and the `REX_WAKE_WORD_MODEL` path are set.
- Check that the `.ppn` model targets your current operating system and architecture.
- Inspect `logs/rex.log`; Rex automatically switches to Ctrl+Space if Porcupine cannot initialize.
- Use Ctrl+Space to verify that microphone access and the rest of the assistant are working.

### No sound or microphone input

- Check OS privacy permissions for the terminal or executable that launched Rex.
- Confirm your intended microphone and speaker are the system defaults.
- Verify that another application is not holding the device exclusively.
- Review `logs/rex.log` for a sounddevice callback or device error.

### A coding request will not run

- Check that `OPENAI_API_KEY` is set and has access to the configured models.
- Confirm the requested workspace directory exists.
- If the response begins with `SAFETY_HOLD`, explicitly confirm the risky operation before retrying.
- Review the latest rotating log file for SDK transport or authentication errors.

### The tray icon is missing

Rex still logs and can run without `pystray`, but a desktop session with a system tray is required to display the icon. Start it from a terminal first and inspect `logs/rex.log` if your desktop environment has tray limitations.

## Privacy and security notes

- Wake-word recognition runs locally through Porcupine. Before activation, the microphone is processed on-device only.
- After activation, Rex streams the voice turn to the configured OpenAI VoicePipeline, including up to 1.2 seconds of pre-roll needed to preserve a command spoken immediately after the wake phrase.
- Coding requests are sent to the configured Codex SDK service and may read/write files in the selected workspace.
- Rex intentionally has no arbitrary shell tool and desktop app names are allow-listed.
- Use a dedicated coding workspace, version control, backups, and normal review practices before allowing autonomous code edits.
- Treat `.env`, logs, metrics, and custom keyword models as local operational data; do not publish secrets or sensitive paths.

## Contributing

Contributions are welcome. Please keep behavior explicit, avoid broad shell access, add tests for new safety rules or application aliases, and run the complete test suite before opening a pull request.

## License

Add a license file before publishing if you want to grant others permission to use, modify, and distribute Rex. A common choice for small open-source tools is the MIT License, but choose a license appropriate for your intended distribution and dependencies.
