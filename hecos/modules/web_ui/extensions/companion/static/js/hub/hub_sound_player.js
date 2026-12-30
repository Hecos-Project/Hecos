/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_sound_player.js
 * Collapsible Advanced Sound Audition Player for the Dynamic Event Editor.
 * Lets users browse and audition all sounds effortlessly: Prev, Play/Pause,
 * Stop, Next, Loop, Auto-Next (play-all sequential), scrubber, and prefix filter.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _isOpen = false;
    let _filter = '';
    let _loop = false;
    let _autoNext = false;
    let _audio = null;
    let _autoTimer = null;
    let _playSeq = 0;

    function _esc(s) {
        return String(s ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function _fmtTime(sec) {
        const s = Number(sec);
        if (!Number.isFinite(s) || s < 0) return '0:00';
        const mins = Math.floor(s / 60);
        const rem = Math.floor(s % 60);
        return `${mins}:${String(rem).padStart(2, '0')}`;
    }

    function _getAllSounds() {
        return (NS.SoundCues && typeof NS.SoundCues.getSounds === 'function')
            ? (NS.SoundCues.getSounds() || [])
            : [];
    }

    function _getFilteredSounds() {
        const all = _getAllSounds();
        const q = _filter.trim().toLowerCase();
        if (!q) return all;
        return all.filter((s) =>
            String(s.filename || '').toLowerCase().includes(q) ||
            String(s.label || '').toLowerCase().includes(q)
        );
    }

    function _getVolume() {
        const cfg = (NS.SoundCues && typeof NS.SoundCues.getConfig === 'function') ? NS.SoundCues.getConfig() : null;
        const v = Number(cfg && cfg.volume !== undefined ? cfg.volume : 0.85);
        return Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 0.85;
    }

    function _getSelectEl() {
        return document.getElementById('cmp-ev-sound-file');
    }

    function _currentFilename() {
        const sel = _getSelectEl();
        return sel ? String(sel.value || '') : '';
    }

    function _setSelectFilename(filename) {
        const sel = _getSelectEl();
        if (!sel) return;
        sel.value = filename;
    }

    function _clearAutoTimer() {
        if (_autoTimer) {
            clearTimeout(_autoTimer);
            _autoTimer = null;
        }
    }

    function _destroyAudio() {
        _clearAutoTimer();
        if (_audio) {
            try {
                _audio.pause();
                _audio.currentTime = 0;
                _audio.src = '';
            } catch (_) {}
            _audio = null;
        }
    }

    function stop() {
        _playSeq += 1;
        _destroyAudio();
        _updateProgressUI(0, 0, false);
        _updatePlayBtnUI(false);
    }

    function _updatePlayBtnUI(isPlaying) {
        const btn = document.getElementById('cmp-sp-play');
        if (!btn) return;
        btn.innerHTML = isPlaying ? '<i class="fas fa-pause"></i> Pause' : '<i class="fas fa-play"></i> Play';
        btn.classList.toggle('is-active', Boolean(isPlaying));
    }

    function _updateProgressUI(cur, dur, isPlaying) {
        const fill = document.getElementById('cmp-sp-bar-fill');
        const tEl = document.getElementById('cmp-sp-time');
        const pct = (dur > 0 && Number.isFinite(cur)) ? Math.max(0, Math.min(100, (cur / dur) * 100)) : 0;
        if (fill) fill.style.width = pct + '%';
        if (tEl) tEl.textContent = `${_fmtTime(cur)} / ${_fmtTime(dur)}`;
        if (typeof isPlaying === 'boolean') _updatePlayBtnUI(isPlaying);
    }

    function _playFilename(filename) {
        if (!filename) return;
        const mySeq = ++_playSeq;
        _destroyAudio();
        // Also stop simple one-shot preview if active
        if (typeof window.companionStopSound === 'function') {
            // Avoid recursion: stopSound calls our stop(), so only stop server preview if needed
        }
        const url = `/api/ext/companion/sounds/file/${encodeURIComponent(filename)}?t=${Date.now()}`;
        const audio = new Audio(url);
        audio.volume = _getVolume();
        audio.loop = _loop;
        _audio = audio;

        audio.addEventListener('loadedmetadata', () => {
            if (_audio === audio) _updateProgressUI(audio.currentTime, audio.duration, !audio.paused);
        });
        audio.addEventListener('timeupdate', () => {
            if (_audio === audio) _updateProgressUI(audio.currentTime, audio.duration, !audio.paused);
        });
        audio.addEventListener('pause', () => {
            if (_audio === audio) _updatePlayBtnUI(false);
        });
        audio.addEventListener('play', () => {
            if (_audio === audio) _updatePlayBtnUI(true);
        });
        audio.addEventListener('ended', () => {
            if (_audio !== audio || mySeq !== _playSeq) return;
            if (_loop) return; // browser loops natively
            _updatePlayBtnUI(false);
            if (_autoNext) {
                _clearAutoTimer();
                _autoTimer = setTimeout(() => {
                    if (mySeq !== _playSeq || !_isOpen || !_autoNext) return;
                    step(1, true);
                }, 360);
            }
        });

        audio.play().then(() => {
            if (mySeq !== _playSeq && _audio === audio) _destroyAudio();
        }).catch(() => {
            if (_audio === audio) _updatePlayBtnUI(false);
        });
    }

    function togglePlayPause() {
        const list = _getFilteredSounds();
        if (!list.length) return;

        // Resume or pause existing audio if same file
        const curName = _currentFilename();
        if (_audio && _audio.datasetFile === curName) {
            if (_audio.paused) {
                _audio.play().catch(() => {});
            } else {
                _clearAutoTimer();
                _audio.pause();
            }
            return;
        }

        // Pick current selected sound, or first sound in filtered list
        let target = list.find((s) => s.filename === curName);
        if (!target) {
            target = list[0];
            _setSelectFilename(target.filename);
            _renderTrackInfo();
        }
        _playFilename(target.filename);
        if (_audio) _audio.datasetFile = target.filename;
    }

    function step(delta, autoPlay = true) {
        const list = _getFilteredSounds();
        if (!list.length) return;
        const cur = _currentFilename();
        let idx = list.findIndex((s) => s.filename === cur);
        if (idx === -1) {
            idx = delta >= 0 ? 0 : list.length - 1;
        } else {
            idx = (idx + delta + list.length) % list.length;
        }
        const nextSound = list[idx];
        _setSelectFilename(nextSound.filename);
        _renderTrackInfo();
        if (autoPlay) {
            _playFilename(nextSound.filename);
            if (_audio) _audio.datasetFile = nextSound.filename;
        } else {
            stop();
        }
    }

    function toggleLoop() {
        _loop = !_loop;
        if (_loop) _autoNext = false;
        if (_audio) _audio.loop = _loop;
        _renderModeButtons();
    }

    function toggleAutoNext() {
        _autoNext = !_autoNext;
        if (_autoNext) {
            _loop = false;
            if (_audio) _audio.loop = false;
        }
        _renderModeButtons();
    }

    function _renderModeButtons() {
        const loopBtn = document.getElementById('cmp-sp-loop');
        const autoBtn = document.getElementById('cmp-sp-autonext');
        if (loopBtn) {
            loopBtn.classList.toggle('is-active', _loop);
            loopBtn.setAttribute('aria-pressed', _loop ? 'true' : 'false');
        }
        if (autoBtn) {
            autoBtn.classList.toggle('is-active', _autoNext);
            autoBtn.setAttribute('aria-pressed', _autoNext ? 'true' : 'false');
        }
    }

    function _renderTrackInfo() {
        const list = _getFilteredSounds();
        const cur = _currentFilename();
        const idx = list.findIndex((s) => s.filename === cur);
        const item = idx >= 0 ? list[idx] : null;
        const titleEl = document.getElementById('cmp-sp-track');
        const cntEl = document.getElementById('cmp-sp-count');
        if (titleEl) {
            if (item) {
                const dur = item.duration_label ? ` (${item.duration_label})` : '';
                titleEl.textContent = `${item.filename}${dur}`;
                titleEl.title = `${item.label} — ${item.filename}`;
            } else if (cur === 'none') {
                titleEl.textContent = 'Muted (none) · Press Next to browse';
            } else {
                titleEl.textContent = 'Inherit default · Press Play / Next to audition';
            }
        }
        if (cntEl) {
            cntEl.textContent = list.length
                ? (idx >= 0 ? `#${idx + 1} / ${list.length}` : `${list.length} sounds`)
                : '0 matches';
        }
        if (item && (!_audio || _audio.datasetFile !== item.filename)) {
            _updateProgressUI(0, Number(item.duration_sec || 0), false);
        }
    }

    function _seekFromClick(ev) {
        if (!_audio || !Number.isFinite(_audio.duration) || _audio.duration <= 0) return;
        const rect = ev.currentTarget.getBoundingClientRect();
        const ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
        _audio.currentTime = ratio * _audio.duration;
        _updateProgressUI(_audio.currentTime, _audio.duration, !_audio.paused);
    }

    function _renderShell() {
        const host = document.getElementById('cmp-ev-sound-player');
        if (!host) return;
        if (host.dataset.rendered === '1') {
            _renderTrackInfo();
            _renderModeButtons();
            return;
        }
        host.dataset.rendered = '1';
        host.innerHTML = `
            <div class="cmp-sp-top">
                <div class="cmp-sp-title-wrap">
                    <i class="fas fa-compact-disc" style="color:var(--accent); flex-shrink:0; font-size:0.85rem;"></i>
                    <span id="cmp-sp-track" class="cmp-sp-track">—</span>
                </div>
                <span id="cmp-sp-count" class="cmp-sp-count">0 sounds</span>
            </div>
            <div class="cmp-sp-progress-row">
                <div id="cmp-sp-bar" class="cmp-sp-bar" title="Click to seek">
                    <div id="cmp-sp-bar-fill" class="cmp-sp-bar-fill"></div>
                </div>
                <span id="cmp-sp-time" class="cmp-sp-time">0:00 / 0:00</span>
            </div>
            <div class="cmp-sp-transport">
                <button type="button" class="btn btn-secondary btn-sm cmp-sp-btn" id="cmp-sp-prev" title="Previous sound &amp; play"><i class="fas fa-backward-step"></i></button>
                <button type="button" class="btn btn-secondary btn-sm cmp-sp-btn" id="cmp-sp-play" title="Play / Pause"><i class="fas fa-play"></i> Play</button>
                <button type="button" class="btn btn-secondary btn-sm cmp-sp-btn" id="cmp-sp-stop" title="Stop &amp; reset"><i class="fas fa-stop"></i></button>
                <button type="button" class="btn btn-secondary btn-sm cmp-sp-btn" id="cmp-sp-next" title="Next sound &amp; play"><i class="fas fa-forward-step"></i></button>
                <button type="button" class="btn btn-secondary btn-sm cmp-sp-btn" id="cmp-sp-autonext" title="Play all sounds sequentially one after another"><i class="fas fa-forward"></i> Auto-Next</button>
                <button type="button" class="btn btn-secondary btn-sm cmp-sp-btn" id="cmp-sp-loop" title="Loop current sound"><i class="fas fa-repeat"></i> Loop</button>
            </div>
            <div class="cmp-sp-filter-row">
                <input type="search" id="cmp-sp-filter" class="cmp-sp-filter" placeholder="Filter sounds (sec_, story_, animal_, scifi_…)" autocomplete="off" spellcheck="false">
            </div>
        `;

        host.querySelector('#cmp-sp-prev')?.addEventListener('click', () => step(-1, true));
        host.querySelector('#cmp-sp-next')?.addEventListener('click', () => step(1, true));
        host.querySelector('#cmp-sp-play')?.addEventListener('click', togglePlayPause);
        host.querySelector('#cmp-sp-stop')?.addEventListener('click', stop);
        host.querySelector('#cmp-sp-loop')?.addEventListener('click', toggleLoop);
        host.querySelector('#cmp-sp-autonext')?.addEventListener('click', toggleAutoNext);
        host.querySelector('#cmp-sp-bar')?.addEventListener('click', _seekFromClick);
        host.querySelector('#cmp-sp-filter')?.addEventListener('input', (e) => {
            _filter = String(e.target.value || '');
            _renderTrackInfo();
        });

        _renderTrackInfo();
        _renderModeButtons();
    }

    async function toggleOpen(forceState) {
        const host = document.getElementById('cmp-ev-sound-player');
        const btn = document.getElementById('cmp-ev-sound-adv-btn');
        if (!host) return;
        _isOpen = (typeof forceState === 'boolean') ? forceState : !_isOpen;
        host.style.display = _isOpen ? 'flex' : 'none';
        if (btn) btn.classList.toggle('is-active', _isOpen);
        if (_isOpen) {
            if (NS.SoundCues && typeof NS.SoundCues.ensureLoaded === 'function') {
                await NS.SoundCues.ensureLoaded(false);
            }
            _renderShell();
        } else {
            stop();
        }
    }

    function syncFromSelect() {
        stop();
        if (_isOpen) _renderTrackInfo();
    }

    NS.SoundPlayer = {
        toggleOpen,
        stop,
        step,
        togglePlayPause,
        syncFromSelect,
    };

    window.companionToggleSoundPlayer = () => toggleOpen();
})();
