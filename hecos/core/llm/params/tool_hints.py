"""Tool capability attachment, Gemma4 detection, and dynamic text-mode tool catalog builder."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

import requests

from hecos.core.logging.logger import debug as zlog_debug, info as zlog_info

# Cache for model family detection (avoid repeated Ollama API calls)
model_family_cache: dict = {}

_PLAN_ONLY_BLOCKED = {
    "EXECUTOR__write_file", "EXECUTOR__patch_file", "EXECUTOR__run_aider_task",
    "EXECUTOR__delete_file", "EXECUTOR__move_path", "EXECUTOR__create_dir",
    "EXECUTOR__start_app", "EXECUTOR__stop_app", "EXECUTOR__git_restore",
    "EXECUTOR__execute_shell_command", "EXECUTOR__run_python_code",
    "IMAGE_GEN__generate_image", "ACTION_PLANS__update_step", "ACTION_PLANS__complete_plan",
}
_INTERNAL_SKIP_TAGS = {"MEMORY", "MODELS", "PERSONALITY", "WEB_UI", "HELP"}


def is_gemma4_model(model_name: str, api_base: str = "http://localhost:11434") -> bool:
    """Return True if the Ollama model uses the gemma4 renderer/parser and must skip OpenAI-style tools."""
    cache_key = f"{api_base}::{model_name}"
    if cache_key in model_family_cache:
        return model_family_cache[cache_key]

    try:
        clean_name = model_name.replace("ollama/", "", 1)
        urls_to_try = [api_base]
        if "127.0.0.1" in api_base:
            urls_to_try.append(api_base.replace("127.0.0.1", "localhost"))
        elif "localhost" in api_base:
            urls_to_try.append(api_base.replace("localhost", "127.0.0.1"))

        last_exc = None
        for url in urls_to_try:
            try:
                r = requests.post(f"{url}/api/show", json={"name": clean_name}, timeout=3.0)
                if r.status_code == 200:
                    data = r.json()
                    modelfile = data.get("modelfile", "")
                    if "RENDERER gemma4" in modelfile or "PARSER gemma4" in modelfile:
                        model_family_cache[cache_key] = True
                        zlog_info("LiteLLM", f"[GEMMA4 DETECT] '{clean_name}' uses gemma4 renderer - disabling native tool API")
                        return True
                    families = data.get("details", {}).get("families", [])
                    if "gemma4" in families:
                        model_family_cache[cache_key] = True
                        zlog_info("LiteLLM", f"[GEMMA4 DETECT] '{clean_name}' is gemma4 family - disabling native tool API")
                        return True
                    model_family_cache[cache_key] = False
                    return False
            except Exception as exc:
                last_exc = exc
                continue

        raise last_exc or Exception("All Ollama URLs unreachable")
    except Exception as e:
        zlog_debug("LiteLLM", f"[GEMMA4 DETECT] Could not check model family for '{model_name}': {e}")
        # Never permanently cache startup/connection errors while Ollama may still be booting.
        return False


def build_dynamic_text_mode_catalog(
    tools: List[Dict[str, Any]],
    config: Optional[Dict[str, Any]] = None,
) -> str:
    """Build a compact text-mode tool catalog from active schemas, dormant lazy schemas, and slash commands."""
    cfg = config if isinstance(config, dict) else {}
    p_ctrl = cfg.get("payload_control") or {}
    if cfg.get("disable_tools", False) or not p_ctrl.get("send_tools", True):
        return ""

    sel_mode = str(p_ctrl.get("tool_selection_mode") or "all").strip().lower()
    cfg_plugins = cfg.get("plugins") or {}
    is_plan_only = bool(cfg.get("_turn_plan_only") or cfg.get("_turn_revise_plan_id")) and not bool(
        cfg.get("_turn_execute_plan") or cfg.get("_turn_fast_code")
    )

    combined_schemas: List[Dict[str, Any]] = list(tools or [])
    seen_fnames = set()
    for t in combined_schemas:
        if isinstance(t, dict):
            fn = t.get("function") if isinstance(t.get("function"), dict) else t
            n = str(fn.get("name") or "").strip()
            if n:
                seen_fnames.add(n)

    if sel_mode != "custom":
        try:
            from hecos.core.system.module_state import _lazy_llm_callable, _lazy_tool_schemas

            for tag, lazy_list in list(_lazy_tool_schemas.items()):
                tag_up = str(tag or "").upper()
                if not tag_up or tag_up in _INTERNAL_SKIP_TAGS:
                    continue
                if not cfg_plugins.get(tag_up, {}).get("enabled", True):
                    continue
                if not cfg_plugins.get(tag_up, {}).get("llm_callable", True):
                    continue
                if not _lazy_llm_callable.get(tag_up, True):
                    continue
                for lt in (lazy_list or []):
                    if not isinstance(lt, dict):
                        continue
                    fn = lt.get("function") if isinstance(lt.get("function"), dict) else lt
                    fname = str(fn.get("name") or "").strip()
                    if not fname or fname in seen_fnames:
                        continue
                    if is_plan_only and fname in _PLAN_ONLY_BLOCKED:
                        continue
                    seen_fnames.add(fname)
                    combined_schemas.append(lt)
        except Exception:
            pass

    slash_by_tag: Dict[str, List[str]] = {}
    try:
        from hecos.core.system.module_state import REGISTRY_PATH

        if os.path.exists(REGISTRY_PATH):
            with open(REGISTRY_PATH, "r", encoding="utf-8") as rf:
                reg = json.load(rf) or {}
            for rtag, rinfo in reg.items():
                if not isinstance(rinfo, dict):
                    continue
                usages: List[str] = []
                for sc in (rinfo.get("slash_commands") or []):
                    if isinstance(sc, dict):
                        u = str(sc.get("usage") or "").strip()
                        if not u and sc.get("aliases"):
                            u = str(sc["aliases"][0]).strip()
                        if u:
                            usages.append(u)
                    elif isinstance(sc, str) and sc.strip():
                        usages.append(sc.strip())
                if usages:
                    slash_by_tag[str(rtag).upper()] = list(dict.fromkeys(usages))
    except Exception:
        pass

    grouped: Dict[str, List[str]] = {}
    for t in combined_schemas:
        if not isinstance(t, dict):
            continue
        fn = t.get("function") if isinstance(t.get("function"), dict) else t
        fname = str(fn.get("name") or "").strip()
        if not fname:
            continue
        tag = fname.split("__", 1)[0].upper() if "__" in fname else "TOOLS"
        if tag in _INTERNAL_SKIP_TAGS:
            continue
        params_obj = fn.get("parameters") or {}
        req = [str(p) for p in (params_obj.get("required") or []) if p]
        if not req:
            props = list((params_obj.get("properties") or {}).keys())
            sig_args = ", ".join(f"{p}=?" for p in props[:2])
        else:
            sig_args = ", ".join(req[:4])
        grouped.setdefault(tag, []).append(f"{fname}({sig_args})")

    if not grouped:
        return ""

    lines: List[str] = []
    for tag in sorted(grouped.keys()):
        sigs = grouped[tag]
        shown = ", ".join(sigs[:10])
        if len(sigs) > 10:
            shown += f" (+{len(sigs) - 10} more)"
        slash_list = slash_by_tag.get(tag) or []
        slash_part = f" | Slash: {', '.join(slash_list[:3])}" if slash_list else ""
        lines.append(f"- {tag}: {shown}{slash_part}")

    return (
        "\n### DIRECT ACTIONS (TEXT-MODE TOOL CALLS) ###\n"
        "Native JSON tool calling is inactive for this model. To execute any active tool below, "
        "emit `MODULE__method(arg='value')`, `[MODULE: method(arg='value')]`, or its slash command on its own line. "
        "When multiple actions are requested, emit one call per line. "
        "Always wait for real tool output before reporting results; never simulate tool results in plain text.\n"
        + "\n".join(lines)
        + "\n"
    )


def inject_local_tool_hints(
    messages: List[Dict[str, Any]],
    params: Dict[str, Any],
    tools: Optional[List[Dict[str, Any]]],
    config: Optional[Dict[str, Any]] = None,
) -> None:
    """Inject native or dynamically generated text-mode tool syntax into system prompt."""
    if not (messages and messages[0].get("role") == "system" and tools):
        return

    if bool(tools and "tools" in params):
        tool_hint = (
            "\n### ACTIONS & TOOL EXECUTION RULES ###\n"
            "Action modules can be invoked via native tool calls or by emitting their registered `Slash:` command on its own line when requested by the user.\n"
        )
        messages[0]["content"] += tool_hint
    else:
        dynamic_catalog = build_dynamic_text_mode_catalog(tools, config=config)
        if dynamic_catalog:
            messages[0]["content"] += dynamic_catalog


def attach_tools_for_backend(
    params: Dict[str, Any],
    tools: Optional[List[Dict[str, Any]]],
    backend_type: str,
    model_name: str,
    specific_config: Dict[str, Any],
    messages: List[Dict[str, Any]],
    config_or_subconfig: Dict[str, Any],
) -> None:
    """Attach OpenAI tool schemas or text-mode tool hints depending on backend capabilities."""
    if tools and backend_type in ("cloud", "kobold"):
        params["tools"] = tools

    if backend_type not in ("ollama", "llama_cpp"):
        return

    llama_native_tools = specific_config.get("native_tool_calling", True) if backend_type == "llama_cpp" else False
    llama_text_cmds = specific_config.get("text_commands_enabled", True) if backend_type == "llama_cpp" else False

    if tools and (backend_type == "ollama" or (backend_type == "llama_cpp" and llama_native_tools)):
        api_url = specific_config.get("url", "http://127.0.0.1:11434")
        if not is_gemma4_model(model_name, api_url):
            valid_tools = []
            for t in tools:
                if "type" not in t:
                    valid_tools.append({"type": "function", "function": t.get("function", t)})
                else:
                    valid_tools.append(t)
            params["tools"] = valid_tools
        else:
            zlog_info("LiteLLM", "[GEMMA4] Skipping native tools API - using text-only tool hints for gemma4 model")

    if backend_type == "ollama" or (backend_type == "llama_cpp" and llama_text_cmds):
        inject_local_tool_hints(messages, params, tools, config=config_or_subconfig)
