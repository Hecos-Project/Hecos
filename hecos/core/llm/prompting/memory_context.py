"""Memory vault, structural & ecosystem self-awareness, episodic history, and RAG retrieval."""

from __future__ import annotations

import os
import re
from typing import Tuple

from hecos.core.i18n import translator
from hecos.core.logging import logger
from hecos.memory import brain_interface

from .paths import CORE_DIR, PERSONAS_DIR, get_active_tags_safe


_EXECUTED_SLASH_CMD_RE = re.compile(
    r"(?m)^\s*/(?:img|image|photo|foto|search|images|videos|media|files|dark|fetch|hpm|"
    r"store|ecosystem|pacchetti|packages|find_pkg|store_search|cerca_pacchetto|capability|"
    r"pkg_info|store_info|info_pacchetto|pkg_install|acquire_pkg|installa_pacchetto|pkg_enable|"
    r"store_sync|repo_sync|aggiorna_store|ip|public_ip|mio_ip|net_info|rete|ipconfig|"
    r"proxy_status|stato_proxy|ping|lan_scan|arp_scan|speedtest|internet_speed|"
    r"reminder|reminder_simple|reminder_interactive|reminder_cancel|reminder_snooze|reminders|"
    r"ricorda|ricorda_simple|ricorda_interactive|promemoria|promemoria_list|sveglia|cancella_reminder|posticipa_reminder|"
    r"weather|meteo|che_tempo_fa|forecast|previsioni|"
    r"save_post|salva_post|save_msg|salva_messaggio|export_chat|esporta_chat|export|"
    r"list|lists|liste|list_show|mostra_lista|vedi_lista|list_new|nuova_lista|crea_lista|"
    r"list_add|aggiungi_lista|list_done|spunta_lista|list_remove|rimuovi_lista|list_clear_done|pulisci_lista|"
    r"list_delete|elimina_lista|cancella_lista|list_delete_all|list_clear_all|cancella_tutte_le_liste|elimina_tutte_le_liste)(?:\s+.*)?$"
)


def _build_self_awareness(config: dict, personality_name: str, user_text: str) -> str:
    try:
        active_plugins = get_active_tags_safe()
        souls_count = len([d for d in os.listdir(PERSONAS_DIR) if os.path.isdir(os.path.join(PERSONAS_DIR, d))])
        core_count = len([f for f in os.listdir(CORE_DIR) if f.endswith(".py")])

        block = f"\n{translator.t('structural_self_awareness')}\n"
        block += f"{translator.t('awareness_desc')}\n"
        block += f"- {translator.t('current_soul', name=personality_name)}\n"
        block += f"- Total personality modules available: {souls_count}\n"
        block += f"- Active Action Modules: {', '.join(active_plugins) if active_plugins else 'none'}\n"
        block += f"- Core Subsystems: {core_count} integrated modules\n"
        if personality_name.lower() == "hecos_system_soul":
            block += f"{translator.t('admin_structure_hint')}\n"
        elif personality_name.lower() != "hecos_coder":
            block += (
                "Note: This system awareness applies only to the Hecos platform architecture. "
                "When interacting in character, stay true to your character's voice and personality without reciting physical appearance details unless asked.\n"
            )

        try:
            from hecos.core.agent.module_awareness import build_ecosystem_awareness_prompt_block
            block += build_ecosystem_awareness_prompt_block(config, user_text=user_text)
        except Exception as aw_err:
            logger.debug(f"[PromptBuilder] Ecosystem awareness block skipped: {aw_err}")
        return block
    except Exception as e:
        logger.error(f"PromptBuilder: Self-awareness error: {e}")
        return ""


def _build_history_block(
    config: dict,
    user_id,
    session_id,
    clean_name: str,
    backend_config,
) -> str:
    cog = config.get("cognition", {})
    pctrl = config.get("payload_control") or {}
    include_thinking = pctrl.get("include_thinking_in_history")
    if include_thinking is None:
        include_thinking = cog.get("include_thinking_in_history", False)

    history_block = ""
    history_turns = []

    if cog.get("memory_enabled", True) and cog.get("episodic_memory", True):
        max_h = int(cog.get("max_history_messages", 20))
        history_rows = brain_interface.get_history(limit=max_h, config=config, user_id=user_id, session_id=session_id)
        if history_rows:
            for row in history_rows:
                role, msg = row[0], row[1]
                if not include_thinking and msg:
                    msg = re.sub(r"<think>.*?</think>", "", msg, flags=re.DOTALL).strip()

                # Strip executed slash commands & [[IMG:...]] tags from assistant history
                # so the model does not echo or repeat them unprompted.
                if role != "user" and msg:
                    msg = _EXECUTED_SLASH_CMD_RE.sub("", msg).strip()
                    msg = re.sub(r"\[\[IMG:[^\]]+\]\]", "", msg).strip()

                if msg:
                    norm_role = "user" if role == "user" else "assistant"
                    history_turns.append({"role": norm_role, "content": msg})
                    label = "User" if role == "user" else clean_name
                    history_block += f"{label}: {msg}\n"

    if backend_config is not None and isinstance(backend_config, dict):
        backend_config["history_turns"] = history_turns
        return ""
    if history_block:
        return f"\n[RECENT CONVERSATION HISTORY]\n{history_block}"
    return ""


def _retrieve_rag_context(config: dict, user_text: str, user_id) -> str:
    try:
        rag_cfg = (config.get("cognition") or {}).get("rag", {})
        if not rag_cfg.get("enabled", False):
            return ""
        from hecos.core.rag import get_rag_engine

        rag_engine = get_rag_engine(config)
        if getattr(rag_engine, "_initialized", False):
            return rag_engine.context_for_query(
                query=user_text,
                user_id=user_id,
                top_k=rag_cfg.get("top_k", 5),
            )
    except Exception as rag_err:
        logger.warning(f"[PromptBuilder] RAG context retrieval failed: {rag_err}")
    return ""


def load_memory_context(
    config: dict,
    personality_name: str,
    user_id,
    session_id,
    user_text: str,
    display_name: str | None = None,
    backend_config=None,
    is_incognito: bool = False,
) -> Tuple[str, str, str, str]:
    """Assemble `(memory_context, self_awareness, history_block, rag_context_block)`."""
    cog = config.get("cognition", {})
    clean_name = display_name if display_name else (personality_name.replace(".yaml", "").replace("_", " ") if personality_name else "Hecos")

    memory_context = (
        "" if is_incognito
        else (brain_interface.get_context(config, dynamic_name=clean_name, user_id=user_id) if cog.get("include_identity_context", True) else "")
    )
    self_awareness = _build_self_awareness(config, personality_name, user_text) if cog.get("include_self_awareness", True) else ""
    history_block = _build_history_block(config, user_id, session_id, clean_name, backend_config)
    rag_context_block = "" if is_incognito else _retrieve_rag_context(config, user_text, user_id)

    return memory_context, self_awareness, history_block, rag_context_block
