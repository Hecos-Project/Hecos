"""
builtin_core_guides.py — Hecos Core
===================================
Official capabilities, quick-reference metadata, and Markdown guides for all
23 built-in Core System modules displayed in Hecos Module Manager -> Core System
and Central Hub panels.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

BUILTIN_CORE_MODULES: Dict[str, Dict[str, Any]] = {
    "backend": {
        "id": "backend",
        "tag": "MODELS",
        "name": "AI Backend & Models",
        "category": "INTELLIGENCE",
        "description": "Configure local (Ollama, llama.cpp, LM Studio) and cloud LLM providers, context window (`num_ctx`), temperature, and failover routing.",
        "llm_tools": ["list_models", "switch_model", "get_active_model"],
        "slash_commands": ["/model", "/models"],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": True,
        "notes": "Supports strict local offline mode and automatic Ollama VRAM residency alignment.",
        "guide": {
            "shortcuts": [],
            "voice_examples": [
                "Which AI model are you using right now?",
                "List available local Ollama models",
            ],
            "tips": [
                "Match Vision Inspector's context length with your main Ollama model to avoid VRAM reloads and keep local responses fast.",
                "Enable Offline Mode or configure a local Ollama fallback so Hecos keeps working smoothly even if your internet drops.",
            ],
        },
        "readme": """# AI Backend & Models (`MODELS`)

Central LLM engine selector and provider manager for Hecos Core.

## Key Features

- **Hybrid Local & Cloud Support**: Run fully local models via Ollama / OpenAI-compatible servers or connect cloud APIs (Gemini, OpenAI, Anthropic, OpenRouter).
- **Per-Session & Global Presets**: Override model, temperature, `num_ctx`, and reasoning mode per Soul/Global Preset.
- **GPU & VRAM Monitoring**: Displays live Ollama model residency and prevents unnecessary context thrashing.

## Usage & Tips

- Open **Central Hub → AI Backend** to pick your default provider, model, and inference parameters.
- Use `/model` in chat to inspect or switch the active model quickly.
""",
    },
    "keymanager": {
        "id": "keymanager",
        "tag": "KEYMANAGER",
        "name": "API Key Manager",
        "category": "INTELLIGENCE",
        "description": "Encrypted local vault storing API keys and credentials for cloud LLM providers, search engines, and plugins.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "notes": "Keys remain strictly local on disk and are never injected into LLM prompts.",
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Store all cloud provider API keys in Key Manager once — every plugin and Global Preset reads from the vault securely without duplicating secrets.",
            ],
        },
        "readme": """# API Key Manager (`KEYMANAGER`)

Centralized local credential store for external API keys used by Hecos Core and plugins.

## Key Features

- **Single Secure Vault**: Manage Gemini, OpenAI, Anthropic, Groq, OpenRouter, and service keys in one place.
- **Zero Prompt Leakage**: Keys are resolved server-side and never exposed to chat context or client logs.

## Configuration

- Open **Central Hub → Key Manager** to add, test, or rotate API keys.
""",
    },
    "ia": {
        "id": "ia",
        "tag": "PERSONALITY",
        "name": "Soul, Personas & Global Presets",
        "category": "INTELLIGENCE",
        "description": "Create and switch AI Souls (personalities) and Global Presets bundling LLM model, TTS voice, system prompt, and tone.",
        "llm_tools": ["switch_persona", "list_personas"],
        "slash_commands": ["/persona", "/soul"],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "notes": "Global Presets unify LLM, Voice Engine/Model, and Personality into 1-click profiles.",
        "guide": {
            "shortcuts": [],
            "voice_examples": [
                "Switch to Urania preset",
                "List available personalities",
            ],
            "tips": [
                "Use Global Presets (Souls) to switch AI model, Piper/Kokoro/XTTS voice, and personality in a single click from the chat sidebar.",
            ],
        },
        "readme": """# Soul, Personas & Global Presets (`PERSONALITY`)

Define distinct AI personalities and bundle them with specific LLM backends and neural TTS voices.

## Key Features

