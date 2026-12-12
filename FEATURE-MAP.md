# FEATURE-MAP — Satin

Measured map of every feature, how to reach it, and the identifiers an
agent needs to reproduce a report. All values were taken from the current
code on 2026-12-12 (version `1.1.0`, `main/version.py: __version__` and
`config/config.json: version`). Anything not measured is marked
**unverified**.

Satin is an offline 3D avatar desktop companion: rule-based dialogue (no
LLM, no network, no account), TTS speech, and a persistent relationship
(affinity, remembered profile facts). Code lives in `main/` (89 Python
modules); the single entry point is `satin_launcher.py` at the repo root.

## 1. Feature list

### 1.1 Entry points — `satin_launcher.py` (`main()` / argparse)

| Mode | How to reach it | Identifier | Notes |
|---|---|---|---|
| 3D avatar GUI | `python satin_launcher.py` (no flags) | `satin_launcher.py: main()` | Needs full install (PyQt5, OpenGL, TTS, …) |
| CLI chat | `python satin_launcher.py --chat` | `--chat` → `main/persona_cli.py` | Python stdlib only; works with no install |
| Web dashboard | `python satin_launcher.py --dashboard` | `--dashboard` → `main/dashboard.py` | Needs Flask; host `--host` (default `127.0.0.1`), port `--port` |
| Management CLI | `python satin_launcher.py --manage [args…]` | `--manage` → `main/manage_satin.py` | Subcommands in §1.4 |
| Config validation only | `python satin_launcher.py --validate` | `--validate` | Exit code 1 on validation error |
| Avatar file picker only | `python satin_launcher.py --avatar-loader` | `--avatar-loader` → `main/avatar_loader.py` | `.vrm` / `.fbx` / `.glb` / `.gltf` |
| Version | `python satin_launcher.py --version` | `--version` | Prints `1.1.0` |
| Chat options | `--lang ja`, `--no-greet`, `--no-mood` with `--chat` | argparse flags | `--no-dep-check` skips the dependency check in any mode |

### 1.2 CLI chat commands — `main/persona_cli.py`

Typed at the `You:` prompt in `--chat` mode (also previewable via
`--manage persona respond`).

| Command | Effect | Identifier |
|---|---|---|
| `/help` | List all commands | `persona_cli.py` (`/help` branch) |
| `/name` | Show her name | `/name` branch |
| `/callme <name>` | Set what she calls you | `/callme` branch |
| `/birthday MM-DD` | Set your birthday | `/birthday` branch |
| `/like <thing>` / `/forget <thing>` | Remember / forget an interest | `/like`, `/forget` branches |
| `/forget-fact <text>` | Forget one remembered fact | `/forget-fact` branch |
| `/gift <item>` | Give a present (raises affinity) | `/gift` branch |
| `/whoami` | Show what she remembers about you | `/whoami` branch |
| `/history` | Conversation history | `/history` branch |
| `/search <keyword>` | Search conversation history | shown in the `/help` line |
| `/export-log [path]` | Export history as CSV | shown in the `/help` line |
| `/clear-log` (alias `/clearlog`) | Erase all history | `_CLEAR_LOG_COMMANDS` |
| `/mood` | Show affinity and today's mood | `/mood` branch |
| `/reset-mood` (alias `/resetmood`) | Reset affinity to neutral | `_MOOD_RESET_COMMANDS` |
| `/recap` | Today's summary | `/recap` branch |
| `/feeling` (alias `/checkin`) | Her current feeling | `/feeling` branch |
| `/stats` | Statistics | `/stats` branch |
| `/forget-me` (alias `/forgetme`) | Erase everything she remembers | `_FORGET_ME_COMMANDS` |
| `/quit` (aliases `/exit`, `/q`) | End the chat | `_QUIT_COMMANDS` |
| (any other text) | Rule-based reply | `Persona.respond()` in `main/persona.py` |

### 1.3 Persona, mood, memory

| Feature | Identifier | Notes |
|---|---|---|
| Dialogue lines (talk / rest / time-of-day greetings) | `config/persona.json`, class `Persona` in `main/persona.py` (`talk()`, `rest()`, `greeting()`, `respond()`) | Per-language blocks; fallback: requested lang → `default_lang` → `en`; never repeats the previous line |
| Affinity (好感度) | `main/mood.py` | Range and caps in §3; tiers at 0 / 20 / 40 / 60 / 80 (`distant` … `close`) |
| Daily mood | `main/daily_mood.py`, `config/mood.json`, `config/mood_config.json`, `config/mood_history.jsonl` | Modifies affinity gain (e.g. +20% when cheerful) |
| User profile (name, birthday, interests, facts) | `main/user_profile.py`, `main/profile_questions.py` | Stored locally only |
| Special-day greetings | `main/special_days.py` | Birthday etc. |
| Conversation log | `main/conversation_log.py` | Local file; exportable as CSV/JSON via chat and manage commands |
| Break reminder / wellbeing | `main/break_reminder.py`, `main/user_wellbeing.py` | — |

