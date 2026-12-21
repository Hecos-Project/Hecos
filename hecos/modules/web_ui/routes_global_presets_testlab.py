"""
hecos/modules/web_ui/routes_global_presets_testlab.py
Quick Test Lab ephemeral LLM testing helpers (zero chat history pollution).
"""

from __future__ import annotations

import json
import re
import sys
import time
from flask import jsonify


def _extract_thinking_and_text(raw_response) -> tuple[str, str]:
    text_out = raw_response if isinstance(raw_response, str) else str(raw_response or "")
    thinking_out = ""

    think_match = re.search(r"<think>([\s\S]*?)</think>", text_out, flags=re.IGNORECASE)
    if think_match:
        thinking_out = think_match.group(1).strip()
        text_out = re.sub(r"<think>[\s\S]*?</think>", "", text_out, flags=re.IGNORECASE).strip()
    elif "</think>" in text_out:
        parts = text_out.split("</think>", 1)
        thinking_out = parts[0].strip()
        text_out = parts[1].strip()

    if text_out.startswith("{") and text_out.endswith("}"):
        try:
            parsed = json.loads(text_out)
            if isinstance(parsed, dict) and "response" in parsed:
                r_val = parsed["response"]
                if isinstance(r_val, dict) and "text" in r_val:
                    text_out = r_val["text"]
                elif isinstance(r_val, str):
                    text_out = r_val
        except Exception:
            pass

    return text_out, thinking_out


def _build_test_metrics(merged_cfg: dict, text_out: str, elapsed: float, last_payload_info: dict) -> dict:
    btype = merged_cfg.get("backend", {}).get("type", "ollama")
    if btype == "hybrid":
        btype = merged_cfg.get("backend", {}).get("active_model_source", "cloud")
    b_dict = merged_cfg.get("backend", {}).get(btype, {}) or {}
    p_ctrl = merged_cfg.get("payload_control", {}) or {}

    comp_tokens = last_payload_info.get("completion_tokens") or max(1, len(text_out) // 4)
    prompt_tokens = last_payload_info.get("prompt_tokens") or last_payload_info.get("est_tokens", 0)
    tok_per_sec = round(comp_tokens / elapsed, 1) if elapsed > 0 else 0
    last_p_ctrl = last_payload_info.get("payload_control") or {}

    return {
        "elapsed_sec": elapsed,
        "model": last_payload_info.get("model") or b_dict.get("model", "unknown"),
        "backend": btype,
        "temperature": b_dict.get("temperature", 0.7),
        "top_p": b_dict.get("top_p", 0.9),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": comp_tokens,
        "tok_per_sec": tok_per_sec,
        "system_chars": last_payload_info.get("system_chars", 0),
        "tools_count": last_p_ctrl.get("tools_count", 0),
        "send_tools": p_ctrl.get("send_tools", True),
        "send_personality": p_ctrl.get("send_personality", True),
        "send_memory": p_ctrl.get("send_memory", True),
        "include_thinking": p_ctrl.get("include_thinking_in_history", False),
    }


def run_quick_test_lab(data: dict, cfg_mgr):
    """Run an ephemeral LLM response check using merged draft/session configuration."""
    prompt = (data.get("prompt") or "Briefly introduce yourself in two sentences.").strip()
    session_id = data.get("session_id")
    draft = data.get("draft")

    active_cfg_mgr = cfg_mgr or getattr(sys, "hecos_config_manager", None)
    base_config = active_cfg_mgr.config if active_cfg_mgr else None
    if not base_config:
        from hecos.core.llm.brain import load_config
        base_config = load_config() or {}

    from hecos.config.session_config_manager import merge_session_config
    from hecos.core.llm.brain import generate_response
    from hecos.core.llm.client import LAST_PAYLOAD_INFO

    merged_cfg = merge_session_config(base_config, session_id=session_id, extra_draft=draft)

    t0 = time.monotonic()
    raw_response = generate_response(
        prompt,
        external_config=merged_cfg,
        save_history=False,
        session_id=session_id,
    )
    elapsed = round(time.monotonic() - t0, 2)

    text_out, thinking_out = _extract_thinking_and_text(raw_response)
    metrics = _build_test_metrics(merged_cfg, text_out, elapsed, LAST_PAYLOAD_INFO)

    return jsonify({
        "ok": True,
        "response": text_out,
        "thinking": thinking_out,
        "metrics": metrics,
    })
