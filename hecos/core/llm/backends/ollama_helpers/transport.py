"""
MODULE: hecos/core/llm/backends/ollama_helpers/transport.py
PURPOSE: Cancellable HTTP/HTTPS transport and NDJSON streaming helpers for direct Ollama calls.
"""

from __future__ import annotations

import http.client
import json
import select
import socket
import struct
import threading
import time
import urllib.parse
from typing import Any, Callable, Dict, Optional
import requests

from hecos.core.logging.logger import error as zlog_error


class OllamaAbortedError(RuntimeError):
    """Raised internally when the active turn's cancel_event interrupts an Ollama HTTP call."""


_OllamaAbortedError = OllamaAbortedError


def resolve_active_cancel_event() -> Optional[threading.Event]:
    """Return the active trace session's cancellation event, if any."""
    try:
        from hecos.core.agent.trace_session import get_active_session

        sess = get_active_session()
        if sess is not None:
            return getattr(sess, "cancel_event", None)
    except Exception:
        pass
    return None


def emit_streaming_heartbeat() -> None:
    """Keep WebUI inference watchdog alive while tokens stream from slow local models."""
    try:
        from hecos.core.agent.trace_session import get_active_session

        sess = get_active_session()
        if sess is not None and sess.trace_callback is not None:
            sess.trace_callback({"type": "heartbeat"}, "debug")
    except Exception:
        pass


def _abort_http_connection(conn: http.client.HTTPConnection) -> None:
    """Force-close underlying TCP socket and HTTP connection immediately."""
    sock = getattr(conn, "sock", None)
    if sock is not None:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        except Exception:
            pass
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass
    try:
        conn.close()
    except Exception:
        pass


def _await_socket_readable(
    sock,
    deadline_ts: float,
    eff_event: Optional[threading.Event],
    abort_fn: Callable[[], None],
    timeout_label: float,
    phase_label: str = "response",
) -> None:
    """Poll socket readability cleanly while honouring cancel_event and absolute deadline."""
    while True:
        if eff_event is not None and eff_event.is_set():
            abort_fn()
            raise OllamaAbortedError(f"Turn cancelled while awaiting Ollama {phase_label}")
        if sock is None:
            return
        if hasattr(sock, "pending") and sock.pending() > 0:
            return
        remaining = deadline_ts - time.monotonic()
        if remaining <= 0:
            raise requests.Timeout(f"Read timed out after {timeout_label}s")
        wait_slice = min(0.15, remaining) if eff_event is not None else min(1.0, remaining)
        try:
            readable, _, _ = select.select([sock], [], [], wait_slice)
        except (ValueError, OSError):
            if eff_event is not None and eff_event.is_set():
                raise OllamaAbortedError("Ollama socket aborted")
            return
        if readable:
            return


def _open_cancellable_connection(
    url: str,
    timeout: float,
    eff_event: Optional[threading.Event],
):
    """Parse HTTP(S) URL, connect socket, and attach abort hook if cancel_event is active."""
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(host, port, timeout=timeout)

    def _abort_conn() -> None:
        _abort_http_connection(conn)

    hook_registered = False
    conn.connect()
    if eff_event is not None:
        from hecos.core.agent.turn_control import register_abort_hook

        hook_registered = register_abort_hook(eff_event, _abort_conn)
        if eff_event.is_set():
            raise OllamaAbortedError("Turn cancelled during Ollama connect")

    return conn, path, _abort_conn, hook_registered


def _cleanup_connection(
    conn: http.client.HTTPConnection,
    eff_event: Optional[threading.Event],
    abort_fn: Callable[[], None],
    hook_registered: bool,
) -> None:
    """Unregister abort hook and close HTTP connection."""
    if hook_registered and eff_event is not None:
        try:
            from hecos.core.agent.turn_control import unregister_abort_hook

            unregister_abort_hook(eff_event, abort_fn)
        except Exception:
            pass
    try:
        conn.close()
    except Exception:
        pass


