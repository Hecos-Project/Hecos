"""
hecos/core/proactive/actions/executor.py
Unified, dynamic Execution Action runner for Proactive Companion.
Supports 4 generic primitives aligned 1:1 with Hecos Flows (zero hardcoded one-off actions):
  - `run_slash_command` : executes any HDCS slash command (`/img {text}`, `/ql`, `/status`, ...)
  - `run_module_tool`   : calls any declared public method from `registry.json`
  - `run_shell_command` : runs an opt-in console/shell command (gated by `allow_console_actions`)
  - `trigger_flow`      : runs an existing Hecos Flow ID if Flows is installed
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from hecos.core.logging import logger

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def _resolve_user_city() -> str:
    try:
        from hecos.core.auth.auth_manager import auth_mgr
        prof = auth_mgr.get_profile("admin") or {}
        return str(prof.get("city") or "").strip()
    except Exception:
        return ""


def _interpolate_template(raw: str, payload: Dict[str, Any], user_label: str = "Admin") -> str:
    txt = str(raw or "")
    if not txt:
        return ""
    ctx = {str(k): str(v) for k, v in (payload or {}).items() if v is not None}
    ctx.setdefault("user", str(user_label or "Admin"))
    ctx.setdefault("current_time", datetime.now().strftime("%H:%M"))
    ctx.setdefault("today", datetime.now().strftime("%Y-%m-%d"))
    if "{user_city}" in txt or "{city}" in txt:
        city = str(ctx.get("user_city") or ctx.get("city") or _resolve_user_city() or "").strip()
        ctx.setdefault("user_city", city)
        ctx.setdefault("city", city)
    return _PLACEHOLDER_RE.sub(lambda m: ctx.get(m.group(1), m.group(0)), txt)


def _interpolate_args(value: Any, payload: Dict[str, Any], user_label: str) -> Any:
    if isinstance(value, str):
        return _interpolate_template(value, payload, user_label=user_label)
    if isinstance(value, list):
        return [_interpolate_args(v, payload, user_label) for v in value]
    if isinstance(value, dict):
        return {str(k): _interpolate_args(v, payload, user_label) for k, v in value.items()}
    return value


def _run_slash_command(
    params: Dict[str, Any],
    payload: Dict[str, Any],
    user_label: str,
    dry_run: bool,
    slash_exec_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    cmd_tpl = str(params.get("command") or "").strip()
    cmd = _interpolate_template(cmd_tpl, payload, user_label=user_label).strip()
    if not cmd:
        return {"ok": False, "action": "run_slash_command", "error": "Empty command"}
    if not cmd.startswith("/"):
        cmd = "/" + cmd
    if dry_run and slash_exec_fn is None:
        return {
            "ok": True,
            "action": "run_slash_command",
            "command": cmd,
            "markdown": f"*(Dry-run command: `{cmd}`)*",
            "summary": cmd,
            "show_output": bool(params.get("show_output_in_chat", True)),
        }

    try:
        if slash_exec_fn is not None:
            res = slash_exec_fn(cmd)
        else:
            from hecos.core.commands.executor import CommandExecutor
            from hecos.core.llm.brain import load_config
            res = CommandExecutor().execute(
                cmd,
                config=load_config(),
                current_user_role="admin",
                current_user_id="admin",
                page_context="chat",
            )
        output = str((res or {}).get("output") or "").strip()
        err = (res or {}).get("error")
        logger.info(f"[PROACTIVE:EXEC] run_slash_command '{cmd}' ok={not err}")
        return {
            "ok": not bool(err),
            "action": "run_slash_command",
            "command": cmd,
            "markdown": output or (f"⚠️ {err}" if err else ""),
            "summary": output[:240] if output else f"Ran {cmd}",
            "show_output": bool(params.get("show_output_in_chat", True)),
        }
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXEC] run_slash_command '{cmd}' failed: {exc}")
        return {"ok": False, "action": "run_slash_command", "error": str(exc), "markdown": f"⚠️ Command `{cmd}` failed: {exc}"}


def _run_module_tool(
    params: Dict[str, Any],
    payload: Dict[str, Any],
    user_label: str,
    dry_run: bool,
    tool_exec_fn: Optional[Callable[[str, str, Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    mod_tag = str(params.get("module") or "").strip().upper()
    method_name = str(params.get("method") or "").strip()
    if not mod_tag or not method_name:
        return {"ok": False, "action": "run_module_tool", "error": "Module and method are required"}
    if method_name.startswith("_"):
        return {"ok": False, "action": "run_module_tool", "error": "Private methods are blocked"}

    raw_args = params.get("args")
    if isinstance(raw_args, str):
        try:
            raw_args = json.loads(raw_args) if raw_args.strip() else {}
        except Exception as exc:
            return {"ok": False, "action": "run_module_tool", "error": f"Invalid JSON args: {exc}"}
    if not isinstance(raw_args, dict):
        raw_args = {}
    interp_args = _interpolate_args(raw_args, payload, user_label)

    # Whitelist against registry.json commands so only declared public tools can run
    if tool_exec_fn is None:
        try:
            from hecos.core.system.module_loader import REGISTRY_PATH
            allowed = False
            if REGISTRY_PATH and os.path.isfile(REGISTRY_PATH):
                with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
                    reg = json.load(f) or {}
                mod_cmds = (reg.get(mod_tag) or {}).get("commands") or {}
                allowed = method_name in mod_cmds
            if not allowed:
                return {
                    "ok": False,
                    "action": "run_module_tool",
                    "error": f"Tool '{mod_tag}__{method_name}' is not declared in registry.json",
                }
        except Exception as exc:
            return {"ok": False, "action": "run_module_tool", "error": str(exc)}

    if dry_run and tool_exec_fn is None:
        return {
            "ok": True,
            "action": "run_module_tool",
            "markdown": f"*(Dry-run tool: `{mod_tag}__{method_name}({json.dumps(interp_args, ensure_ascii=False)})`)*",
            "summary": f"{mod_tag}__{method_name}",
            "show_output": bool(params.get("show_output_in_chat", True)),
        }

    try:
        if tool_exec_fn is not None:
            res = tool_exec_fn(mod_tag, method_name, interp_args)
        else:
            from hecos.core.system.module_loader import get_plugin_module, get_tools_schema
            mod_obj = get_plugin_module(mod_tag)
            if mod_obj is None:
                get_tools_schema()
                mod_obj = get_plugin_module(mod_tag)
            if mod_obj is None:
                return {"ok": False, "action": "run_module_tool", "error": f"Module '{mod_tag}' is not loaded"}
            fn = getattr(mod_obj, method_name, None)
            if not callable(fn):
                return {"ok": False, "action": "run_module_tool", "error": f"Method '{method_name}' not found on '{mod_tag}'"}
            res = fn(**interp_args)
        out_txt = str(res if res is not None else "").strip()
        logger.info(f"[PROACTIVE:EXEC] run_module_tool '{mod_tag}__{method_name}' ok=True (len={len(out_txt)})")
        return {
            "ok": True,
            "action": "run_module_tool",
            "tool": f"{mod_tag}__{method_name}",
            "markdown": out_txt,
            "summary": out_txt[:280] if out_txt else "",
            "show_output": bool(params.get("show_output_in_chat", True)),
        }
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXEC] run_module_tool '{mod_tag}__{method_name}' failed: {exc}")
        return {"ok": False, "action": "run_module_tool", "error": str(exc), "markdown": f"⚠️ Tool `{mod_tag}__{method_name}` failed: {exc}"}


def _run_shell_command(
    params: Dict[str, Any],
    payload: Dict[str, Any],
    user_label: str,
    dry_run: bool,
    *,
    allow_console_actions: bool = False,
    shell_exec_fn: Optional[Callable[[str, str, int], str]] = None,
) -> Dict[str, Any]:
    cmd_tpl = str(params.get("command") or "").strip()
    cmd = _interpolate_template(cmd_tpl, payload, user_label=user_label).strip()
    cwd = _interpolate_template(str(params.get("cwd") or "").strip(), payload, user_label=user_label).strip()
    try:
        timeout_sec = max(5, min(180, int(params.get("timeout_sec") or 30)))
    except Exception:
        timeout_sec = 30
    show_out = bool(params.get("show_output_in_chat", True))

    if not cmd:
        return {"ok": False, "action": "run_shell_command", "error": "Empty console command"}
    if not allow_console_actions:
        logger.warning("[PROACTIVE:EXEC] Blocked run_shell_command: allow_console_actions is disabled.")
        return {
            "ok": False,
            "action": "run_shell_command",
            "error": "Console / Shell Actions are locked. Enable 'Allow Console / Shell Actions' in Guards, Net & ICE.",
            "markdown": "🔒 Console action blocked: enable **Allow Console / Shell Actions** in Guards, Net & ICE.",
        }
    if dry_run and shell_exec_fn is None:
        return {
            "ok": True,
            "action": "run_shell_command",
            "command": cmd,
            "markdown": f"*(Dry-run console command: `{cmd}`)*",
            "summary": cmd,
            "show_output": show_out,
        }

    try:
        if shell_exec_fn is not None:
            out_txt = str(shell_exec_fn(cmd, cwd, timeout_sec) or "").strip()
        else:
            from app.config import ConfigManager
            if not ConfigManager().get_plugin_config("EXECUTOR", "enable_shell_commands", True):
                return {
                    "ok": False,
                    "action": "run_shell_command",
                    "error": "EXECUTOR shell commands are disabled globally.",
                    "markdown": "🔒 Console commands are disabled in EXECUTOR configuration.",
                }
            work_dir = cwd if cwd and os.path.isdir(cwd) else None
            env = os.environ.copy()
            exe_dir = os.path.dirname(os.path.abspath(sys.executable))
            extra_bins = [p for p in (exe_dir, os.path.join(exe_dir, "Scripts"), os.path.join(exe_dir, "bin")) if os.path.isdir(p)]
            if extra_bins:
                env["PATH"] = os.pathsep.join(extra_bins) + os.pathsep + env.get("PATH", "")
            proc = subprocess.run(
                cmd,
                shell=True,
                cwd=work_dir,
                env=env,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout_sec,
            )
            combined = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
            if len(combined) > 6000:
                combined = combined[:2000] + "\n... [truncated] ...\n" + combined[-3500:]
            if proc.returncode != 0:
                logger.warning(f"[PROACTIVE:EXEC] run_shell_command '{cmd}' exited {proc.returncode}")
                return {
                    "ok": False,
                    "action": "run_shell_command",
                    "command": cmd,
                    "exit_code": proc.returncode,
                    "markdown": f"```text\n{combined or f'Exit code {proc.returncode}'}\n```" if show_out else "",
                    "summary": f"Shell exit {proc.returncode}: {combined[:180]}",
                    "show_output": show_out,
                }
            out_txt = combined
        logger.info(f"[PROACTIVE:EXEC] run_shell_command '{cmd}' ok=True (len={len(out_txt)})")
        md = f"```text\n{out_txt}\n```" if (show_out and out_txt) else ""
        return {
            "ok": True,
            "action": "run_shell_command",
            "command": cmd,
            "markdown": md,
            "raw_output": out_txt,
            "summary": out_txt[:280] if out_txt else f"Ran console: {cmd}",
            "show_output": show_out,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "action": "run_shell_command", "error": f"Timed out after {timeout_sec}s", "markdown": f"⚠️ Console command timed out after {timeout_sec}s."}
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXEC] run_shell_command '{cmd}' failed: {exc}")
        return {"ok": False, "action": "run_shell_command", "error": str(exc), "markdown": f"⚠️ Console command failed: {exc}"}


def _run_trigger_flow(
    params: Dict[str, Any],
    payload: Dict[str, Any],
    dry_run: bool,
    flow_run_fn: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    flow_id = str(params.get("flow_id") or "").strip()
    if not flow_id:
        return {"ok": False, "action": "trigger_flow", "error": "Missing flow_id"}
    if dry_run and flow_run_fn is None:
        return {"ok": True, "action": "trigger_flow", "markdown": f"*(Dry-run flow: `{flow_id}`)*", "summary": flow_id, "show_output": True}

    try:
        if flow_run_fn is not None:
            flow_run_fn(flow_id, payload)
        else:
            from hecos.modules.flows.core_logic import storage, engine
            flow_data = storage.get_flow(flow_id)
            if not flow_data:
                return {"ok": False, "action": "trigger_flow", "error": f"Flow '{flow_id}' not found", "markdown": f"⚠️ Flow `{flow_id}` not found."}
            engine.run_flow_async(flow_data, initial_vars=dict(payload or {}))
        logger.info(f"[PROACTIVE:EXEC] trigger_flow started '{flow_id}'")
        return {"ok": True, "action": "trigger_flow", "flow_id": flow_id, "summary": f"Triggered flow {flow_id}", "show_output": False}
    except ImportError:
        return {"ok": False, "action": "trigger_flow", "error": "Hecos Flows is not installed", "markdown": "⚠️ Hecos Flows package is not installed."}
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXEC] trigger_flow '{flow_id}' failed: {exc}")
        return {"ok": False, "action": "trigger_flow", "error": str(exc), "markdown": f"⚠️ Flow `{flow_id}` failed: {exc}"}


def run_execution_action(
    action: str,
    params: Optional[Dict[str, Any]],
    payload: Optional[Dict[str, Any]],
    *,
    user_label: str = "Admin",
    dry_run: bool = False,
    allow_console_actions: bool = False,
    slash_exec_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    tool_exec_fn: Optional[Callable[[str, str, Dict[str, Any]], Any]] = None,
    shell_exec_fn: Optional[Callable[[str, str, int], str]] = None,
    flow_run_fn: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    """Dispatch a generic execution action and return `{ok, action, markdown?, summary?, raw_output?, error?}`."""
    act = str(action or "none").strip().lower()
    if act in ("", "none"):
        return {"ok": True, "action": "none"}
    p = dict(params or {})
    pl = dict(payload or {})
    if act == "generate_image":
        prompt = str(p.get("prompt") or "{text}").strip() or "{text}"
        return _run_slash_command({"command": f"/img {prompt}", **p}, pl, user_label, dry_run, slash_exec_fn=slash_exec_fn)
    if act == "run_slash_command":
        return _run_slash_command(p, pl, user_label, dry_run, slash_exec_fn=slash_exec_fn)
    if act == "run_module_tool":
        return _run_module_tool(p, pl, user_label, dry_run, tool_exec_fn=tool_exec_fn)
    if act == "run_shell_command":
        return _run_shell_command(p, pl, user_label, dry_run, allow_console_actions=allow_console_actions, shell_exec_fn=shell_exec_fn)
    if act == "trigger_flow":
        return _run_trigger_flow(p, pl, dry_run, flow_run_fn=flow_run_fn)
    logger.warning(f"[PROACTIVE:EXEC] Blocked unknown execution_action '{act}'.")
    return {"ok": False, "action": act, "error": f"Unknown execution_action '{act}'"}
