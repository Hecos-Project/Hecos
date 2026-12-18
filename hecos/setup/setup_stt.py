"""
Hecos Setup - Local Whisper STT Dependencies & Model Bootstrap
Ensures required Python packages and the configured Whisper checkpoint are
present (installing/downloading on demand or automatically on first boot),
with full centralized logging (hecos_main.log / hecos_debug.log / WebUI Live Logs).
"""
from __future__ import annotations

import glob
import importlib.util
import os
import time
from typing import Any, Dict, Optional

from hecos.core.logging import logger
from .setup_neural_tts import _run_pip_install


def _has_pkg(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _build_hf_progress_tqdm(pt: Any = None):
    """Create a tqdm-compatible progress bridge forwarding HF Hub downloads to Hecos logs & HecosProgress."""
    try:
        from tqdm.auto import tqdm as _BaseTqdm
    except Exception:
        return None

    class _HecosHfTqdm(_BaseTqdm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._last_log_ts = 0.0
            self._last_log_pct = -1
            self._last_pt_ts = 0.0
            desc = str(getattr(self, "desc", "") or "download").strip()
            total = getattr(self, "total", None)
            if total:
                logger.debug("VOICE", f"[STT-DL] Starting '{desc}' ({total / (1024 * 1024):.1f} MB)")
            else:
                logger.debug("VOICE", f"[STT-DL] Starting '{desc}'")

        def update(self, n=1):
            super().update(n)
            if pt is not None:
                try:
                    pt.check_cancelled()
                except Exception:
                    raise
            now = time.monotonic()
            total = getattr(self, "total", None) or 0
            cur = getattr(self, "n", 0) or 0
            desc = str(getattr(self, "desc", "") or "download").strip()
            if total > 0:
                pct_exact = min(100.0, (float(cur) * 100.0) / float(total))
                pct = int(pct_exact)
                mb_cur = cur / (1024 * 1024)
                mb_tot = total / (1024 * 1024)
                msg = f"Downloading {desc}: {pct}% ({mb_cur:.1f}/{mb_tot:.1f} MB)"

                if (pct - self._last_log_pct >= 20) or (now - self._last_log_ts >= 3.0 and pct != self._last_log_pct):
                    self._last_log_pct = pct
                    self._last_log_ts = now
                    logger.info("VOICE", f"[STT-DL] {desc}: {pct}% ({mb_cur:.1f}/{mb_tot:.1f} MB)")

                if pt is not None and total >= 1024 * 1024:
                    if (now - self._last_pt_ts >= 0.4) or cur >= total:
                        self._last_pt_ts = now
                        try:
                            pt.advance(
                                bytes_done=int(cur),
                                total_bytes=int(total),
                                percent=min(98.0, pct_exact),
                                message=msg,
                            )
                        except Exception:
                            pass
            elif now - self._last_log_ts >= 5.0:
                self._last_log_ts = now
                logger.debug("VOICE", f"[STT-DL] {desc}: {cur} units downloaded...")

        def close(self):
            desc = str(getattr(self, "desc", "") or "download").strip()
            total = getattr(self, "total", None)
            if total:
                logger.debug("VOICE", f"[STT-DL] Finished '{desc}' ({total / (1024 * 1024):.1f} MB)")
            super().close()

    return _HecosHfTqdm


def _resolve_hf_ignore_patterns(repo_id: str) -> list[str]:
    """Skip redundant pytorch_model*.bin weights whenever SafeTensors weights exist in the repo."""
    patterns = ["*.msgpack", "*.h5", "flax_model*", "tf_model*"]
    try:
        from huggingface_hub import HfApi
        files = HfApi().list_repo_files(repo_id)
        if any(str(f).endswith(".safetensors") for f in files):
            patterns.extend(["*.bin", "pytorch_model*"])
    except Exception:
        if "openai/whisper-" in repo_id:
            patterns.extend(["*.bin", "pytorch_model*"])
    return patterns


def ensure_whisper_dependencies(backend: str = "auto") -> bool:
    """Ensure local Whisper runtime dependencies are installed in the active env."""
    pref = str(backend or "auto").strip().lower()
    has_fw = _has_pkg("faster_whisper")
    has_tf = _has_pkg("transformers") and _has_pkg("torch") and _has_pkg("huggingface_hub")
    has_base = _has_pkg("soundfile") and _has_pkg("numpy")

    logger.debug(
        "SETUP",
        f"[STT-DEPS] Checking Whisper dependencies (backend={pref}, faster_whisper={has_fw}, transformers_torch={has_tf}, audio_io={has_base})",
    )

    missing = []
    if not has_base:
        if not _has_pkg("numpy"):
            missing.append("numpy>=1.26,<3.0")
        if not _has_pkg("soundfile"):
            missing.append("soundfile>=0.12,<1.0")

    if pref == "faster_whisper":
        if not has_fw:
            missing.append("faster-whisper>=1.0.0,<2.0")
    elif pref == "transformers":
        if not has_tf:
            if not _has_pkg("torch"):
                missing.append("torch>=2.2,<3.0")
            if not _has_pkg("transformers"):
                missing.append("transformers>=4.40,<6.0")
            if not _has_pkg("huggingface_hub"):
                missing.append("huggingface_hub>=0.23.0,<2.0")
    else:
        if not has_fw and not has_tf:
            if not _has_pkg("torch"):
                missing.append("torch>=2.2,<3.0")
            if not _has_pkg("transformers"):
                missing.append("transformers>=4.40,<6.0")
            if not _has_pkg("huggingface_hub"):
                missing.append("huggingface_hub>=0.23.0,<2.0")

    if not missing:
        logger.debug("SETUP", f"[STT-DEPS] All required Whisper packages are already installed (backend={pref}).")
        return True

    logger.info("SETUP", f"[STT-DEPS] Missing packages for Whisper ({pref}): {missing}. Installing on demand...")
    ok = _run_pip_install("Whisper STT Local", missing)
    if ok:
        logger.info("SETUP", f"[STT-DEPS] Installed Whisper dependencies successfully: {missing}")
    else:
        logger.error("SETUP", f"[STT-DEPS] Failed to install Whisper dependencies: {missing}")
    return ok


def is_whisper_model_cached(model_size: str = "small", cache_dir: Optional[str] = None) -> bool:
    """Return True if a local Whisper snapshot for `model_size` already exists on disk."""
    from hecos.core.audio.stt.whisper_local_engine import (
        WHISPER_CACHE_DIR,
        WHISPER_HF_MODELS,
        _normalize_model_size,
    )

    root = cache_dir or WHISPER_CACHE_DIR
    if not os.path.isdir(root):
        logger.debug("VOICE", f"[STT-CACHE] Cache folder does not exist yet: {root}")
        return False

    norm = _normalize_model_size(model_size)
    hf_folder = f"models--{WHISPER_HF_MODELS[norm].replace('/', '--')}"
    fw_folder = f"models--Systran--faster-whisper-{norm}"

    for folder in (hf_folder, fw_folder):
        cand = os.path.join(root, folder)
        if os.path.isdir(cand):
            weights = glob.glob(os.path.join(cand, "snapshots", "*", "*.safetensors")) + \
                      glob.glob(os.path.join(cand, "snapshots", "*", "*.bin"))
            if weights:
                logger.debug("VOICE", f"[STT-CACHE] Hit for '{norm}' at {cand} ({len(weights)} weight file(s))")
                return True
    logger.debug("VOICE", f"[STT-CACHE] Miss for '{norm}' in {root}")
    return False


def download_whisper_stt_engine(
    whisper_cfg: Optional[Dict[str, Any]] = None,
    preload_to_memory: bool = True,
) -> Dict[str, Any]:
    """
    On-demand / first-boot bootstrap for Whisper Local STT:
      1. Installs missing dependencies if needed.
      2. Downloads the configured Whisper model into models/whisper/.
      3. Optionally preloads it into memory/VRAM.
    """
    from hecos.core.audio.stt.whisper_local_engine import (
        WHISPER_CACHE_DIR,
        WHISPER_HF_MODELS,
        _normalize_model_size,
        _resolve_backend,
        preload_whisper_local,
    )

    cfg = dict(whisper_cfg or {})
    backend_pref = str(cfg.get("backend") or "auto").strip().lower()
    model_size = _normalize_model_size(cfg.get("model_size", "small"))
    t_start = time.monotonic()

    logger.info(
        "VOICE",
        f"[STT-SETUP] Bootstrap started (model={model_size}, backend_pref={backend_pref}, preload={preload_to_memory})",
    )

    if not ensure_whisper_dependencies(backend_pref):
        raise RuntimeError(f"Failed to install Whisper STT dependencies for backend '{backend_pref}'.")

    os.makedirs(WHISPER_CACHE_DIR, exist_ok=True)
    resolved_backend = _resolve_backend(backend_pref)
    repo_id = WHISPER_HF_MODELS[model_size]
    logger.debug("VOICE", f"[STT-SETUP] Resolved backend='{resolved_backend}', repo='{repo_id}', cache='{WHISPER_CACHE_DIR}'")

    try:
        from hecos.core.progress import progress
        has_progress = True
    except Exception:
        progress = None
        has_progress = False

    needs_download = not is_whisper_model_cached(model_size)

    def _run_download(pt: Any = None) -> Dict[str, Any]:
        try:
            if resolved_backend == "transformers" and needs_download:
                logger.info("VOICE", f"[STT-SETUP] Downloading Whisper '{model_size}' ({repo_id}) into {WHISPER_CACHE_DIR}...")
                from huggingface_hub import snapshot_download
                dl_kwargs: Dict[str, Any] = {
                    "repo_id": repo_id,
                    "cache_dir": WHISPER_CACHE_DIR,
                    "ignore_patterns": _resolve_hf_ignore_patterns(repo_id),
                    "max_workers": 2,
                }
                tqdm_cls = _build_hf_progress_tqdm(pt)
                if tqdm_cls is not None:
                    dl_kwargs["tqdm_class"] = tqdm_cls
                dl_t0 = time.monotonic()
                snap_path = snapshot_download(**dl_kwargs)
                logger.info("VOICE", f"[STT-SETUP] Whisper '{model_size}' download complete in {time.monotonic() - dl_t0:.2f}s -> {snap_path}")
            else:
                logger.debug("VOICE", f"[STT-SETUP] Whisper '{model_size}' download skipped (already cached or handled by faster-whisper).")

            if preload_to_memory:
                if pt is not None:
                    try:
                        pt.check_cancelled()
                        pt.advance(percent=99.0, message=f"Loading Whisper '{model_size}' into memory...")
                    except Exception:
                        pass
                res = preload_whisper_local(cfg)
                logger.info("VOICE", f"[STT-SETUP] Bootstrap completed in {time.monotonic() - t_start:.2f}s: {res}")
                return res
            return {
                "loaded": False,
                "cached": is_whisper_model_cached(model_size),
                "backend": resolved_backend,
                "model_size": model_size,
            }
        except Exception as exc:
            logger.error("VOICE", f"[STT-SETUP] Bootstrap failed for '{model_size}' ({resolved_backend}): {exc}", exc_info=True)
            raise

    # Only surface the global progress bar when an actual model download is required.
    if needs_download and has_progress and progress is not None:
        task_id = f"stt_whisper_{model_size}"
        existing = progress.get_task(task_id)
        if existing and existing.state in ("pending", "running"):
            logger.debug("VOICE", f"[STT-SETUP] Task '{task_id}' is already running; skipping duplicate start.")
            return {"status": "already_running", "task_id": task_id, "model_size": model_size}
        phases = [
            ("deps", 25, "Checking STT dependencies"),
            ("model", 75, f"Preparing Whisper '{model_size}'"),
        ]
        with progress.task(task_id, title=f"Whisper STT ({model_size})", source="VOICE", phases=phases) as pt:
            pt.phase("deps", message="STT dependencies ready.")
            pt.phase("model", message=f"Downloading / loading Whisper '{model_size}'...")
            return _run_download(pt=pt)

    return _run_download(pt=None)
