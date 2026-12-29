# Hecos Canonical Icon Map

Single source of truth for semantic icons across **Hecos Web UI** (FontAwesome 6) and **Hecos Tray Dashboard** (Unicode/emoji).

> **Rule**: Reserved icons **must not** be reused for unrelated concepts (e.g. `⚡` / `fa-bolt` is strictly for Global Presets, `🎭` / `fa-masks-theater` is strictly for Soul / Persona).

| Concept / Subsystem | Web UI (FontAwesome) | Tray / Plain Text Emoji | Status / Notes |
|---------------------|----------------------|-------------------------|----------------|
| **Global Presets** | `fas fa-bolt` | `⚡` | **RESERVED** — never use for Ollama, shells, or generic tools |
| **Soul / Persona** | `fas fa-masks-theater` | `🎭` | **RESERVED** — strictly for AI identity/persona files |
| **AI Brain / Directives / Prompt** | `fas fa-brain` | `🧠` | Directives, agent reasoning, `AI__prompt` |
| **Ollama / Local LLM Backend** | `fas fa-microchip` | `🦙` | Model runtime & GPU/VRAM backend (do **not** use `⚡`) |
| **Voice / TTS (Speaking)** | `fas fa-volume-up` | `🔊` | Speaker output & TTS engines (do **not** use `🎙` / `🎤`) |
| **Mic / STT (Listening)** | `fas fa-microphone` | `🎤` | Microphone input, PTT, Whisper STT |
| **Image Generation / SwarmUI** | `fas fa-image` / `fas fa-images` | `🖼` | SwarmUI & image gallery |
| **Flows / Logic Branching** | `fas fa-diagram-project` / `fas fa-code-branch` | `🔀` | Flows canvas & `Logic & Blocks` |
| **External Notifications** | `fas fa-paper-plane` | `✉` | Companion `notifications_ext` (Mail/Telegram/WhatsApp) |
| **Proactive Companion / Messages** | `hecos-brand-glyph` | `◉` | Official Hecos Companion glyph (Hub, topbar pill, chat bubbles, toolbar toggle) |
| **Direct Commands (HDCS)** | `fas fa-terminal` | `⌨` | Slash commands, palette, tester (do **not** use `fa-bolt` / `⚡`) |
| **Recent Commands / History** | `fas fa-clock-rotate-left` | `↺` | HDCS recent history |
| **Reminders / Calendar Alarms** | `fas fa-bell` | `🔔` | Time-based reminders (distinct from Proactive Companion) |
| **Contacts / Address Book** | `fas fa-address-book` | `📒` | HPM Contacts bridge |
| **Templates** | `fas fa-file-alt` | `📄` | HPM Templates library |
| **Settings / Config** | `fas fa-sliders` / `fas fa-cog` | `⚙` | Settings & tuning panels |
| **Web UI / Server** | `fas fa-desktop` | `🖥` | Embedded Flask Web UI |
| **Browser Automation (CDP)** | `fas fa-globe` | `🌐` | Playwright / AI-Ready Chrome |
| **Remote Access / Mobile** | `fas fa-mobile-screen` | `📱` | LAN/WAN QR access |
| **Live Logs** | `fas fa-scroll` / `fas fa-file-lines` | `📋` | Log viewers |
| **Processes / Subsystems** | `fas fa-list-check` | `🛠` | Process Manager |
| **Install / HPM Packages** | `fas fa-box-open` | `📦` | Store, packages, installer |
| **Security / Guards / ICE** | `fas fa-shield-halved` | `🛡` | Auth, quiet hours, privacy locks |
| **Status (Tab)** | `fas fa-circle-dot` | `◉` | Live status indicator |
| **Guide & Help** | `fas fa-book-open` | `📖` | Official docs & quick reference |
| **About** | `fas fa-circle-info` | `ℹ` | Version & project info |

## Known Legacy Exceptions in Web UI
`chat_global_presets.html` uses `fa-microphone-lines` on the `VOICE & TTS` header, and a few older templates (`config_backend.html`, `config_utils.html`, `config_panel.html`) reuse `fa-bolt` for non-preset buttons. Prefer the canonical icons above in all new and refactored UI.