def _translate_network_error(
    exc: Exception,
    eff_event: Optional[threading.Event],
    abort_msg: str,
) -> Exception:
    """Map socket/HTTP errors to OllamaAbortedError, requests.Timeout, or ConnectionError."""
    if eff_event is not None and eff_event.is_set():
        return OllamaAbortedError(abort_msg)
    if isinstance(exc, requests.Timeout):
        return exc
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return requests.Timeout(str(exc))
    if "timed out" in str(exc).lower() or "timeout" in str(exc).lower():
        return requests.Timeout(str(exc))
    return requests.ConnectionError(str(exc))


def post_json_cancellable(
    url: str,
    payload: Dict[str, Any],
    *,
    timeout: float = 900.0,
    cancel_event: Optional[threading.Event] = None,
) -> Dict[str, Any]:
    """
    POST JSON to Ollama using a cancellable socket so clicking Stop or starting a new turn
    immediately terminates both the blocked Python wait and the Ollama server context.
    """
    eff_event = cancel_event or resolve_active_cancel_event()
    if eff_event is not None and eff_event.is_set():
        raise OllamaAbortedError("Turn cancelled before sending Ollama request")

    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        resp = requests.post(url, json=payload, timeout=timeout)
        resp.raise_for_status()
        return resp.json()

    conn = None
    hook_registered = False
    abort_fn = lambda: None
    try:
        conn, path, abort_fn, hook_registered = _open_cancellable_connection(url, timeout, eff_event)
        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Content-Length": str(len(body_bytes)),
        }
        conn.request("POST", path, body=body_bytes, headers=headers)

        # Wait interruptibly BEFORE HTTPResponse creates a buffered socket reader (_io_refs += 1),
        # so Windows closesocket() executes immediately without blocking in C recv().
        if eff_event is not None:
            _await_socket_readable(
                getattr(conn, "sock", None),
                time.monotonic() + float(timeout or 900.0),
                eff_event,
                abort_fn,
                float(timeout or 900.0),
                phase_label="response",
            )

        resp = conn.getresponse()
        raw_text = resp.read().decode("utf-8", errors="replace")

        if eff_event is not None and eff_event.is_set():
            raise OllamaAbortedError("Turn cancelled while awaiting Ollama response")

        if resp.status >= 400:
            zlog_error(f"[OLLAMA-DIRECT] HTTP {resp.status} for {path}: {raw_text[:500]}")
            raise requests.HTTPError(f"{resp.status} Server Error: {resp.reason} for url: {url}")

        return json.loads(raw_text) if raw_text.strip() else {}
    except (OllamaAbortedError, requests.HTTPError):
        raise
    except (TimeoutError, socket.timeout, requests.Timeout, OSError, http.client.HTTPException) as exc:
        raise _translate_network_error(exc, eff_event, "Ollama request aborted by user/new turn") from exc
    finally:
        if conn is not None:
            _cleanup_connection(conn, eff_event, abort_fn, hook_registered)


