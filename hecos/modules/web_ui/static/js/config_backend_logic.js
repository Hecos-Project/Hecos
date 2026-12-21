// Config Backend panel logic (extracted from config_backend.html)
// ── Slider sync for Ollama fields ──────────────────────────────────────────
function updateOllamaCtxLabel(v) {
  var words = Math.round(Number(v || 0) * 0.75);
  var label = words >= 1000 ? '≈ ' + (words / 1000).toFixed(0) + 'K words' : '≈ ' + words + ' words';
  var el = document.getElementById('ollama-ctx-label');
  if (el) el.textContent = label;
}

function updateOllamaPredictLabel(v) {
  var words = Math.round(Number(v || 0) * 0.75);
  var label = words >= 1000 ? '≈ ' + (words / 1000).toFixed(0) + 'K words' : '≈ ' + words + ' words';
  var el = document.getElementById('ollama-predict-label');
  if (el) el.textContent = label;
}

function syncOllamaSliders() {
  var pairs = [
    ['ollama-temp', 'ollama-temp-slider'],
    ['ollama-gpu', 'ollama-gpu-slider'],
    ['ollama-predict', 'ollama-predict-slider'],
    ['ollama-ctx', 'ollama-ctx-slider'],
    ['ollama-top-p', 'ollama-top-p-slider'],
    ['ollama-repeat', 'ollama-repeat-slider']
  ];
  pairs.forEach(function(pair) {
    var num = document.getElementById(pair[0]);
    var sld = document.getElementById(pair[1]);
    if (num && sld) {
      if (num.value !== '') {
        sld.value = num.value;
      } else if (sld.value !== '') {
        num.value = sld.value;
      }
      if (pair[0] === 'ollama-ctx') updateOllamaCtxLabel(num.value || sld.value);
      if (pair[0] === 'ollama-predict') updateOllamaPredictLabel(num.value || sld.value);

      if (!num._syncBound) {
        num._syncBound = true;
        num.addEventListener('input', function() {
          sld.value = this.value;
          if (pair[0] === 'ollama-ctx') updateOllamaCtxLabel(this.value);
          if (pair[0] === 'ollama-predict') updateOllamaPredictLabel(this.value);
        });
        sld.addEventListener('input', function() {
          num.value = this.value;
          if (pair[0] === 'ollama-ctx') updateOllamaCtxLabel(this.value);
          if (pair[0] === 'ollama-predict') updateOllamaPredictLabel(this.value);
        });
      }
    }
  });
}
window.syncOllamaSliders = syncOllamaSliders;

// ── Slider sync for LlamaCPP fields ──────────────────────────────────────
function syncLlamaCppSliders() {
  var ctxVal = document.getElementById('llama-cpp-ctx');
  var ctxSlider = document.getElementById('llama-cpp-ctx-slider');
  var ctxLabel = document.getElementById('llama-cpp-ctx-label');
  var gpuVal = document.getElementById('llama-cpp-gpu');
  var gpuSlider = document.getElementById('llama-cpp-gpu-slider');

  function updateCtxLabel(v) {
    var words = Math.round(v * 0.75);
    var label = words >= 1000 ? '≈ ' + (words / 1000).toFixed(0) + 'K parole' : '≈ ' + words + ' parole';
    if (ctxLabel) ctxLabel.textContent = label;
  }

  if (ctxVal && ctxSlider) {
    ctxSlider.value = ctxVal.value;
    updateCtxLabel(ctxVal.value);
    ctxVal.addEventListener('input', function() { ctxSlider.value = this.value; updateCtxLabel(this.value); });
    ctxSlider.addEventListener('input', function() { ctxVal.value = this.value; updateCtxLabel(this.value); });
  }
  if (gpuVal && gpuSlider) {
    gpuSlider.value = gpuVal.value;
    gpuVal.addEventListener('input', function() { gpuSlider.value = this.value; });
    gpuSlider.addEventListener('input', function() { gpuVal.value = this.value; });
  }
}

// Run on load and when the llama-cpp card becomes visible
document.addEventListener('DOMContentLoaded', function() { syncLlamaCppSliders(); syncOllamaSliders(); });
// Also hook into the config save/load cycle
if (typeof window.onConfigSectionLoaded === 'function') {
  var _orig = window.onConfigSectionLoaded;
  window.onConfigSectionLoaded = function() { _orig.apply(this, arguments); syncLlamaCppSliders(); syncOllamaSliders(); };
}
// Observe visibility in case cards are shown later
var _llamaCard = document.getElementById('card-llama-cpp');
if (_llamaCard && window.MutationObserver) {
  new MutationObserver(function(mutations) {
    mutations.forEach(function(m) {
      if (m.attributeName === 'style' && _llamaCard.style.display !== 'none') {
        syncLlamaCppSliders();
      }
    });
  }).observe(_llamaCard, { attributes: true });
}
var _ollamaCard = document.getElementById('card-ollama');
if (_ollamaCard && window.MutationObserver) {
  new MutationObserver(function(mutations) {
    mutations.forEach(function(m) {
      if (m.attributeName === 'style' && _ollamaCard.style.display !== 'none') {
        syncOllamaSliders();
        if (typeof checkOllamaStatus === 'function') checkOllamaStatus();
      }
    });
  }).observe(_ollamaCard, { attributes: true });
}