### 1.4 Management CLI — `main/manage_satin.py`

Reached via `python satin_launcher.py --manage <command> …`
(argparse subparsers, verified in `build_parser`):

| Command | Subcommands |
|---|---|
| `validate` | — (config validation) |
| `mood` | `show`, `reset`, `export` (JSON out), `import` (JSON in) |
| `log` | `show` (last N), `clear`, `export` (JSON), `csv`, `search` (keyword) |
| `backup` | `list`, `restore` (from a sync backup zip) |
| `persona` | `show`, `respond` (preview a reply to given input) |
| `summary` | — (activity summary) |
| `data` | `purge` (delete all personal data; `--yes`, `--dry-run`), `export` (all personal data to one zip, restorable via `backup restore`) |

### 1.5 Web dashboard — `main/dashboard.py` (Flask)

Start: `python satin_launcher.py --dashboard`. Routes (all `@app.route`
in `main/dashboard.py`):

| Route | Purpose |
|---|---|
| `/` | Dashboard home |
| `/logs` | Log view |
| `/backups` | Backup list |
| `/download/<fname>` | Download a backup file |
| `/sync` (GET/POST) | Sync endpoint |
| `/conversation` | Conversation view |
| `/conversation/download`, `/conversation/download/csv` | History export |
| `/conversation/search` | History search |
| `/mood` | Affinity view |
| `/mood/reset` (POST) | Reset affinity |
| `/mood/history`, `/mood/history/csv` | Affinity history and its CSV |
| `/stats` | Statistics |
| `/summary` | Daily summary |
| `/healthz` | Health check |

### 1.6 Avatar / 3D / voice / camera

| Feature | Identifier |
|---|---|
| Load external avatar (`.vrm` / `.fbx` / `.glb` / `.gltf`) | `main/avatar_loader.py` |
| 3D viewers | `main/avatar_3d_viewer.py`, `main/avatar_3d_gltf_viewer.py`, `main/gl_widget_base.py` |
| Autonomous avatar behaviour | `main/autonomous_behavior.py`, `main/autonomous_gltf_avatar.py`, `main/avatar_3d_autonomous.py`, `main/avatar_3d_autonomous_or_camera.py`, `main/avatar_3d_autonomous_tts.py`, `main/avatar_3d_mic_tts_modes.py`, `main/avatar_3d_sync.py` |
| Avatar store / metadata | `main/avatar_model_store.py`, `main/avatar_metadata_extractor.py`, `main/gltf_utils.py` |
| Avatar event log / alert / report / timeline | `main/avatar_event_logger.py`, `main/avatar_event_alert.py`, `main/avatar_event_report.py`, `main/avatar_event_timeline_viewer.py`, `main/avatar_event_log_rotate.py` |
| Camera tracking | `main/camera_thread.py`, `main/camera_tracking_sample.py` (needs `cv2` / `mediapipe`) |
| Text-to-speech | `main/tts_thread.py`, `main/tts_with_virtual_audio.py`, `main/tts_manager_batch.py` (needs `pyttsx3` etc.) |

### 1.7 Configuration, plugins, infrastructure

