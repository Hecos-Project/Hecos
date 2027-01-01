# Hecos Canonical Icon Map

Single source of truth for semantic icons & colors across **Hecos Web UI** (FontAwesome 6) and **Hecos Tray Dashboard**.

> **Machine-Readable Single Source of Truth**:
> - Data: `hecos/config/icon_map.json`
> - Python helper: `hecos/core/ui_icons.py` (`load_icon_map`, `emoji_to_fa`, `fa_color`, `format_icon_html`)
> - JS helper: `hecos/modules/web_ui/static/js/hecos_icon_map.js` (`window.HecosIconMap`)
>
> **Rule**: Reserved icons **must not** be reused for unrelated concepts (e.g. `⚡` / `fa-bolt` is strictly for Global Presets, `🎭` / `fa-masks-theater` is strictly for Soul / Persona).

| Concept / Subsystem | Web UI (FontAwesome 6) | Canonical Color | Tray / Plain Text | Status / Notes |
|---------------------|------------------------|-----------------|-------------------|----------------|
| **Global Presets** | `fas fa-bolt` | `var(--accent)` / `#fbbf24` | `⚡` | **RESERVED** — never use for Ollama, shells, Direct Commands, or generic tools |
| **Soul / Persona** | `fas fa-masks-theater` | `#c084fc` | `🎭` | **RESERVED** — strictly for AI identity/persona files |
| **Proactive Companion / Messages** | `hecos-brand-glyph` | `currentColor` | `◉` | Official Hecos Companion glyph (Hub, topbar pill, chat bubbles, toolbar toggle, chat history rows) |
| **Direct Commands (HDCS)** | `fas fa-terminal` | `#00f3ff` | `⌨` | Slash commands, palette, tester, `/help` (do **not** use `fa-bolt` / `⚡`) |
| **Recent Commands / History** | `fas fa-clock-rotate-left` | `#fbbf24` | `↺` | HDCS recent history |
| **Reminders / Calendar Alarms** | `fas fa-bell` | `#fbbf24` | `🔔` | Time-based reminders (distinct from Proactive Companion) |
| **AI Brain / Directives / Prompt** | `fas fa-brain` | `#a78bfa` | `🧠` | Directives, agent reasoning, `AI__prompt` |
| **Ollama / Local LLM Backend** | `fas fa-microchip` | `#38bdf8` | `🦙` | Model runtime & GPU/VRAM backend (do **not** use `⚡`) |
| **Voice / TTS (Speaking)** | `fas fa-volume-up` | `#34d399` | `🔊` | Speaker output & TTS engines |
| **Mic / STT (Listening)** | `fas fa-microphone` | `#34d399` | `🎤` | Microphone input, PTT, Whisper STT |
| **Image Generation / SwarmUI** | `fas fa-image` / `fas fa-images` | `#f472b6` | `🖼` | SwarmUI & image gallery |
| **Flows / Logic Branching** | `fas fa-diagram-project` / `fas fa-code-branch` | `#a78bfa` | `🔀` | Flows canvas & `Logic & Blocks` |
| **Copilot Dock (Unified AI Sidekick)** | `fas fa-headset` | `#22d3ee` | `🎧` | Canonical icon for Copilot Dock (Central Hub, toggle buttons, pop-out `/copilot`); inside the dock header it switches dynamically to the active module's icon |
| **External Notifications** | `fas fa-paper-plane` | `#38bdf8` | `✉` | Companion `notifications_ext` (Mail/Telegram/WhatsApp) |
| **Contacts / Address Book** | `fas fa-address-book` | `#f472b6` | `📒` | HPM Contacts bridge |
| **Mail / Email** | `fas fa-envelope` | `#a78bfa` | `📧` | Email fields & SMTP accounts |
| **Phone** | `fas fa-phone` | `#34d399` | `📞` | Phone fields & call actions |
| **Templates** | `fas fa-file-alt` | `#cbd5e1` | `📄` | HPM Templates library |
| **Settings / Config** | `fas fa-sliders` / `fas fa-cog` | `#94a3b8` | `⚙` | Settings & tuning panels |
| **Web UI / Server** | `fas fa-desktop` | `#38bdf8` | `🖥` | Embedded Flask Web UI |
| **Browser Automation (CDP)** | `fas fa-globe` | `#38bdf8` | `🌐` | Playwright / AI-Ready Chrome |
| **Remote Access / Mobile** | `fas fa-mobile-screen` | `#60a5fa` | `📱` | LAN/WAN QR access |
| **Live Logs** | `fas fa-scroll` / `fas fa-file-lines` | `#cbd5e1` | `📋` | Log viewers |
| **Processes / Subsystems** | `fas fa-list-check` | `#38bdf8` | `🛠` | Process Manager |
| **Install / HPM Packages** | `fas fa-box-open` | `#fbbf24` | `📦` | Store, packages, installer |
| **Security / Guards / ICE** | `fas fa-shield-halved` | `#34d399` | `🛡` | Auth, quiet hours, trusted LAN, privacy locks |
| **Emergency / Alert / Delete** | `fas fa-triangle-exclamation` / `fas fa-trash` | `#f87171` | `⚠` | Personal ICE, warnings, destructive actions |
| **Favorites / Star / Tags** | `fas fa-star` / `fas fa-tags` | `#fbbf24` | `★` | Favorites, pins, tags, notes |
| **Status (Tab)** | `fas fa-circle-dot` | `#34d399` | `◉` | Live status indicator |
| **Guide & Help** | `fas fa-book-open` | `#60a5fa` | `📖` | Official docs & quick reference |
| **About** | `fas fa-circle-info` | `#38bdf8` | `ℹ` | Version & project info |

## Known Legacy Exceptions / Audit Queue
- All improper `fa-bolt` / `⚡` usages inside `hecos/modules/web_ui/templates/` have been removed — **only** Global Presets (`chat_global_presets.html`, `chat_sidebar.html:47`) retains `fa-bolt`.
- Remaining JS files with legacy emoji icons (to convert incrementally if desired, leaving weather/expression/picker emojis intact): `chat_message_actions.js`, `config_core_hub.js`, `chat_input_toolbar.js`, `chat_image_viewer.js`, `key_manager_panel.js`, `action_plans_chat/apc_*`, `docreader_*`, `config_lists.html`, `search_stream.js`, `copilot_presets.js`.