function browseOllamaBinary() {
  var input = document.getElementById('ollama-bin-path');
  var current = input ? input.value : '';
  if (!current) {
    current = 'C:\\Users\\' + (window.HecosUserName || '') + '\\AppData\\Local\\Programs\\Ollama';
  }
  if (typeof HecosFilePicker !== 'undefined') {
    HecosFilePicker.open({
      title: 'Select Ollama Executable (ollama.exe or ollama app.exe)',
      initialPath: current,
      onSelect: function(p) {
        if (input) {
          input.value = p;
          input.dispatchEvent(new Event('change'));
          if (typeof checkOllamaStatus === 'function') checkOllamaStatus();
        }
      }
    });
  }
}

function checkOllamaStatus() {
  var badge = document.getElementById('ollama-live-badge');
  var detectedSpan = document.getElementById('ollama-bin-detected');
  var binInput = document.getElementById('ollama-bin-path');
  fetch('/hecos/backend/ollama/status')
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (badge) {
        if (d.running) {
          badge.innerHTML = '<i class="fas fa-circle" style="color:var(--green,#22c55e); font-size:7px;"></i> <span style="color:var(--green,#22c55e);">Online</span>';
        } else {
          badge.innerHTML = '<i class="fas fa-circle" style="color:var(--text-muted); font-size:7px;"></i> Offline';
        }
      }
      if (detectedSpan) {
        var curVal = binInput ? binInput.value.trim() : '';
        // Warn if path is a folder (no .exe extension)
        var looksLikeDir = curVal && !curVal.toLowerCase().endsWith('.exe');
        if (looksLikeDir) {
          detectedSpan.innerHTML = '<span style="color:#f59e0b;font-style:normal;"><i class="fas fa-exclamation-triangle"></i> Set full path to .exe</span>';
          detectedSpan.title = 'Needs full path to ollama.exe or "ollama app.exe", not a folder';
        } else if (!curVal && d.detected_binary) {
          detectedSpan.textContent = 'Auto: ' + d.detected_binary.split(/[\\/]/).pop();
          detectedSpan.title = d.detected_binary;
          detectedSpan.style.color = '';
        } else if (curVal && d.detected_binary) {
          detectedSpan.textContent = '\u2713 ' + d.detected_binary.split(/[\\/]/).pop();
          detectedSpan.style.color = 'var(--green, #22c55e)';
          detectedSpan.title = d.detected_binary;
        } else {
          detectedSpan.textContent = '';
          detectedSpan.style.color = '';
        }
      }
    })
    .catch(function() {});
}

// Periodic status poll while config is open
setInterval(checkOllamaStatus, 6000);

function triggerOllamaStart() {
  var btn = document.getElementById('btn-ollama-start');
  var status = document.getElementById('ollama-warmup-status');
  var binPath = document.getElementById('ollama-bin-path')?.value || '';
  if (btn) btn.disabled = true;
  if (status) status.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Checking & launching Ollama...';
  fetch('/hecos/backend/ollama/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ binary_path: binPath })
  })
  .then(function(res) { return res.json(); })
  .then(function(data) {
    if (status) {
      if (data.already_running) {
        status.innerHTML = '<span style="color:var(--green,#22c55e);"><i class="fas fa-check-circle"></i> Ollama is already running!</span>';
      } else if (data.ok) {
        status.innerHTML = '<span style="color:var(--green,#22c55e);"><i class="fas fa-check-circle"></i> Ollama server launched in background!</span>';
        var warmupCheck = document.getElementById('ollama-warmup');
        if (warmupCheck && warmupCheck.checked) {
          setTimeout(triggerOllamaWarmup, 3500);
        }
      } else {
        status.innerHTML = '<span style="color:var(--red,#ef4444);"><i class="fas fa-times-circle"></i> ' + (data.error || 'Failed to start') + '</span>';
      }
    }
  })
  .catch(function(err) {
    if (status) status.innerHTML = '<span style="color:var(--red,#ef4444);"><i class="fas fa-times-circle"></i> ' + err.message + '</span>';
  })
  .finally(function() {
    if (btn) btn.disabled = false;
    if (typeof checkOllamaStatus === 'function') setTimeout(checkOllamaStatus, 1500);
    setTimeout(function() { if (status) status.textContent = ''; }, 7000);
  });
}

