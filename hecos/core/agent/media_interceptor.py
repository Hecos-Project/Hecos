import os
import re
import base64
import mimetypes
from hecos.core.logging import logger

_IMAGE_EXT_PATTERN = r"(?:jpg|jpeg|png|webp|gif|bmp)"
_IMAGE_EXT_SET = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"})
_MAX_TOOL_VISION_IMAGES = 6


def format_image_file_inspection(file_path: str, prefix: str = "EXECUTOR") -> str | None:
    """
    If `file_path` is a binary image file, return clean visual metadata + Markdown link
    instead of decoding binary bytes as UTF-8 text. Returns None for non-image files.
    """
    if not file_path or not isinstance(file_path, str):
        return None
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in _IMAGE_EXT_SET:
        return None

    abs_path = os.path.abspath(file_path)
    if not os.path.isfile(abs_path):
        return None

    try:
        size_bytes = os.path.getsize(abs_path)
    except OSError as exc:
        return f"[{prefix}] Image read error: {exc}"

    if size_bytes == 0:
        return f"[{prefix}] Error: Image file is empty (0 bytes) and cannot be inspected: {abs_path}"

    dims_label = "image"
    try:
        from PIL import Image
        with Image.open(abs_path) as im:
            dims_label = f"{im.width}x{im.height} {im.format or ext.lstrip('.').upper()}"
    except Exception:
        pass

    size_kb = max(1, size_bytes // 1024)
    try:
        from hecos.core.agent.traces import AgentTracer
        AgentTracer.emit_action("read_file", f"Reading image {abs_path}", f"{dims_label} ({size_kb} KB)")
    except Exception:
        pass

    fname = os.path.basename(abs_path)
    return (
        f"[{prefix}] Image file loaded for visual inspection: {abs_path} ({dims_label}, {size_kb} KB)\n"
        f"![{fname}]({abs_path})"
    )


_IMAGE_PATH_RE = re.compile(
    rf'!?\[[^\]]*\]\((?P<md>[^\)\r\n]+?\.{_IMAGE_EXT_PATTERN})\)'
    rf'|["\'](?P<quoted>[A-Za-z]:[\\/][^"\'\r\n]+?\.{_IMAGE_EXT_PATTERN})["\']'
    rf'|(?P<drive>[A-Za-z]:[\\/][^\r\n"\'\)\]\*<>\|]+?\.{_IMAGE_EXT_PATTERN})(?=(?:\.(?:\s|$)|[\s\)\]"\',;!?:]|$))'
    rf'|(?<![\w\\/.\-:])(?P<rel>(?:\/)?[\w.\-]+(?:[\\/][\w.\-]+)*\.{_IMAGE_EXT_PATTERN})(?=(?:\.(?:\s|$)|[\s\)\]"\',;!?:]|$))',
    re.IGNORECASE,
)


def _extract_image_paths(text: str) -> list:
    """
    Extract image file paths from tool outputs in a single non-overlapping scan, supporting
    Windows/Unix paths with spaces inside Markdown links, quotes, or drive paths plus `.webp`/`.gif`/`.bmp`.
    """
    if not text or not isinstance(text, str):
        return []

    seen = set()
    ordered = []
    for match in _IMAGE_PATH_RE.finditer(text):
        raw = match.group("md") or match.group("quoted") or match.group("drive") or match.group("rel") or ""
        cleaned = raw.strip().strip('"\'')
        if not cleaned or cleaned.startswith(("http://", "https://", "data:")):
            continue
        norm_key = os.path.normcase(os.path.normpath(cleaned))
        if norm_key not in seen:
            seen.add(norm_key)
            ordered.append(cleaned)
    return ordered


class MediaInterceptor:
    """
    Handles intercepting rich media from tool results.
    - Appends UI-rendered images to the final text response.
    - Propagates [[IGEN_ALERT]] diagnostic banners to the final text response.
    - Intercepts WEBCAM short circuits.
    - Base64-encodes local images on disk for Vision AI feedback.
    """
    
    @staticmethod
    def append_ui_media_to_text(extracted_text: str, accumulated_tool_results: list) -> str:
        """
        Parses tool results to find [[IMG:]] tags, [[IGEN_ALERT]] blocks,
        document paths (HTML:/PDF:), search cards ([[HSEARCH:]] / [[HMEDIA:]]),
        or webcam snapshots (/snapshots) and appends them to the extracted_text for the Chat UI.
        """
        for res in accumulated_tool_results:
            out = res.get("output", "")
            tag_name = str(res.get("tag", "")).upper()
            if out and isinstance(out, str):
                # 1. Check for explicit [[IMG:...]] from ImageGen
                img_tags = re.findall(r'\[\[IMG:([^\]]+)\]\]', out)
                for tag in img_tags:
                    if f"[[IMG:{tag}]]" not in extracted_text:
                        prompt_match = re.search(r'🎨 Generated image for:\s*([^\r\n]+)', out)
                        prompt_note = f"\n*(Generated image of: {prompt_match.group(1).strip()})*" if prompt_match else ""
                        extracted_text += f"\n\n[[IMG:{tag}]]{prompt_note}"

                # 1b. Check for [[IGEN_ALERT]]...[[/IGEN_ALERT]] diagnostic notices
                igen_alerts = re.findall(r'\[\[IGEN_ALERT\]\](.*?)\[\[/IGEN_ALERT\]\]', out, flags=re.DOTALL)
                for alert_body in igen_alerts:
                    clean_alert = alert_body.strip()
                    wrapped = f"[[IGEN_ALERT]]{clean_alert}[[/IGEN_ALERT]]"
                    if clean_alert and wrapped not in extracted_text and clean_alert not in extracted_text:
                        extracted_text += f"\n\n{wrapped}"
                        
                # 2. Check for raw paths from WEBCAM module (which saves to /snapshots)
                if tag_name == "WEBCAM" or "snapshots" in out.lower():
                    potential_paths = _extract_image_paths(out)
                    for path in potential_paths:
                        fname = os.path.basename(path)
                        if fname in img_tags:
                            continue  # Covered above
                        if tag_name != "WEBCAM" and "snapshots" not in path.lower():
                            continue
                        
                        # Convert local path to web URL for WEBCAM
                        img_url = f"/snapshots/{fname}"
                        if img_url not in extracted_text:
                            extracted_text += f"\n\n![Snapshot]({img_url})"

                # 3. Handle Document Maker specific outputs (HTML / PDF paths)
                doc_matches = re.findall(
                    r'(?:^(?:HTML|PDF):\s*|Document modified successfully:\s*|PDF regenerated:\s*)([A-Za-z]:[\\/][^\r\n]+?\.(?:html?|pdf))\b',
                    out,
                    flags=re.MULTILINE | re.IGNORECASE
                )
                for doc_path in doc_matches:
                    doc_path_clean = doc_path.strip()
                    if doc_path_clean and doc_path_clean not in extracted_text:
                        prefix_type = "PDF" if doc_path_clean.lower().endswith(".pdf") else "HTML"
                        extracted_text += f"\n\n{prefix_type}: {doc_path_clean}"

                # 4. Handle Deep Search [[HSEARCH:...]] and [[HMEDIA:...]] session tokens
                hsearch_tags = re.findall(r'\[\[HSEARCH:([a-zA-Z0-9_-]+)\]\]', out)
                for sid in hsearch_tags:
                    if f"[[HSEARCH:{sid}]]" not in extracted_text:
                        extracted_text += f"\n\n[[HSEARCH:{sid}]]"
                hmedia_tags = re.findall(r'\[\[HMEDIA:([a-zA-Z0-9_-]+)\]\]', out)
                for sid in hmedia_tags:
                    if f"[[HMEDIA:{sid}]]" not in extracted_text and f"[[HSEARCH:{sid}]]" not in extracted_text:
                        extracted_text += f"\n\n[[HMEDIA:{sid}]]"

                # 5. Surface verified Live Stream remote status / lineup cleanly in UI without TTS clutter
                stripped_out = out.strip()
                is_stream_status = stripped_out.startswith((
                    "📺 Tuned to",
                    "⏹️ Live Stream stopped",
                    "⏯️ Playback",
                    "🔊 Volume set to",
                    "🛡️ Anti-CORS Stream Proxy",
                )) or (
                    (tag_name in ("NETSEARCH", "DIRECT_COMMAND", "DIRECT", "COMMAND") or tag_name.startswith("/"))
                    and stripped_out.startswith(("⏸️", "▶️", "🔊 Unmuted", "🔇 Muted", "📡 Live Stream target"))
                )
                if is_stream_status:
                    wrapped_stream = f"[[STREAM_STATUS]]{stripped_out}[[/STREAM_STATUS]]"
                    if wrapped_stream not in extracted_text and stripped_out not in extracted_text:
                        extracted_text += f"\n\n{wrapped_stream}"

                # 6. Preserve interactive Mermaid diagram blocks & save links returned by MERMAID_DIAGRAMS tools
                if tag_name in ("MERMAID_DIAGRAMS", "SLASH_COMMAND") and "```mermaid" in out.lower():
                    mm_blocks = re.findall(r'```(?:mermaid|mmd)\s*\n[\s\S]*?\n```', out, flags=re.IGNORECASE)
                    for mm_block in mm_blocks:
                        if mm_block.strip() not in extracted_text:
                            extracted_text += f"\n\n{mm_block.strip()}"
                    for line in out.splitlines():
                        if line.strip().startswith("Saved: ") and line.strip() not in extracted_text:
                            extracted_text += f"\n\n{line.strip()}"
                    
        return extracted_text

    @staticmethod
    def check_webcam_short_circuit(output_text: str) -> bool:
        """
        Returns True if the WEBCAM short circuit token was intercepted.
        """
        CAMERA_TOKEN = "[CAMERA_SNAPSHOT_REQUEST]"
        if output_text and CAMERA_TOKEN in str(output_text).strip():
            return True
        return False

    @staticmethod
    def load_vision_images(output_text: str, images_list: list, agent_emit) -> list:
        """
        Intercepts image paths from the tool output, base64 encodes non-empty images,
        deduplicates by resolved path, and appends them for Vision AI routing.
        """
        if not output_text or not isinstance(output_text, str):
            return images_list

        try:
            from hecos.modules.web_ui.vision import load_vision_config
            if not (load_vision_config() or {}).get("enabled", True):
                return images_list
        except Exception:
            pass

        existing_paths = {
            os.path.normcase(os.path.abspath(im["_source_path"]))
            for im in (images_list or [])
            if isinstance(im, dict) and im.get("_source_path")
        }
        potential_paths = _extract_image_paths(output_text)
        added = 0

        for path in potential_paths:
            if added >= _MAX_TOOL_VISION_IMAGES:
                break
            if not os.path.isfile(path):
                continue
            abs_key = os.path.normcase(os.path.abspath(path))
            if abs_key in existing_paths:
                continue
            try:
                with open(path, "rb") as f:
                    img_bytes = f.read()
                if not img_bytes:
                    logger.warning(f"[MediaInterceptor] Skipping empty 0-byte image file: {path}")
                    continue

                if images_list is None:
                    images_list = []

                img_dict = None
                try:
                    from hecos.modules.web_ui.vision import load_vision_config
                    from hecos.modules.web_ui.vision.processor import bytes_to_b64_dict
                    vcfg = load_vision_config() or {}
                    raw_max_px = vcfg.get("max_resolution_px")
                    raw_qual = vcfg.get("jpeg_quality")
                    img_dict = bytes_to_b64_dict(
                        img_bytes,
                        name=os.path.basename(path),
                        max_px=0 if raw_max_px is None else int(raw_max_px),
                        quality=90 if raw_qual is None else int(raw_qual),
                    )
                except Exception:
                    img_dict = None

                if not img_dict:
                    mime, _ = mimetypes.guess_type(path)
                    img_dict = {
                        "data_b64": base64.b64encode(img_bytes).decode("utf-8"),
                        "mime_type": mime or "image/jpeg",
                        "name": os.path.basename(path),
                    }

                img_dict["_source_path"] = os.path.abspath(path)
                images_list.append(img_dict)
                existing_paths.add(abs_key)
                added += 1

                from hecos.core.agent.traces import AgentTracer
                from hecos.core.agent.trace_labeler import tr
                v_step = AgentTracer.start_step(
                    kind="vision",
                    label=tr("Acquisizione immagine per analisi Vision", "Loading image for Vision analysis"),
                    args_preview=os.path.basename(path),
                    icon="fa-eye",
                    level="info",
                    module_name="Vision AI",
                )
                AgentTracer.finish_step(
                    v_step,
                    status="ok",
                    result_preview=f"{os.path.basename(path)} ({max(1, len(img_bytes) // 1024)} KB)",
                )
                logger.info(f"[AGENT] Vision-AI: loaded {os.path.basename(path)} ({len(img_bytes)} bytes)")
            except Exception as e:
                logger.debug(f"[MediaInterceptor] Failed to load intercepted image path {path}: {e}")

        return images_list

    @staticmethod
    def load_search_vision_images(output_text: str, images_list: list, agent_emit) -> list:
        """
        Intercepts [[HSEARCH:...]] or [[HMEDIA:...]] tokens from tool output,
        fetches search thumbnails via the unified vision subsystem, and appends
        them to images_list for visual verification.
        """
        if output_text and isinstance(output_text, str):
            sids = re.findall(r'\[\[(?:HSEARCH|HMEDIA):([a-zA-Z0-9_-]+)\]\]', output_text)
            if sids:
                try:
                    from hecos.modules.web_ui.vision import extract_search_session_images
                    from hecos.core.agent.traces import AgentTracer
                    from hecos.core.agent.trace_labeler import tr
                    for sid in set(sids):
                        thumbs = extract_search_session_images(sid)
                        if thumbs:
                            if images_list is None:
                                images_list = []
                            images_list.extend(thumbs)
                            v_step = AgentTracer.start_step(
                                kind="vision",
                                label=tr("Verifica visiva risultati di ricerca", "Visual verification of search results"),
                                args_preview=tr(f"{len(thumbs)} miniature", f"{len(thumbs)} thumbnails"),
                                icon="fa-eye",
                                level="info",
                                module_name="Vision AI",
                            )
                            AgentTracer.finish_step(
                                v_step,
                                status="ok",
                                result_preview=tr(
                                    f"{len(thumbs)} immagini caricate per verifica",
                                    f"{len(thumbs)} thumbnails loaded for verification",
                                ),
                            )
                            logger.info(f"[AGENT] Vision: loaded {len(thumbs)} thumbnails from search session {sid}")
                except Exception as e:
                    logger.debug(f"[MediaInterceptor] Failed to extract search thumbnails: {e}")
        return images_list