| Feature | Identifier |
|---|---|
| Layered config, schema, validation, versioning | `main/config_manager.py`, `main/config_manager_enhanced.py`, `main/config_schema.py`, `main/config_validator.py`, `main/config_version_manager.py`, `main/schema_validators.py`, helpers in `main/config/` (`env.py`, `plugins.py`, `schema.py`, `utils.py`) |
| Live config file | `config/config.json` (top-level keys: `version`, `settings`, `plugins`) |
| Plugins | `main/plugin_manager.py`, `main/plugin_base.py`, sample at `plugins/sample_plugin.py`, plugin configs under `config/plugins/` |
| Backups (manager / scheduler / CLI) | `main/backup_manager.py`, `main/backup_scheduler.py`, `main/backup_cli.py`, `main/sync_to_cloud.py` |
| i18n | `main/i18n.py` (class `I18N`, `t()`), 14 UI locale files in `main/` (`ar bn de en es fr hi id ja ko pt ru ur zh`), plus `locales/en.json` / `locales/ja.json`; language from `SATIN_LANG` env or detection; unknown languages fall back to `en` |
| Scheduler / cache / resilience | `main/task_scheduler.py`, `main/cache_manager.py`, `main/circuit_breaker_cache.py`, `main/retry_strategies.py`, `main/advanced_rate_limiting.py`, `main/advanced_error_handling.py`, `main/error_handling.py` |
| Performance / observability | `main/performance_monitor.py`, `main/performance_profiling.py`, `main/observability.py`, `main/logging_manager.py`, `main/code_quality_metrics.py` |
| Lifecycle | `main/single_instance.py`, `main/graceful_shutdown.py`, `main/first_run.py`, `main/dependency_injection.py`, `main/dependency_manifest.py`, `main/optional_deps.py` |
| Daily summary | `main/daily_summary.py` |
| Examples | `examples/` (`error_handling_demo.py`, `i18n_example.py`, `optimization_demo.py`, `plugin_demo.py`, `scheduler_demo.py`) |
| Full specification | `SPECIFICATION.md`; contributor/agent notes in `AGENT_WORKORDERS.md` |

## 2. Core flow — first success

**CLI chat (measured)** — measured on 2026-12-12 in a throwaway copy of
the repo with the project venv, piped input `こんにちは` → `/mood` →
`/quit`:

| # | Action | Identifier | Result |
|---|---|---|---|
| 1 | Run `python satin_launcher.py --chat` | `--chat` | Greeting lines print (plus a notice listing uninstalled optional packages) |
| 2 | Type a message and press Enter (e.g. `こんにちは`) | `Persona.respond()` | She replies — **first success** (2 user actions including launch) |
| 3 | Type `/mood` | `/mood` branch | Affinity, conversation count and today's mood print |
| 4 | Type `/quit` | `_QUIT_COMMANDS` | Farewell line, clean exit |

**3D GUI flow**: launch `python satin_launcher.py` → avatar window.
Operation count **unverified** (needs a real desktop with display, PyQt5
and OpenGL; not measurable in this environment).
**Dashboard flow**: `--dashboard` → open `http://127.0.0.1:5003/` —
**unverified** in this environment (not started during mapping).

## 3. Limits and constants (measured from code)

| Item | Value | Source |
|---|---|---|
| Version | `1.1.0` | `main/version.py: __version__`; `config/config.json: version` |
| Affinity range | 0.0 – 100.0, starts at 50.0 | `main/mood.py: AFFINITY_MIN / AFFINITY_MAX / AFFINITY_START` |
| Affinity change per message | at most ±10.0 | `main/mood.py: _MAX_DELTA_PER_MESSAGE` |
| Affinity gain from conversation per day | at most 30.0 | `main/mood.py: _MAX_DAILY_CONVERSATION_GAIN` |
| Daily login bonus | at most 5.0 | `main/mood.py: _DAILY_LOGIN_MAX_BONUS` |
| Affinity tiers | thresholds 0 / 20 / 40 / 60 / 80 | `main/mood.py` tier table |
| Dashboard port | default `5003`, override with env `SATIN_DASHBOARD_PORT` or `--port` | `main/dashboard.py: DEFAULT_DASHBOARD_PORT`, `satin_launcher.py` |
| Dashboard host | default `127.0.0.1` | `satin_launcher.py: --host` |
| UI languages | 14 locale files in `main/` | `main/i18n.py: _discover_supported_langs()` over `main/*.json` |
| Python modules in `main/` | 89 | file listing, 2026-12-12 |
| Test suite size | 115 test files; 3047 passed / 1 skipped | §4 |

## 4. How to verify this map

- Full test suite: `~/workspace/tmp-work/satin-venv/bin/python -m pytest tests/ -q`
  from the repo root — measured 2026-12-12, before and after adding this
  file: **3047 passed, 1 skipped** (no change).
- Config check without launching: `python satin_launcher.py --validate`
  (exit 1 on error).
- First-success smoke: `printf 'こんにちは\n/mood\n/quit\n' | python satin_launcher.py --chat`
  in a copy of the repo (chat persists mood/log under `config/`, so do
  not run it in a pristine checkout you want to keep clean).
- Re-check identifiers: `grep -n "add_argument" satin_launcher.py`,
  `grep -n "@app.route" main/dashboard.py`,
  `grep -n "add_parser" main/manage_satin.py`,
  `grep -n "_COMMANDS" main/persona_cli.py`.
- Re-check constants: `grep -n "AFFINITY_\|_MAX_" main/mood.py`,
  `grep -n "DEFAULT_DASHBOARD_PORT" main/dashboard.py`.