// Auto-launch Ollama immediately when the user checks the Auto-Start checkbox
var _autoStartEl = document.getElementById('ollama-auto-start');
if (_autoStartEl) {
  _autoStartEl.addEventListener('change', function() {
    if (this.checked) {
      triggerOllamaStart();
    }
  });
}

function triggerOllamaWarmup() {
  var btn = document.getElementById('btn-ollama-warmup');
  var status = document.getElementById('ollama-warmup-status');
  var modelEl = document.getElementById('ollama-model');
  var model = modelEl ? modelEl.value : '';
  if (btn) btn.disabled = true;
  if (status) status.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Pre-warming ' + (model || 'model') + '...';
  fetch('/hecos/backend/ollama/warmup', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model: model })
  })
  .then(function(res) { return res.json(); })
  .then(function(data) {
    if (status) {
      if (data.ok) {
        status.innerHTML = '<span style="color:var(--green,#22c55e);"><i class="fas fa-check-circle"></i> Pre-load signal sent! Loading into VRAM.</span>';
      } else {
        status.innerHTML = '<span style="color:var(--red,#ef4444);"><i class="fas fa-times-circle"></i> ' + (data.error || 'Failed') + '</span>';
      }
    }
  })
  .catch(function(err) {
    if (status) status.innerHTML = '<span style="color:var(--red,#ef4444);"><i class="fas fa-times-circle"></i> ' + err.message + '</span>';
  })
  .finally(function() {
    if (btn) btn.disabled = false;
    setTimeout(function() { if (status) status.textContent = ''; }, 6000);
  });
}

function triggerOllamaStop() {
  var btn = document.getElementById('btn-ollama-stop');
  var status = document.getElementById('ollama-warmup-status');
  if (btn) btn.disabled = true;
  if (status) status.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Stopping Ollama &amp; freeing VRAM...';
  fetch('/hecos/backend/ollama/stop', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' }
  })
  .then(function(res) { return res.json(); })
  .then(function(data) {
    if (status) {
      if (data.ok) {
        var msg = data.was_running
          ? '<span style="color:var(--green,#22c55e);"><i class="fas fa-check-circle"></i> Stop signal sent! Ollama shutting down...</span>'
          : '<span style="color:var(--muted,#888);"><i class="fas fa-info-circle"></i> Ollama was not running.</span>';
        status.innerHTML = msg;
        // Poll badge after ~3s to confirm Ollama is actually down
        if (data.was_running) {
          setTimeout(function() {
            if (typeof checkOllamaStatus === 'function') checkOllamaStatus();
          }, 3000);
          setTimeout(function() {
            if (typeof checkOllamaStatus === 'function') checkOllamaStatus();
          }, 6000);
        }
      } else {
        status.innerHTML = '<span style="color:var(--red,#ef4444);"><i class="fas fa-times-circle"></i> ' + (data.error || 'Failed') + '</span>';
      }
    }
  })
  .catch(function(err) {
    if (status) status.innerHTML = '<span style="color:var(--red,#ef4444);"><i class="fas fa-times-circle"></i> ' + err.message + '</span>';
  })
  .finally(function() {
    if (btn) btn.disabled = false;
    setTimeout(function() { if (status) status.textContent = ''; }, 8000);
  });
}

// ── VRAM Adaptive Engine UI logic ─────────────────────────────────────────
(function() {
  function _applyAdaptiveVisibility() {
    var enabled = document.getElementById('adaptive-ctx-enable');
    var opts    = document.getElementById('adaptive-ctx-options');
    var autoEl  = document.getElementById('adaptive-ctx-auto');
    var manRow  = document.getElementById('adaptive-ctx-manual-row');
    if (!enabled || !opts) return;

    var isEnabled = enabled.checked;
    opts.style.display = isEnabled ? '' : 'none';

    if (isEnabled && autoEl && manRow) {
      manRow.style.display = autoEl.checked ? 'none' : '';
    }
  }

  function _bindAdaptiveToggle(id, cb) {
    var el = document.getElementById(id);
    if (el && !el._adaptiveBound) {
      el._adaptiveBound = true;
      el.addEventListener('change', cb);
    }
  }

  function _initAdaptiveEngine() {
    _bindAdaptiveToggle('adaptive-ctx-enable', _applyAdaptiveVisibility);
    _bindAdaptiveToggle('adaptive-ctx-auto',   _applyAdaptiveVisibility);
    _applyAdaptiveVisibility();
    refreshVramBadge();
  }

  // Run immediately if DOM ready, otherwise wait
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _initAdaptiveEngine);
  } else {
    _initAdaptiveEngine();
  }

  // Also re-init when the Ollama card becomes visible (lazy panel load)
  var _ollamaCardAE = document.getElementById('card-ollama');
  if (_ollamaCardAE && window.MutationObserver) {
    new MutationObserver(function(mutations) {
      mutations.forEach(function(m) {
        if (m.attributeName === 'style' && _ollamaCardAE.style.display !== 'none') {
          _initAdaptiveEngine();
        }
      });
    }).observe(_ollamaCardAE, { attributes: true });
  }
})();