- **Global Presets**: Pair a persona prompt, LLM model, and TTS voice (Piper, Kokoro, XTTS2, Fish Speech) into one reusable profile.
- **Instant Sidebar Switching**: Switch active Global Presets directly from the Chat sidebar header.
- **Proactive Alignment**: Proactive Companion automatically speaks using your active Global Preset's personality and voice.
""",
    },
    "filters": {
        "id": "filters",
        "tag": "FILTERS",
        "name": "Content & Output Filters",
        "category": "INTELLIGENCE",
        "description": "Configure text sanitization, TTS pronunciation cleanup, and safety/formatting rules applied to assistant responses.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Use Output Filters to strip Markdown artifacts, URLs, or unwanted phrases before responses are spoken via TTS.",
            ],
        },
        "readme": """# Content & Output Filters (`FILTERS`)

Controls post-processing, speech sanitization, and custom regex/text filters on Hecos output.

## Key Features

- **TTS Speech Cleanup**: Keeps spoken output natural by filtering symbols, code fences, and formatting noise.
- **Custom Rules**: Define replacement or suppression rules applied consistently across chat and voice.
""",
    },
    "memory": {
        "id": "memory",
        "tag": "MEMORY",
        "name": "Memory & Vector Recall",
        "category": "INTELLIGENCE",
        "description": "Persistent conversation history (SQLite) and long-term semantic memory (vector recall) for user facts, preferences, and context.",
        "llm_tools": ["remember", "recall", "forget", "search_memory"],
        "slash_commands": ["/remember", "/memory"],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "notes": "Respects 3-Tier Privacy (Incognito and Auto-Wipe sessions never persist to disk).",
        "guide": {
            "shortcuts": [],
            "voice_examples": [
                "Remember that my preferred coffee is espresso",
                "What do you remember about my workstation?",
            ],
            "tips": [
                "Ask Hecos to 'Remember that...' to store long-term facts across chats; empty auto-created sessions are automatically cleaned at startup.",
            ],
        },
        "readme": """# Memory & Vector Recall (`MEMORY`)

Long-term semantic memory and session history management for Hecos.

## Key Features

- **Semantic Recall**: Stores user facts, preferences, and notes for automatic retrieval in future conversations.
- **Session Database**: Manages chat tabs, titles, groups, and automatic startup cleanup of empty sessions.
- **Privacy Aware**: Fully honors Normal, Auto-Wipe, and Incognito privacy tiers.
""",
    },
    "agent": {
        "id": "agent",
        "tag": "AGENT",
        "name": "Agentic Loop & Tool Engine",
        "category": "INTELLIGENCE",
        "description": "Controls multi-step tool execution, iteration limits, anti-hallucination guards, and text-mode function call recovery.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "notes": "Includes automatic fuzzy tag recovery for local models running in text-mode tool calling.",
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Adjust maximum agentic iterations and watchdog timeouts in Central Hub → Agent to balance responsiveness and deep multi-step tasks.",
            ],
        },
        "readme": """# Agentic Loop & Tool Engine (`AGENT`)

Orchestrates LLM tool calling, multi-turn verification, trace telemetry, and hallucination guards.

## Key Features

- **Native & Text-Mode Tool Calling**: Seamlessly supports both OpenAI-style function calling and text-mode models (e.g. local Gemma 4) with automatic typo recovery.
- **Live Agent Traces**: Streams real-time tool execution badges and timings into the chat UI.
- **Watchdog & Abort**: Prevents hung inference loops and cancels gracefully when interrupted.
""",
    },
    "awareness": {
        "id": "awareness",
        "tag": "AWARENESS",
        "name": "Context Awareness",
        "category": "INTELLIGENCE",
        "description": "Supplies live environmental context (local time, active OS, installed modules, workspace state) into the assistant's awareness layer.",
        "llm_tools": ["get_system_context"],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [],
            "voice_examples": [
                "What modules do you currently have active?",
            ],
            "tips": [
                "Context Awareness keeps Hecos grounded on current date/time, installed capabilities, and active hardware without wasting prompt tokens.",
            ],
        },
        "readme": """# Context Awareness (`AWARENESS`)

