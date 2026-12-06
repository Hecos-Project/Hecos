"""
hecos/modules/module_awareness/main.py
Core Module facade exposing Hecos Ecosystem & Multi-Repository Self-Awareness
(`AWARENESS__*`) to the capability scanner, LLM Agentic Loop, and Flows.
All implementation logic lives cleanly isolated in `hecos/core/agent/module_awareness/`.
"""

from __future__ import annotations

from hecos.core.agent.module_awareness.tools import ModuleAwarenessTools

tools = ModuleAwarenessTools()


def info():
    return {
        "tag": tools.tag,
        "desc": tools.desc,
        "commands": {
            "list_ecosystem": "List installed, disabled, updatable, and store-available packages across all configured repositories.",
            "search_capability": "Search all repositories and disabled modules for a package providing a needed capability or tool.",
            "inspect_package": "Read full description, capabilities, tools, dependencies, and repository origin of a package.",
            "acquire_package": "Install from repository or enable a disabled package and hot-load its LLM tools into the current turn.",
            "refresh_repositories": "Force a live catalog sync across all configured HPM repositories.",
        },
    }


def status():
    return tools.status


def get_plugin():
    return tools
