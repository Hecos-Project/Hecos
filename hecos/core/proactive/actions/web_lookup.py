"""
hecos/core/proactive/actions/web_lookup.py
Whitelisted targeted web search & native weather context provider for Proactive Companion events
(e.g., local weather alerts, open pharmacies, calm anti-scam tips, uplifting news).
- For weather queries, prefers Hecos's installed `weather_pro` module (Open-Meteo + Nominatim)
  for clean, accurate, TTS-safe localized forecasts.
- Falls back cleanly to Hecos NetSearch with strict Markdown/image-URL stripping so raw
  `###`, `**`, `ddgs:images`, or `https://` noise is never spoken aloud.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.proactive.failover import is_network_offline

_WEATHER_QUERY_RE = re.compile(r"\b(weather|forecast|meteo|previsioni|clima|tiempo)\b", re.IGNORECASE)
_MD_LINK_RE = re.compile(r"\[([^\]]{1,160})\]\((https?://[^\s)]+)\)")
_BARE_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def _resolve_user_city() -> str:
    try:
        from hecos.core.auth.auth_manager import auth_mgr
        prof = auth_mgr.get_profile("admin") or {}
        city = str(prof.get("city") or "").strip()
        if city:
            return city
    except Exception:
        pass
    return ""


def _render_query(raw_query: str, user_label: str, user_city: str) -> str:
    q = str(raw_query or "").strip()
    if not q:
        return ""
    replacements = {
        "{user_city}": user_city or "",
        "{city}": user_city or "",
        "{user}": user_label or "Admin",
        "{today}": datetime.now().strftime("%Y-%m-%d"),
    }
    for k, v in replacements.items():
        q = q.replace(k, v)
    return " ".join(q.split()).strip()


def _try_native_weather_pro(city: str, lang_code: str) -> Optional[Dict[str, Any]]:
    """Use installed `weather_pro` HPM module for clean, structured, TTS-safe weather facts."""
    try:
        from hecos.hpm.weather_pro.main import get_weather_data, tools as wp_tools
    except Exception:
        return None

    try:
        data = get_weather_data(city or "", days=2)
        if not isinstance(data, dict) or data.get("error"):
            return None

        cur = data.get("current") or {}
        units = data.get("current_units") or {}
        daily = data.get("daily") or {}
        loc = str(data.get("location") or city or "").strip()
        temp = cur.get("temperature_2m")
        apparent = cur.get("apparent_temperature")
        temp_u = str(units.get("temperature_2m") or "°C")
        wind = cur.get("wind_speed_10m")
        wind_u = str(units.get("wind_speed_10m") or "km/h")
        humidity = cur.get("relative_humidity_2m")
        wcode = cur.get("weather_code", 0)
        desc = ""
        if hasattr(wp_tools, "_wmo_description"):
            desc = str(wp_tools._wmo_description(wcode) or "").strip()

        tmax = (daily.get("temperature_2m_max") or [None])[0]
        tmin = (daily.get("temperature_2m_min") or [None])[0]
        rain_p = (daily.get("precipitation_probability_max") or [None])[0]

        if lang_code == "it":
            parts = [f"A {loc}" if loc else "Meteo attuale"]
            if temp is not None:
                t_txt = f"{round(float(temp))} {temp_u}"
                if apparent is not None:
                    t_txt += f" (percepiti {round(float(apparent))} {temp_u})"
                parts.append(t_txt)
            if desc:
                parts.append(desc)
            today_bits = []
            if tmin is not None and tmax is not None:
                today_bits.append(f"min {round(float(tmin))} / max {round(float(tmax))} {temp_u}")
            if rain_p is not None:
                today_bits.append(f"pioggia {int(rain_p)}%")
            if wind is not None:
                today_bits.append(f"vento {round(float(wind))} {wind_u}")
            summary = ", ".join(parts) + ("." if not today_bits else f". Oggi: {', '.join(today_bits)}.")
        elif lang_code == "es":
            parts = [f"En {loc}" if loc else "Clima actual"]
            if temp is not None:
                parts.append(f"{round(float(temp))} {temp_u}")
            if desc:
                parts.append(desc)
            today_bits = []
            if tmin is not None and tmax is not None:
                today_bits.append(f"mín {round(float(tmin))} / máx {round(float(tmax))} {temp_u}")
            if rain_p is not None:
                today_bits.append(f"lluvia {int(rain_p)}%")
            summary = ", ".join(parts) + ("." if not today_bits else f". Hoy: {', '.join(today_bits)}.")
        else:
            parts = [f"In {loc}" if loc else "Current weather"]
            if temp is not None:
                t_txt = f"{round(float(temp))}{temp_u}"
                if apparent is not None:
                    t_txt += f" (feels like {round(float(apparent))}{temp_u})"
                parts.append(t_txt)
            if desc:
                parts.append(desc)
            today_bits = []
            if tmin is not None and tmax is not None:
                today_bits.append(f"low {round(float(tmin))} / high {round(float(tmax))}{temp_u}")
            if rain_p is not None:
                today_bits.append(f"rain chance {int(rain_p)}%")
            if wind is not None:
                today_bits.append(f"wind {round(float(wind))} {wind_u}")
            summary = ", ".join(parts) + ("." if not today_bits else f". Today: {', '.join(today_bits)}.")

        logger.info(f"[PROACTIVE:ACTION] Weather resolved natively via weather_pro for '{loc}'.")
        return {
            "action_summary": summary,
            "weather_location": loc,
            "weather_temp": temp,
            "weather_temp_min": tmin,
            "weather_temp_max": tmax,
            "weather_rain_prob": rain_p,
            "weather_humidity": humidity,
            "weather_condition": desc,
            "web_status": "weather_pro",
            "user_city": loc or city,
        }
    except Exception as exc:
        logger.debug(f"[PROACTIVE:ACTION] weather_pro lookup skipped ({exc}); falling back to web search.")
        return None


def _sanitize_web_search_output(raw_out: str) -> str:
    """
    Strip NetSearch Markdown wrappers (`###`, `**`, `[title](url)`), image-only DDGS
    results (`ddgs:images`, `Media URL:`), and raw URLs so spoken proactive text is clean.
    """
    raw = str(raw_out or "").strip()
    if not raw:
        return ""

    kept_lines: List[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s:
            continue
        low = s.lower()
        # Drop search header banners and image-only entries that contain zero text facts
        if low.startswith("### ") or "clear web search results:" in low:
            continue
        if "ddgs:images" in low or low.startswith("> image (") or "media url:" in low:
            continue
        # Convert [Title](url) -> Title, remove bare URLs and Markdown syntax
        s = _MD_LINK_RE.sub(r"\1", s)
        s = _BARE_URL_RE.sub("", s)
        s = re.sub(r"^\[\d+\]\s*", "", s)
        s = re.sub(r"^>+\s*", "", s)
        s = s.replace("**", "").replace("__", "").replace("`", "")
        s = re.sub(r"\([^)]*ddgs[^)]*\)", "", s, flags=re.IGNORECASE)
        s = " ".join(s.split()).strip(" -—·:")
        if len(s) >= 8:
            kept_lines.append(s)

    cleaned = " · ".join(kept_lines[:6]).strip()
    if len(cleaned) > 650:
        cleaned = cleaned[:650].rsplit(" ", 1)[0].rstrip(",;:-—") + "..."
    return cleaned


def run_targeted_web_lookup(
    raw_query: str,
    *,
    user_label: str = "Admin",
    lang: str = "en",
    max_results: int = 3,
    summary_goal: str = "",
    force_offline: Optional[bool] = None,
    search_fn: Optional[Callable[[str, int], str]] = None,
) -> Dict[str, Any]:
    """
    Execute a bounded, safe lookup (preferring native `weather_pro` for weather queries,
    otherwise Hecos NetSearch) and return concise, TTS-clean facts. Never raises.
    """
    lang_code = str(lang or "en").lower()[:2]
    user_city = _resolve_user_city()
    query = _render_query(raw_query, user_label, user_city)
    if not query:
        return {"action_summary": "", "web_query": "", "web_status": "empty_query"}

    offline = is_network_offline() if force_offline is None else bool(force_offline)
    if offline:
        msg = {
            "it": "Ricerca online non disponibile in modalità offline.",
            "es": "Búsqueda web no disponible en modo sin conexión.",
        }.get(lang_code, "Live web lookup unavailable while offline.")
        return {
            "action_summary": msg,
            "web_query": query,
            "web_status": "offline",
            "user_city": user_city,
        }

    # 1. Native Weather Pro fast path for weather queries (accurate Open-Meteo data, zero search noise)
    if search_fn is None and _WEATHER_QUERY_RE.search(query):
        wp_res = _try_native_weather_pro(user_city, lang_code)
        if wp_res is not None:
            wp_res["web_query"] = query
            wp_res["web_goal"] = summary_goal
            return wp_res

    try:
        raw_out = ""
        if search_fn is not None:
            raw_out = str(search_fn(query, max_results) or "")
        else:
            from hecos.modules.net_search.search.tools import SearchTools
            tools = SearchTools()
            if hasattr(tools, "web_search"):
                raw_out = str(tools.web_search(query=query, max_results=max(1, min(5, int(max_results)))) or "")

        cleaned = _sanitize_web_search_output(raw_out)

        if not cleaned:
            fallback = {
                "it": f"Nessun risultato testuale immediato trovato per '{query}'.",
                "es": f"Sin resultados de texto inmediatos para '{query}'.",
            }.get(lang_code, f"No immediate text results found for '{query}'.")
            return {
                "action_summary": fallback,
                "web_query": query,
                "web_status": "no_results",
                "user_city": user_city,
            }

        logger.info(f"[PROACTIVE:ACTION] Targeted web search '{query}' returned {len(cleaned)} clean chars.")
        return {
            "action_summary": cleaned,
            "web_query": query,
            "web_goal": summary_goal,
            "web_status": "ok",
            "user_city": user_city,
        }
    except Exception as exc:
        logger.debug(f"[PROACTIVE:ACTION] Targeted web search skipped/failed for '{query}': {exc}")
        fallback = {
            "it": "Ricerca rapida in rete temporaneamente non disponibile.",
            "es": "Búsqueda web rápida temporalmente no disponible.",
        }.get(lang_code, "Quick web lookup temporarily unavailable.")
        return {
            "action_summary": fallback,
            "web_query": query,
            "web_status": "error",
            "user_city": user_city,
        }