Injects compact, accurate runtime awareness (date/time, active capabilities, environment metadata) into Hecos Core.

## Key Features

- **Module Awareness**: Automatically tracks installed HPM packages and built-in modules.
- **Token-Efficient Injection**: Keeps system context concise while preventing outdated assumptions.
""",
    },
    "companion": {
        "id": "companion",
        "tag": "COMPANION",
        "name": "Proactive Companion",
        "category": "INTELLIGENCE",
        "description": "Event-driven proactive intelligence sharing the Flows engine and Event Bus: Live Vision, LAN presence, External Notifications, self-control commands, and exportable Audit Journal.",
        "llm_tools": [
            "COMPANION_CTRL__get_status",
            "COMPANION_CTRL__set_channel",
            "COMPANION_CTRL__set_rule",
            "COMPANION_CTRL__set_paused",
        ],
        "slash_commands": ["/companion", "/cmp", "/proactive"],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "notes": "Network & LAN presence triggers require `sys_net`. Native `os_tray` notifications require `Hecos-Tray`. Flow Packs are managed in Automation -> Flows.",
        "guide": {
            "shortcuts": [
                "Esc — Immediately stop any active or queued Proactive Companion voice playback",
                "/companion status | channel <name> on|off | rule <topic> on|off | pause | resume",
            ],
            "voice_examples": [
                "Disable all tray notifications",
                "What is the status of Proactive Companion?",
            ],
            "tips": [
                "Proactive voice queues sequentially and defers alerts while you hold Push-to-Talk or record audio.",
                "Live Journal doubles as the Official Audit Log (system lifecycle, deduplicated errors, proactive events) with printable HTML/PDF, CSV, and JSON exports stamped with SHA-256.",
                "Rules and Flow Packs share the unified Flows engine and Event Bus — open Automation -> Flows to browse or edit them visually.",
            ],
        },
        "readme": """# Proactive Companion (`COMPANION`)

Event-driven proactive intelligence sharing the unified **Event Bus** and **Flows** pipeline.

## Key Features

- **Unified Rules & Flows**: Manage rules (including nested IF/ELSE condition blocks) in Companion or open them in **Automation → Flows** (`Saved Flows` / `/flows`).
- **Delivery Channels**: `webui_chat`, `webui_toast`, `voice_tts`, `presenter_feed`, `os_tray` (via `Hecos-Tray`), and External Notifications (Mail, Messenger, Contacts, Templates).
- **Live Vision & LAN Presence**: Reacts to camera scenes/Tripwire events (`vision.tripwire.crossed`) and network/LAN devices *(requires `sys_net`)*.
- **Self-Control (Voice & HDCS)**: Toggle channels, rules, or pause/resume via `COMPANION_CTRL__*` tools or `/companion` (`/cmp`, `/proactive`).
- **Mic-Safe Queue**: Plays speech sequentially and defers proactive alerts during active Push-to-Talk/STT recording. Press `Esc` to silence immediately.
- **Official Audit Log (Live Journal)**: Incognito-safe SQLite history (`today_only` / `1_month` / `3_months` / `6_months` / `forever`) with selective system lifecycle/error entries, date/severity/status filters, and **Print / PDF**, **CSV**, and **JSON** exports with SHA-256 hash.
""",
    },
    "vision": {
        "id": "vision",
        "tag": "VISION",
        "name": "Vision Core & Optical Inspector",
        "category": "INTELLIGENCE",
        "description": "Central optical pipeline managing local/RTSP cameras, YOLO object/face detection, motion gating, NVR recording storage, and VLM inspection.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": True,
        "notes": "Shares the live camera pipeline with Webcam Feed Pro and Proactive Companion.",
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Configure camera sources, YOLO confidence thresholds, and local Ollama VLM inspection in Central Hub → Vision Core.",
                "Vision Inspector automatically reuses your loaded Ollama context length so camera checks run smoothly without stalling chat.",
            ],
        },
        "readme": """# Vision Core & Optical Inspector (`VISION`)

Unified optical processing engine powering camera feeds, motion gating, YOLO/face detection, NVR recordings, and Vision-Language inspection.

## Key Features

