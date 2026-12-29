"""
hecos/core/proactive/journal_export.py
Official Audit Log exporters for Hecos Proactive & System Event Journal.
Supports printable HTML report (Save as PDF via browser print), Excel-safe CSV,
and structured JSON — all stamped with a SHA-256 integrity fingerprint.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
from datetime import datetime
from typing import Any, Dict, List, Optional


def compute_entries_sha256(entries: List[Dict[str, Any]]) -> str:
    """Compute a deterministic SHA-256 digest over exported journal entries."""
    canonical = json.dumps(
        [
            {
                "event_id": e.get("event_id", ""),
                "created_at": e.get("created_at", ""),
                "event_type": e.get("event_type", ""),
                "source": e.get("source", ""),
                "severity": e.get("severity", ""),
                "status": e.get("status", ""),
                "reason": e.get("reason", ""),
                "delivered_text": e.get("delivered_text", ""),
                "channels": e.get("channels", []),
                "payload": e.get("payload", {}),
            }
            for e in entries
        ],
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_export_metadata(
    entries: List[Dict[str, Any]],
    *,
    retention: str = "3_months",
    filters: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    counts: Dict[str, int] = {"total": len(entries), "info": 0, "warning": 0, "error": 0, "critical": 0}
    status_counts: Dict[str, int] = {"delivered": 0, "suppressed": 0, "audit": 0, "error": 0}
    for e in entries:
        sev = str(e.get("severity") or "info").lower()
        if sev in counts:
            counts[sev] += 1
        st = str(e.get("status") or "delivered").lower()
        if st in status_counts:
            status_counts[st] += 1
    return {
        "document_title": "Hecos Official System & Proactive Event Audit Report",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "retention_policy": retention,
        "filters": dict(filters or {}),
        "summary": counts,
        "status_summary": status_counts,
        "sha256": compute_entries_sha256(entries),
    }


def render_journal_json(
    entries: List[Dict[str, Any]],
    *,
    retention: str = "3_months",
    filters: Optional[Dict[str, Any]] = None,
) -> str:
    doc = {
        "metadata": build_export_metadata(entries, retention=retention, filters=filters),
        "entries": entries,
    }
    return json.dumps(doc, indent=2, ensure_ascii=False, default=str)


def render_journal_csv(entries: List[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    # UTF-8 BOM makes Excel open accented Italian characters cleanly
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow([
        "Timestamp",
        "Event ID",
        "Event Type",
        "Source",
        "Severity",
        "Status",
        "Reason",
        "Channels",
        "Message / Detail",
        "Payload JSON",
    ])
    for e in entries:
        writer.writerow([
            e.get("created_at", ""),
            e.get("event_id", ""),
            e.get("event_type", ""),
            e.get("source", ""),
            e.get("severity", ""),
            e.get("status", ""),
            e.get("reason", ""),
            ", ".join(str(c) for c in (e.get("channels") or [])),
            str(e.get("delivered_text") or "").replace("\r\n", " ").replace("\n", " "),
            json.dumps(e.get("payload") or {}, ensure_ascii=False, default=str),
        ])
    return buf.getvalue()


def _sev_badge_html(sev: str) -> str:
    s = str(sev or "info").lower()
    palette = {
        "critical": ("#fef2f2", "#991b1b", "#ef4444"),
        "error":    ("#fef2f2", "#b91c1c", "#f87171"),
        "warning":  ("#fffbeb", "#92400e", "#f59e0b"),
        "info":     ("#f0f9ff", "#075985", "#38bdf8"),
    }
    bg, fg, bd = palette.get(s, palette["info"])
    return (
        f'<span style="display:inline-block;padding:1px 6px;border-radius:4px;'
        f'font-size:10px;font-weight:700;text-transform:uppercase;'
        f'background:{bg};color:{fg};border:1px solid {bd};">{html.escape(s)}</span>'
    )


def render_journal_html(
    entries: List[Dict[str, Any]],
    *,
    retention: str = "3_months",
    filters: Optional[Dict[str, Any]] = None,
) -> str:
    meta = build_export_metadata(entries, retention=retention, filters=filters)
    summary = meta["summary"]
    filt = meta["filters"]
    filt_parts = []
    if filt.get("date_from"):
        filt_parts.append(f"From: {filt['date_from']}")
    if filt.get("date_to"):
        filt_parts.append(f"To: {filt['date_to']}")
    if filt.get("severity"):
        filt_parts.append(f"Severity: {filt['severity']}")
    if filt.get("status"):
        filt_parts.append(f"Status: {filt['status']}")
    if filt.get("q"):
        filt_parts.append(f'Search: "{filt["q"]}"')
    filt_str = " · ".join(filt_parts) if filt_parts else "All retained records"

    rows_html = []
    for e in entries:
        ts_raw = str(e.get("created_at") or "").replace("T", " ")
        ev_type = html.escape(str(e.get("event_type") or ""))
        source = html.escape(str(e.get("source") or ""))
        status = html.escape(str(e.get("status") or ""))
        reason = html.escape(str(e.get("reason") or ""))
        channels = html.escape(", ".join(str(c) for c in (e.get("channels") or [])))
        text = html.escape(str(e.get("delivered_text") or ""))
        if not text and e.get("payload"):
            text = html.escape(json.dumps(e.get("payload") or {}, ensure_ascii=False, default=str)[:320])
        detail_bits = [b for b in [text, (f"Channels: {channels}" if channels else ""), (f"Reason: {reason}" if reason else "")] if b]
        detail_cell = "<br>".join(detail_bits) if detail_bits else "—"
        rows_html.append(
            "<tr>"
            f'<td class="mono nowrap">{html.escape(ts_raw)}</td>'
            f'<td>{_sev_badge_html(str(e.get("severity") or "info"))}</td>'
            f'<td class="mono">{ev_type}<div class="sub">{source}</div></td>'
            f'<td><span class="st-pill st-{status}">{status}</span></td>'
            f'<td class="detail">{detail_cell}</td>'
            "</tr>"
        )
    table_body = "\n".join(rows_html) if rows_html else '<tr><td colspan="5" style="text-align:center;color:#64748b;padding:24px;">No matching events found for the selected filters.</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(meta["document_title"])}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #0f172a; background: #f8fafc; margin: 0; padding: 24px; font-size: 12px; }}
  .sheet {{ max-width: 1120px; margin: 0 auto; background: #fff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 24px 28px; box-shadow: 0 4px 18px rgba(15,23,42,.06); }}
  .hdr {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; border-bottom: 2px solid #0f172a; padding-bottom: 12px; margin-bottom: 16px; }}
  h1 {{ margin: 0 0 4px; font-size: 18px; letter-spacing: -0.01em; }}
  .meta {{ font-size: 11px; color: #475569; line-height: 1.5; }}
  .kpis {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin-bottom: 16px; }}
  .kpi {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px 10px; background: #f8fafc; }}
  .kpi .lbl {{ font-size: 10px; text-transform: uppercase; color: #64748b; font-weight: 700; }}
  .kpi .val {{ font-size: 18px; font-weight: 700; margin-top: 2px; }}
  table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
  th {{ background: #0f172a; color: #fff; text-align: left; font-size: 10.5px; text-transform: uppercase; letter-spacing: .04em; padding: 7px 8px; }}
  td {{ border-bottom: 1px solid #e2e8f0; padding: 7px 8px; vertical-align: top; word-wrap: break-word; font-size: 11px; }}
  tbody tr:nth-child(even) {{ background: #f8fafc; }}
  .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 10.5px; }}
  .nowrap {{ white-space: nowrap; }}
  .sub {{ font-size: 9.5px; color: #64748b; margin-top: 2px; }}
  .detail {{ font-size: 11px; color: #1e293b; line-height: 1.4; }}
  .st-pill {{ display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 10px; font-weight: 600; background: #e2e8f0; color: #334155; }}
  .st-delivered {{ background: #dcfce7; color: #166534; }}
  .st-audit {{ background: #e0e7ff; color: #3730a3; }}
  .st-suppressed {{ background: #f1f5f9; color: #64748b; }}
  .st-error {{ background: #fee2e2; color: #991b1b; }}
  .footer {{ margin-top: 16px; padding-top: 10px; border-top: 1px solid #cbd5e1; font-size: 10px; color: #475569; word-break: break-all; }}
  .print-btn {{ background: #0284c7; color: #fff; border: none; border-radius: 6px; padding: 8px 14px; font-weight: 600; cursor: pointer; font-size: 12px; white-space: nowrap; }}
  .print-btn:hover {{ background: #0369a1; }}
  @media print {{
    body {{ background: #fff; padding: 0; }}
    .sheet {{ border: none; box-shadow: none; padding: 0; max-width: none; }}
    .no-print {{ display: none !important; }}
    tr {{ page-break-inside: avoid; }}
  }}
</style>
</head>
<body>
<div class="sheet">
  <div class="hdr">
    <div>
      <h1>{html.escape(meta["document_title"])}</h1>
      <div class="meta">
        Generated: <strong>{html.escape(meta["generated_at"])}</strong> · Retention Policy: <strong>{html.escape(retention)}</strong><br>
        Filters: {html.escape(filt_str)}
      </div>
    </div>
    <button type="button" class="print-btn no-print" onclick="window.print()">Print / Save as PDF</button>
  </div>
  <div class="kpis">
    <div class="kpi"><div class="lbl">Total Events</div><div class="val">{summary["total"]}</div></div>
    <div class="kpi"><div class="lbl">Info</div><div class="val" style="color:#0284c7;">{summary["info"]}</div></div>
    <div class="kpi"><div class="lbl">Warnings</div><div class="val" style="color:#d97706;">{summary["warning"]}</div></div>
    <div class="kpi"><div class="lbl">Errors</div><div class="val" style="color:#dc2626;">{summary["error"]}</div></div>
    <div class="kpi"><div class="lbl">Critical</div><div class="val" style="color:#991b1b;">{summary["critical"]}</div></div>
  </div>
  <table>
    <thead>
      <tr>
        <th style="width:142px;">Timestamp</th>
        <th style="width:74px;">Severity</th>
        <th style="width:205px;">Event / Source</th>
        <th style="width:82px;">Status</th>
        <th>Details &amp; Outcome</th>
      </tr>
    </thead>
    <tbody>
      {table_body}
    </tbody>
  </table>
  <div class="footer">
    <strong>Integrity SHA-256:</strong> <span class="mono">{meta["sha256"]}</span>
  </div>
</div>
</body>
</html>"""