def post_ollama_chat_stream_cancellable(
    url: str,
    payload: Dict[str, Any],
    *,
    timeout: float = 900.0,
    cancel_event: Optional[threading.Event] = None,
) -> Dict[str, Any]:
    """
    POST JSON to Ollama `/api/chat` with `stream=True` (NDJSON) and cancellable sockets.
    Streaming avoids premature read timeouts during long CPU/GPU generations while letting
    the Stop button abort active requests within ~0.15s and resetting the inference watchdog.
    """
    eff_event = cancel_event or resolve_active_cancel_event()
    if eff_event is not None and eff_event.is_set():
        raise OllamaAbortedError("Turn cancelled before sending Ollama request")

    stream_payload = dict(payload)
    stream_payload["stream"] = True

    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return post_json_cancellable(url, {**stream_payload, "stream": False}, timeout=timeout, cancel_event=eff_event)

    base_timeout = float(timeout or 900.0)
    conn = None
    hook_registered = False
    abort_fn = lambda: None
    try:
        conn, path, abort_fn, hook_registered = _open_cancellable_connection(url, base_timeout, eff_event)
        body_bytes = json.dumps(stream_payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/x-ndjson, application/json",
            "Content-Length": str(len(body_bytes)),
        }
        conn.request("POST", path, body=body_bytes, headers=headers)

        t_start = time.monotonic()
        _await_socket_readable(
            getattr(conn, "sock", None),
            t_start + base_timeout,
            eff_event,
            abort_fn,
            base_timeout,
            phase_label="stream",
        )

        resp = conn.getresponse()
        if resp.status >= 400:
            raw_err = resp.read().decode("utf-8", errors="replace")
            zlog_error(f"[OLLAMA-DIRECT] HTTP {resp.status} for {path}: {raw_err[:500]}")
            raise requests.HTTPError(f"{resp.status} Server Error: {resp.reason} for url: {url}")

        emit_streaming_heartbeat()
        last_hb = time.monotonic()

        chunk_timeout = base_timeout
        overall_deadline = t_start + max(base_timeout * 3.0, 2700.0) if base_timeout >= 120.0 else t_start + base_timeout * 2.0
        sock_after = getattr(conn, "sock", None)
        if sock_after is not None:
            try:
                sock_after.settimeout(chunk_timeout)
            except Exception:
                pass

        role = "assistant"
        content_parts = []
        thinking_parts = []
        tool_calls = []
        done = False
        done_reason: Optional[str] = None
        prompt_eval_count = 0
        eval_count = 0

        while True:
            if eff_event is not None and eff_event.is_set():
                abort_fn()
                raise OllamaAbortedError("Turn cancelled during Ollama stream")

            fp = getattr(resp, "fp", None)
            has_buf = bool(fp is not None and hasattr(fp, "peek") and fp.peek(1))
            if not has_buf:
                now = time.monotonic()
                chunk_deadline = min(now + chunk_timeout, overall_deadline)
                _await_socket_readable(
                    getattr(conn, "sock", None),
                    chunk_deadline,
                    eff_event,
                    abort_fn,
                    base_timeout,
                    phase_label="stream",
                )

            raw_line = resp.readline()
            if not raw_line:
                break
            line_str = raw_line.decode("utf-8", errors="replace").strip()
            if not line_str:
                continue

            chunk = json.loads(line_str)
            if isinstance(chunk, dict) and chunk.get("error"):
                raise RuntimeError(f"Ollama API error: {chunk.get('error')}")

            msg = chunk.get("message") or {}
            if isinstance(msg, dict):
                if msg.get("role"):
                    role = str(msg["role"])
                c_piece = msg.get("content")
                if c_piece:
                    content_parts.append(str(c_piece))
                t_piece = msg.get("thinking") or msg.get("reasoning") or msg.get("reasoning_content")
                if t_piece:
                    thinking_parts.append(str(t_piece))
                tcs = msg.get("tool_calls")
                if isinstance(tcs, list) and tcs:
                    tool_calls.extend(tcs)

            if chunk.get("prompt_eval_count"):
                prompt_eval_count = int(chunk.get("prompt_eval_count") or 0)
            if chunk.get("eval_count"):
                eval_count = int(chunk.get("eval_count") or 0)

            now = time.monotonic()
            if now - last_hb >= 4.0:
                emit_streaming_heartbeat()
                last_hb = now

            if chunk.get("done"):
                done = True
                done_reason = chunk.get("done_reason")
                break

        msg_out: Dict[str, Any] = {"role": role, "content": "".join(content_parts)}
        if thinking_parts:
            msg_out["thinking"] = "".join(thinking_parts)
        if tool_calls:
            msg_out["tool_calls"] = tool_calls

        return {
            "message": msg_out,
            "done": done,
            "done_reason": done_reason,
            "prompt_eval_count": prompt_eval_count,
            "eval_count": eval_count,
        }
    except (OllamaAbortedError, requests.HTTPError):
        raise
    except (TimeoutError, socket.timeout, requests.Timeout, OSError, http.client.HTTPException) as exc:
        raise _translate_network_error(exc, eff_event, "Ollama stream aborted by user/new turn") from exc
    finally:
        if conn is not None:
            _cleanup_connection(conn, eff_event, abort_fn, hook_registered)