- **Multi-Camera Backend**: Supports local USB webcams, RTSP/MJPEG streams, and browser WebRTC uploads.
- **VLM Live Inspector**: Runs local Ollama vision models strictly offline when configured, feeding structured scene summaries to Proactive Companion.
- **NVR Storage & Watermark**: Manages MP4 remuxing, forensic SHA-256 metadata, and configurable OSD timestamp placement.
""",
    },
    "payload": {
        "id": "payload",
        "tag": "PAYLOAD",
        "name": "Context & Payload Control",
        "category": "INTELLIGENCE",
        "description": "Inspect and tune system prompt budget, tool schema pruning, history window limits, and token telemetry per turn.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Use Payload Control to keep prompt token counts lean on smaller local models (8B–14B) for faster responses and lower VRAM pressure.",
            ],
        },
        "readme": """# Context & Payload Control (`PAYLOAD`)

Fine-grained control over what enters each LLM request: history window, tool declarations, and token budgets.

## Key Features

- **Token Budget Telemetry**: Track exact system/user character and token counts in real time.
- **Adaptive Pruning**: Trim oversized tool outputs or old turns to keep local models fast and coherent.
""",
    },
    "voice": {
        "id": "voice",
        "tag": "VOICE",
        "name": "Voice Output (TTS) & Input (STT / PTT)",
        "category": "MULTIMEDIA",
        "description": "Configure neural TTS engines (Piper, Kokoro, XTTS2, Fish Speech), Speech-to-Text (Google / Local Whisper offline fallback), and Push-to-Talk.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": True,
        "notes": "Automatically falls back to cached local Whisper STT whenever internet connectivity is offline.",
        "guide": {
            "shortcuts": [
                "Ctrl+Shift (hold) — Global Push-to-Talk microphone input",
                "Esc — Immediately stop active TTS speech playback",
                "F6 — Toggle global Voice Output ON / OFF",
            ],
            "voice_examples": [],
            "tips": [
                "Hold Ctrl+Shift to speak via Push-to-Talk — Hecos automatically silences any playing TTS while you talk and switches to local cached Whisper if you are offline.",
                "Press Esc at any moment to cancel both chat and queued Proactive Companion speech immediately.",
            ],
        },
        "readme": """# Voice Output (TTS) & Input (STT / PTT) (`VOICE`)

Complete local and hybrid speech stack for Hecos.

## Key Features

- **Multi-Engine Neural TTS**: Run ultra-fast CPU voices (**Piper**), high-quality local voices (**Kokoro**), or zero-shot voice cloning (**XTTS2**, **Fish Speech**).
- **Resilient STT**: Uses Google Speech when online with automatic offline fallback to cached local **Whisper** models plus live WebUI toast feedback.
- **Push-to-Talk & Barge-In**: Global keyboard PTT (`Ctrl+Shift`) immediately yields active TTS playback so Hecos never talks over you.
""",
    },
    "presenter": {
        "id": "presenter",
        "tag": "PRESENTER",
        "name": "Live Presenter & Tip of the Day",
        "category": "MULTIMEDIA",
        "description": "Real-time system announcements bar, zero-LLM status notifications, module install quick guides, and rotating Tip of the Day.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Switch Presenter between Compact Console rows and Structured Cards directly from the Presenter header or Central Hub → Presenter.",
                "Use 'Show Tip Now' in Central Hub → Presenter to discover shortcuts and features from your installed modules on demand.",
            ],
        },
        "readme": """# Live Presenter & Tip of the Day (`PRESENTER`)

Always-available notification strip and optional AI commentary bar embedded in Chat or popped out into its own window.

## Key Features

- **Zero-LLM Notifications Mode**: Show system milestones, clickable links, briefing cards, and search progress with zero VRAM usage.
- **Module Install Quick Guides**: Automatically announces key features and shortcuts whenever a package is installed or updated.
- **Tip of the Day**: Periodically surfaces one official tip or shortcut exclusively from your currently installed and enabled modules.
""",
    },
    "web_server": {
        "id": "web_server",
        "tag": "WEB_SERVER",
        "name": "Web Server & HTTPS PKI",
        "category": "CONNECTIVITY",
        "description": "Configure Hecos Flask server port, LAN binding, self-signed HTTPS PKI certificates, and local network access.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": True,
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Hecos PKI serves the WebUI over HTTPS automatically so browser WebRTC webcam and microphone APIs work across your LAN.",
            ],
        },
        "readme": """# Web Server & HTTPS PKI (`WEB_SERVER`)

