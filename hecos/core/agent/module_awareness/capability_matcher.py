"""
hecos/core/agent/module_awareness/capability_matcher.py
Fast, zero-LLM multilingual intent & capability matcher across installed,
disabled, and remote-repository Hecos packages.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

# Multilingual (EN / IT / ES) domain synonym groups so natural queries like
# "controlla il mio IP", "leggi questo pdf", or "mandami una mail" match
# English/Italian package manifests deterministically in < 2ms.
_SYNONYM_GROUPS: List[Set[str]] = [
    {"ip", "network", "rete", "dns", "ping", "lan", "arp", "wifi", "proxy", "vpn", "sys_net", "sysnet", "connessione"},
    {"weather", "meteo", "forecast", "temperature", "pioggia", "previsioni", "clima", "weather_pro"},
    {"mail", "email", "posta", "smtp", "imap", "inbox", "newsletter"},
    {"messenger", "telegram", "whatsapp", "discord", "chat", "messaggio", "messaggi"},
    {"contact", "contacts", "rubrica", "contatti", "indirizzo", "telefono", "phonebook"},
    {"calendar", "calendario", "event", "events", "appuntamento", "appuntamenti", "agenda", "schedule"},
    {"reminder", "promemoria", "sveglia", "alarm", "timer", "alert", "ricordami"},
    {"list", "lists", "todo", "spesa", "groceries", "checklist", "lista", "liste"},
    {"pdf", "docx", "document", "reader", "leggi", "lettura", "ebook", "markdown", "document_reader", "docreader"},
    {"document_maker", "write_doc", "report", "fotoromanzo", "impaginazione", "crea_documento"},
    {"drive", "file", "files", "explorer", "monaco", "editor", "cartelle"},
    {"image", "images", "photo", "draw", "picture", "immagine", "immagini", "disegna", "foto", "image_gen", "swarmui"},
    {"voice", "tts", "timbre", "clone", "clonazione", "fish", "kokoro", "voce", "voice_forge", "audio"},
    {"music", "player", "playlist", "mp3", "radio", "musica", "canzone", "media_player"},
    {"webcam", "camera", "snapshot", "screenshot", "schermo", "fotocamera", "scatta"},
    {"mouse", "keyboard", "click", "window", "ocr", "tastiera", "finestra", "automazione", "pc_automation"},
    {"browser", "playwright", "chrome", "cdp", "webpage", "naviga", "sito", "browser_automation"},
    {"search", "osint", "tor", "darkweb", "onion", "searxng", "stream", "ricerca", "net_search"},
    {"backup", "restore", "ripristino", "salvataggio", "global_backup"},
    {"notification", "notifications", "notifica", "notifiche", "avviso", "avvisi"},
    {"map", "maps", "gps", "location", "mappa", "coordinate", "geolocalizzazione"},
    {"mcp", "smithery", "mcp_bridge", "protocol"},
    {"flow", "flows", "workflow", "pipeline", "cron", "automazioni"},
    {"coder", "code", "git", "pytest", "aider", "programmazione", "codice"},
    {"playbook", "playbooks", "coach", "simulation", "simulazione", "addestramento"},
    {"remote", "smartwatch", "webhook", "esp32", "arduino", "remote_triggers", "remote_access_pro"},
    {"telemetry", "cpu", "ram", "vram", "gpu", "hardware", "risorse", "telemetria"},
    {"theme", "themes", "tema", "temi", "grafica", "skin"},
]

_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "can", "you", "how", "check",
    "per", "con", "che", "come", "una", "uno", "gli", "delle", "dello", "della", "dei",
    "mio", "mia", "miei", "puoi", "fammi", "vorrei", "fare", "vedere", "controlla",
    "controllare", "usare", "installa", "pacchetto", "modulo", "plugin", "hecos",
    "system", "sistema", "core", "app", "tool", "tools",
}


def _tokenize(text: str) -> List[str]:
    raw_tokens = re.findall(r"[a-z0-9_]{2,}", (text or "").lower())
    return [t for t in raw_tokens if t not in _STOPWORDS]


def _expand_query_tokens(tokens: List[str]) -> Tuple[Set[str], Set[str]]:
    """Return `(direct_tokens, synonym_expanded_tokens)`."""
    direct = set(tokens)
    expanded: Set[str] = set()
    for tok in direct:
        for grp in _SYNONYM_GROUPS:
            if tok in grp or any(len(tok) >= 4 and (tok in g or g in tok) for g in grp):
                expanded.update(grp)
    expanded -= direct
    return direct, expanded


def score_package_match(pkg: Dict[str, Any], raw_query: str) -> float:
    """Compute relevance score >= 0 for a package entry against `raw_query`."""
    q_clean = (raw_query or "").strip().lower()
    if not q_clean:
        return 1.0

    pid = str(pkg.get("id") or "").lower()
    pname = str(pkg.get("name") or "").lower()
    ptag = str(pkg.get("tag") or "").lower()
    pdesc = str(pkg.get("description") or "").lower()
    cap = pkg.get("capabilities") or {}
    tools_str = " ".join(str(x).lower() for x in (cap.get("llm_tools") or []))
    cmds_str = " ".join(str(x).lower() for x in (cap.get("slash_commands") or []))
    notes_str = str(cap.get("notes") or "").lower()
    tags_str = " ".join(str(x).lower() for x in (pkg.get("tags") or []))

    score = 0.0

    # Exact or substring ID / tag / name match
    if q_clean == pid or q_clean == ptag or q_clean == pname:
        score += 120.0
    elif q_clean in pid or q_clean in pname or q_clean in ptag:
        score += 65.0
    elif len(q_clean) >= 4 and q_clean in f"{pdesc} {tools_str} {notes_str}":
        score += 35.0

    q_tokens = _tokenize(q_clean)
    if not q_tokens and q_clean:
        q_tokens = [q_clean]

    direct_tokens, syn_tokens = _expand_query_tokens(q_tokens)

    hay_high = f"{pid} {pname} {ptag} {tools_str} {cmds_str} {tags_str}"
    hay_body = f"{pdesc} {notes_str}"

    for tok in direct_tokens:
        if re.search(rf"\b{re.escape(tok)}\b", hay_high):
            score += 28.0
        elif tok in hay_high:
            score += 16.0
        if re.search(rf"\b{re.escape(tok)}\b", hay_body):
            score += 14.0
        elif len(tok) >= 4 and tok in hay_body:
            score += 7.0

    for syn in syn_tokens:
        if re.search(rf"\b{re.escape(syn)}\b", hay_high):
            score += 12.0
        elif re.search(rf"\b{re.escape(syn)}\b", hay_body):
            score += 6.0

    return score


def search_ecosystem_packages(
    snapshot: Dict[str, Any],
    query: str,
    *,
    include_core_builtins: bool = True,
    repo_filter: str = "",
    type_filter: str = "",
    status_filter: str = "all",
    limit: int = 12,
) -> List[Dict[str, Any]]:
    """
    Search across HPM packages (active, disabled, available in any repo) and optionally
    Core built-in modules, returning ranked matches with `_match_score`.
    """
    candidates: List[Dict[str, Any]] = list(snapshot.get("packages") or [])
    if include_core_builtins:
        candidates.extend(snapshot.get("core_builtins") or [])

    r_filt = (repo_filter or "").strip().lower()
    t_filt = (type_filter or "").strip().lower()
    s_filt = (status_filter or "all").strip().lower()

    results: List[Dict[str, Any]] = []
    for pkg in candidates:
        status = str(pkg.get("status") or "")
        if s_filt not in ("", "all"):
            if s_filt == "installed" and not pkg.get("installed"):
                continue
            elif s_filt in ("available", "uninstalled", "not_installed") and pkg.get("installed"):
                continue
            elif s_filt == "disabled" and status != "installed_disabled":
                continue
            elif s_filt == "active" and status != "active":
                continue
            elif s_filt == "updates" and not pkg.get("update_available"):
                continue

        if t_filt and str(pkg.get("type") or "").lower() != t_filt:
            continue

        if r_filt and r_filt != "all":
            repos_lower = [str(r).lower() for r in (pkg.get("available_in_repos") or [])]
            r_name = str(pkg.get("repo_name") or "").lower()
            r_url = str(pkg.get("repo_url") or "").lower()
            if r_filt not in r_name and r_filt not in r_url and not any(r_filt in rl for rl in repos_lower):
                continue

        sc = score_package_match(pkg, query)
        if sc > 0:
            item = dict(pkg)
            item["_match_score"] = round(sc, 1)
            results.append(item)

    results.sort(key=lambda x: (-float(x.get("_match_score") or 0.0), str(x.get("name") or "").lower()))
    return results[: max(1, int(limit or 12))]


def find_package_by_id_or_tag(
    snapshot: Dict[str, Any],
    identifier: str,
    repo_filter: str = "",
) -> Optional[Dict[str, Any]]:
    """Find an exact package by `id`, `tag`, or `name` (case-insensitive)."""
    needle = (identifier or "").strip().lower()
    if not needle:
        return None
    needle_norm = needle.replace("-", "_")
    if needle_norm.startswith("hpm_"):
        needle_alt = needle_norm[4:]
    else:
        needle_alt = needle_norm

    pool: List[Dict[str, Any]] = list(snapshot.get("packages") or []) + list(snapshot.get("core_builtins") or [])
    r_filt = (repo_filter or "").strip().lower()

    for pkg in pool:
        if r_filt and r_filt != "all":
            repos_l = [str(r).lower() for r in (pkg.get("available_in_repos") or [])]
            if r_filt not in str(pkg.get("repo_name") or "").lower() and not any(r_filt in rl for rl in repos_l):
                continue
        pid = str(pkg.get("id") or "").lower()
        ptag = str(pkg.get("tag") or "").lower()
        pname = str(pkg.get("name") or "").lower()
        if needle in (pid, ptag, pname) or needle_norm in (pid, ptag) or needle_alt in (pid, ptag):
            return pkg
    return None