// ── VRAM live badge + status panel refresh ────────────────────────────────
function refreshVramBadge() {
  var badge  = document.getElementById('vram-live-badge');
  var status = document.getElementById('adaptive-ctx-status-body');
  if (!badge) return;
  badge.innerHTML = '<i class="fas fa-circle" style="font-size:7px; animation:spin 1s linear infinite;"></i> Fetching...';
  fetch('/hecos/api/vram/status')
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (!badge) return;
      if (d.ok && d.gpu_name) {
        var color = d.free_pct >= 50 ? 'var(--green,#22c55e)'
                  : d.free_pct >= 25 ? '#f59e0b'
                  : 'var(--red,#ef4444)';
        var pctColor = d.free_pct >= 50 ? '#22c55e' : d.free_pct >= 25 ? '#f59e0b' : '#ef4444';
        badge.innerHTML = '<i class="fas fa-circle" style="color:' + color + '; font-size:7px;"></i> '
          + d.free_mb.toLocaleString() + ' MB free (' + d.free_pct.toFixed(0) + '%) &mdash; '
          + d.current_profile + ' &rarr; ctx ' + d.current_ctx.toLocaleString();
        badge.style.color = color;
        // Update status panel
        if (status) {
          var profileEmoji = {HIGH_POWER:'🚀', BALANCED:'⚖️', ECONOMY:'💡', MINIMAL:'🔋'}[d.current_profile] || '📊';
          var engineMode = '';
          var adaptiveEnabled = document.getElementById('adaptive-ctx-enable');
          var autoEl = document.getElementById('adaptive-ctx-auto');
          if (adaptiveEnabled && adaptiveEnabled.checked) {
            engineMode = autoEl && autoEl.checked
              ? '<span style="color:#22c55e;">Auto</span>'
              : '<span style="color:#f59e0b;">Manual override</span>';
          } else {
            engineMode = '<span style="color:var(--text-muted);">Engine disabled — using static num_ctx</span>';
          }
          status.innerHTML =
            '<div><b>GPU:</b> ' + d.gpu_name + '</div>' +
            '<div><b>VRAM free:</b> <span style="color:' + pctColor + '; font-weight:700;">' + d.free_mb.toLocaleString() + ' MB (' + d.free_pct.toFixed(1) + '%)</span></div>' +
            '<div><b>Active profile:</b> ' + profileEmoji + ' <span style="font-weight:700;">' + d.current_profile + '</span> &rarr; num_ctx <span style="font-weight:700;">' + d.current_ctx.toLocaleString() + '</span></div>' +
            '<div><b>Mode:</b> ' + engineMode + '</div>';
        }
      } else if (d.ok && d.disabled) {
        badge.innerHTML = '<i class="fas fa-circle" style="font-size:7px; color:var(--text-muted);"></i> Disabled';
        badge.style.color = '';
        if (status) status.innerHTML = '<span style="color:var(--text-muted);">Engine disabled — using static num_ctx from config.</span>';
      } else {
        badge.innerHTML = '<i class="fas fa-exclamation-circle" style="color:#f59e0b; font-size:9px;"></i> No GPU data';
        badge.style.color = '';
        if (status) status.innerHTML = '<span style="color:#f59e0b;"><i class="fas fa-exclamation-triangle"></i> GPU not detected or nvidia-smi unavailable.</span>';
      }
    })
    .catch(function() {
      if (badge) badge.innerHTML = '<i class="fas fa-times-circle" style="color:var(--red,#ef4444); font-size:9px;"></i> Probe error';
      if (status) status.innerHTML = '<span style="color:#ef4444;"><i class="fas fa-times-circle"></i> Could not reach /hecos/api/vram/status.</span>';
    });
}
window.refreshVramBadge = refreshVramBadge;
// Auto-refresh badge every 15s while config panel is open
setInterval(refreshVramBadge, 15000);