Network listener, local TLS certificate authority, and LAN access settings for the Hecos WebUI server.

## Key Features

- **Built-in HTTPS PKI**: Generates trusted local certificates required by modern browsers for webcam and microphone access on LAN IPs.
- **Port & Binding Control**: Configure bind host, port (default `7070`), and CORS/access preferences.
""",
    },
    "action-plans": {
        "id": "action-plans",
        "tag": "ACTION_PLANS",
        "name": "Action Plans",
        "category": "AUTOMATION",
        "description": "Structured multi-step execution plans allowing Hecos to decompose complex goals, track checkpoints, and resume reliably.",
        "llm_tools": ["create_plan", "update_step", "get_plan"],
        "slash_commands": ["/plan"],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [],
            "voice_examples": [
                "Create an action plan to organize my weekly backup and reports",
            ],
            "tips": [
                "Use Action Plans for complex multi-step requests so Hecos tracks progress transparently step by step.",
            ],
        },
        "readme": """# Action Plans (`ACTION_PLANS`)

Goal decomposition and step-tracking subsystem for multi-step assistant workflows.

## Key Features

- **Structured Checklists**: Breaks down complex requests into verifiable ordered steps.
- **Persistent Progress**: Inspect active and past plans inside **Central Hub → Action Plans**.
""",
    },
    "executor": {
        "id": "executor",
        "tag": "EXECUTOR",
        "name": "System Executor & Workspace",
        "category": "AUTOMATION",
        "description": "Controlled file read/write, script execution, and workspace coding tools with risk gating and confirmation safeguards.",
        "llm_tools": ["read_file", "write_file", "run_command", "list_dir"],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": True,
        "syscall_notes": "High-privilege local shell and filesystem access governed by workspace sandboxing.",
        "guide": {
            "shortcuts": [],
            "voice_examples": [
                "List the files in my coding workspace",
            ],
            "tips": [
                "Toggle Coding Workspace visibility and execution permissions in Central Hub → Executor to control exactly what Hecos can run on your machine.",
            ],
        },
        "readme": """# System Executor & Workspace (`EXECUTOR`)

Controlled local automation engine granting Hecos safe file and command execution within configured boundaries.

## Key Features

- **Sandboxed File Operations**: Read, write, and organize workspace files safely.
- **Command Runner**: Execute scripts and developer tools with timeouts and logging.
- **Safety Controls**: Enable/disable coding capabilities and confirmation rules in **Central Hub → Executor**.
""",
    },
    "hdcs": {
        "id": "hdcs",
        "tag": "HDCS",
        "name": "Direct Slash Commands (HDCS)",
        "category": "AUTOMATION",
        "description": "Zero-LLM direct command dispatcher (`/img`, `/vlog`, `/read`, `/play`, `/weather`, `/ip`, ...) with autocomplete palette.",
        "llm_tools": [],
        "slash_commands": ["/help", "/commands"],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [
                "Type / in the Chat input bar — Open live slash-command autocomplete",
            ],
            "voice_examples": [],
            "tips": [
                "Prefix any supported action with `/` in chat (e.g. `/vlog start`, `/weather`, `/img`, `/read`, `/play`) to run it instantaneously with zero LLM latency.",
            ],
        },
        "readme": """# Direct Slash Commands — HDCS (`HDCS`)

Instant command bus that executes registered module actions directly without waiting for LLM inference.

## Key Features

- **Zero-Latency Execution**: Routes `/command` inputs straight to the owning core module or HPM plugin.
- **Auto-Discovery**: Automatically registers slash commands declared by newly installed `.hpkg` packages.
- **Command Palette**: Browse all active commands and aliases in **Central Hub → HDCS** or by typing `/` in chat.
""",
    },
    "system": {
        "id": "system",
        "tag": "SYSTEM",
        "name": "Core System Settings",
        "category": "SYSTEM",
        "description": "Language/i18n, startup behavior, service restart controls, diagnostics, and global Hecos runtime configuration.",
        "llm_tools": [],
        "slash_commands": ["/status", "/restart"],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": True,
        "guide": {
            "shortcuts": [],
            "voice_examples": [
                "Check Hecos system status",
            ],
            "tips": [
                "Use Central Hub → System to switch UI language, inspect Hecos version/environment, or trigger a clean server restart.",
            ],
        },
        "readme": """# Core System Settings (`SYSTEM`)

Primary runtime configuration panel for Hecos Core.

## Key Features

- **Internationalization**: Switch UI language dynamically without modifying source files.
- **Lifecycle Controls**: Clean server restart, runtime path diagnostics, and system health status.
""",
    },
    "users": {
        "id": "users",
        "tag": "USERS",
        "name": "User Accounts & Roles",
        "category": "SYSTEM",
        "description": "Local authentication, admin/user roles, session tokens, and per-user preferences.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Manage local WebUI login accounts and admin permissions in Central Hub → Users.",
            ],
        },
        "readme": """# User Accounts & Roles (`USERS`)

Local multi-user authentication and role-based access control for the Hecos WebUI.

## Key Features

- **Admin & Standard Roles**: Restrict sensitive panels (Users, Module Manager, System) to administrator accounts.
- **Per-User History**: Isolates chat sessions and personal preferences cleanly per user.
""",
    },
    "privacy": {
        "id": "privacy",
        "tag": "PRIVACY",
        "name": "3-Tier Privacy & Auto-Wipe",
        "category": "SYSTEM",
        "description": "Enforce Normal, Auto-Wipe, or Incognito modes across chat history, memory persistence, and media storage.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Switch to Incognito mode whenever you want a conversation that never persists to history.db or long-term memory.",
            ],
        },
        "readme": """# 3-Tier Privacy & Auto-Wipe (`PRIVACY`)

System-wide privacy enforcement governing persistence across Hecos Core and plugins.

## Key Features

- **Normal Mode**: Full session history and semantic memory enabled.
- **Auto-Wipe Mode**: Automatically purges session artifacts when closed.
- **Incognito Mode**: Zero disk persistence for chat messages, memory writes, and logs.
""",
    },
    "logs": {
        "id": "logs",
        "tag": "LOGS",
        "name": "Log Command Center",
        "category": "SYSTEM",
        "description": "Real-time live log viewer with severity badges, module filters, search, and instant tailing of `hecos_main.log`.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [],
            "voice_examples": [],
            "tips": [
                "Filter live logs by module tag (e.g. `[DocReader]`, `[WEBCAM_PRO]`, `[PROACTIVE]`, `[PIPER_DAEMON]`) in Log Command Center to trace any action in real time.",
            ],
        },
        "readme": """# Log Command Center (`LOGS`)

Real-time observability console streaming `hecos_main.log` and subsystem logs into the browser.

## Key Features

- **Live Tail & Filtering**: Filter by severity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) or keyword/module tag.
- **Clean Striped Layout**: High-contrast rows designed for fast debugging and troubleshooting.
""",
    },
    "chat_ui": {
        "id": "chat_ui",
        "tag": "CHAT_UI",
        "name": "Chat UI & Control Room",
        "category": "SYSTEM",
        "description": "Customize Chat layout, sidebar widgets, Control Room multi-page grid, themes, and Privacy Rolling Shutter behavior.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [
                "Click any Control Room widget's dark header bar — Drop/lift the Privacy Rolling Shutter",
            ],
            "voice_examples": [],
            "tips": [
                "Click the dark top bar of any widget in the Control Room (outside the action buttons) to smoothly roll down the Privacy Shutter while keeping the widget active underneath.",
                "Hecos works cleanly offline too — GridStack and FontAwesome assets are vendored locally.",
            ],
        },
        "readme": """# Chat UI & Control Room (`CHAT_UI`)

Controls the visual workspace, conversation sidebar, and multi-page Control Room widget grid.

## Key Features

- **Control Room Grid**: Arrange, resize, and organize widgets across multiple pages with automatic layout persistence.
- **Privacy Rolling Shutter**: 1-click header shutter hides sensitive widgets (like webcams) instantly without stopping background feeds or recordings.
- **Offline-Ready Assets**: Core UI icons and grid libraries are served locally with zero external CDN dependency.
""",
    },
    "shortcuts": {
        "id": "shortcuts",
        "tag": "SHORTCUTS",
        "name": "Keyboard Shortcuts",
        "category": "SYSTEM",
        "description": "Centralized reference and customization panel for Hecos WebUI and global keyboard shortcuts.",
        "llm_tools": [],
        "slash_commands": [],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [
                "Alt+Left / Alt+Right — Central Hub history Back / Forward",
                "Alt+Up / Alt+Down — Previous / Next module in Central Hub",
                "Ctrl+F — Search modules in Central Hub / Package Library",
                "Esc×2 (Double Esc) — Panic Stop / Freeze All (cut audio, kill Flows & freeze automations)",
            ],
            "voice_examples": [],
            "tips": [
                "Navigate Central Hub hands-free using Alt+Arrow keys (Back/Forward/Prev/Next module) or open Shortcuts to review all active bindings.",
            ],
        },
        "readme": """# Keyboard Shortcuts (`SHORTCUTS`)

Central manager and cheat-sheet for all Hecos WebUI keyboard bindings.

## Key Shortcuts

- `Alt + Left` / `Alt + Right`: Navigate Central Hub history.
- `Alt + Up` / `Alt + Down`: Step to previous/next module panel.
- `Esc × 2` (**Double Esc**): Panic Stop / Freeze All — cut all audio, kill active Flows, and freeze automations (press again to resume).
- `Esc`: Stop active TTS speech or close modals.
- `Ctrl + Shift` (hold): Global Push-to-Talk voice input.
""",
    },
    "help": {
        "id": "help",
        "tag": "HELP",
        "name": "Help, Core Wiki & About",
        "category": "SYSTEM",
        "description": "Built-in Hecos Core Wiki, version info, architecture overview, and links to module documentation.",
        "llm_tools": ["get_help"],
        "slash_commands": ["/help"],
        "has_config_panel": True,
        "has_api_routes": True,
        "has_system_calls": False,
        "guide": {
            "shortcuts": [],
            "voice_examples": [
                "Show Hecos help",
            ],
            "tips": [
                "Click the green 'Docs' button in the breadcrumb bar of any Central Hub panel to open that module's documentation immediately.",
            ],
        },
        "readme": """# Help, Core Wiki & About (`HELP`)

Built-in reference center for Hecos Core architecture, version details, and quick navigation.

## Key Features

- **Core Wiki**: Concise reference for core Hecos concepts without cluttering it with third-party package manuals.
- **Per-Module Docs**: Every built-in Core module and installed HPM package includes its own documentation accessible via `Read Docs` or the `Docs` breadcrumb button.
""",
    },
}

# Secondary lookup by uppercase pluginTag or normalized slug
_TAG_TO_ID: Dict[str, str] = {}
for _cid, _meta in BUILTIN_CORE_MODULES.items():
    _TAG_TO_ID[_cid.lower()] = _cid
    _TAG_TO_ID[_cid.replace("-", "_").lower()] = _cid
    if _meta.get("tag"):
        _TAG_TO_ID[str(_meta["tag"]).lower()] = _cid


def get_builtin_core_entry(module_id_or_tag: str) -> Optional[Dict[str, Any]]:
    """Lookup a built-in Core System module by its Hub ID or pluginTag."""
    key = str(module_id_or_tag or "").strip().lower()
    if not key:
        return None
    cid = _TAG_TO_ID.get(key) or _TAG_TO_ID.get(key.replace("-", "_"))
    return BUILTIN_CORE_MODULES.get(cid) if cid else None


def list_builtin_core_entries() -> List[Dict[str, Any]]:
    """Return all 23 built-in Core System module definitions."""
    return list(BUILTIN_CORE_MODULES.values())
