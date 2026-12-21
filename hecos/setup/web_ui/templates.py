# hecos/setup/web_ui/templates.py
# Unified 5-Step Cyber Installer Wizard (HTML + Vanilla JS, zero CDN dependencies).

from __future__ import annotations

import json

from .. import i18n
from .state import SESSION_TOKEN
from .styles import StyleMixin

from .wizard_scripts import get_wizard_script

class TemplateMixin(StyleMixin):

    def render_unified_wizard(self, initial_status: dict) -> None:
        status_json = json.dumps(initial_status)
        token_json = json.dumps(SESSION_TOKEN)
        initial_lang = i18n.UI_LANG if i18n.UI_LANG in ("it", "en", "es", "fr", "de") else "en"
        initial_lang_json = json.dumps(initial_lang)

        html = f"""<!DOCTYPE html>
<html lang="{initial_lang}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Hecos — Official Setup Wizard</title>
  <style>
    {self.get_css_vars()}
    {self.get_main_styles()}
  </style>
</head>
<body>
  <div class="app-shell">
    <!-- Left Sidebar Stepper -->
    <aside class="sidebar">
      <div class="brand">
        <img src="/logo.png" alt="Hecos" onerror="this.style.display='none'">
        <div>
          <div class="brand-title">HECOS</div>
          <div class="brand-sub" data-i18n="brand_sub">UNIFIED SETUP</div>
        </div>
      </div>

      <ul class="stepper" id="stepper">
        <li class="step-nav active" data-step="1"><span class="dot">1</span><span data-i18n="nav_1">Welcome</span></li>
        <li class="step-nav" data-step="2"><span class="dot">2</span><span data-i18n="nav_2">Components</span></li>
        <li class="step-nav" data-step="3"><span class="dot">3</span><span data-i18n="nav_3">Location &amp; Options</span></li>
        <li class="step-nav" data-step="4"><span class="dot">4</span><span data-i18n="nav_4">Installing</span></li>
        <li class="step-nav" data-step="5"><span class="dot">5</span><span data-i18n="nav_5">Ready</span></li>
      </ul>

      <div class="sidebar-tools">
        <button class="tool-btn" onclick="openDoctorModal()">&#128269; <span data-i18n="tool_doctor">System Diagnostics</span></button>
        <button class="tool-btn danger" onclick="openUninstallModal()">&#128465; <span data-i18n="tool_uninstall">Uninstall / Wipe</span></button>
      </div>
    </aside>

    <!-- Main Stage -->
    <div class="main-col">
      <main class="stage">

        <!-- STEP 1: Welcome & Language -->
        <section class="step-pane active" id="pane-1">
          <div class="eyebrow" data-i18n="s1_eyebrow">STEP 1 OF 5</div>
          <h1 data-i18n="s1_title">Welcome to Hecos Setup</h1>
          <p class="subtitle" data-i18n="s1_sub">
            This wizard installs Hecos Core, Hecos Tray, isolated Python runtimes, and all required dependencies automatically.
          </p>

          <div class="panel">
            <div class="panel-title" data-i18n="s1_lang_label">Setup &amp; Interface Language</div>
            <div class="lang-row" id="lang-pills">
              <button class="lang-pill" data-lang="it" onclick="setLang('it')">Italiano</button>
              <button class="lang-pill" data-lang="en" onclick="setLang('en')">English</button>
              <button class="lang-pill" data-lang="es" onclick="setLang('es')">Espa&ntilde;ol</button>
              <button class="lang-pill" data-lang="fr" onclick="setLang('fr')">Fran&ccedil;ais</button>
              <button class="lang-pill" data-lang="de" onclick="setLang('de')">Deutsch</button>
            </div>
          </div>

          <div class="panel">
            <div class="panel-title" data-i18n="s1_detected">Detected on This Machine</div>
            <div class="status-grid" id="env-status-grid"></div>
          </div>
        </section>

        <!-- STEP 2: Installation Mode -->
        <section class="step-pane" id="pane-2">
          <div class="eyebrow" data-i18n="s2_eyebrow">STEP 2 OF 5</div>
          <h1 data-i18n="s2_title">Choose What to Install</h1>
          <p class="subtitle" data-i18n="s2_sub">
            Install the complete Hecos suite in one click, or pick only Core or Tray. Each component stays isolated and resilient.
          </p>

          <div class="mode-cards">
            <div class="mode-card selected" data-mode="full" onclick="selectMode('full')">
              <div class="mode-icon">&#9889;</div>
              <div class="mode-body">
                <div class="mode-title">
                  <span data-i18n="mode_full_title">Hecos Complete (Core + Tray)</span>
                  <span class="badge badge-cyan" data-i18n="badge_rec">RECOMMENDED</span>
                </div>
                <div class="mode-desc" data-i18n="mode_full_desc">
                  Full experience: downloads/verifies both Hecos Core and Hecos Tray, provisions isolated Python 3.11, installs dependencies, links Core &harr; Tray, and enables autostart.
                </div>
              </div>
            </div>

            <div class="mode-card" data-mode="core" onclick="selectMode('core')">
              <div class="mode-icon">&#129504;</div>
              <div class="mode-body">
                <div class="mode-title" data-i18n="mode_core_title">Hecos Core Only</div>
                <div class="mode-desc" data-i18n="mode_core_desc">
                  Installs only the AI engine, WebUI, and CLI tools without the system tray app. Ideal for servers or standalone usage via Global Launcher.
                </div>
              </div>
            </div>

            <div class="mode-card" data-mode="tray" onclick="selectMode('tray')">
              <div class="mode-icon">&#128421;</div>
              <div class="mode-body">
                <div class="mode-title" data-i18n="mode_tray_title">Hecos Tray Only</div>
                <div class="mode-desc" data-i18n="mode_tray_desc">
                  Installs or repairs only the Hecos System Tray &amp; Dashboard (with bundled tkinter Python) and links it to your existing Core.
                </div>
              </div>
            </div>
          </div>

          <div class="panel" id="redownload-panel" style="margin-top:16px; display:none;">
            <label class="opt-row" style="border:none; padding:2px 0; background:transparent;">
              <input type="checkbox" id="opt-redownload">
              <div>
                <div class="opt-title" data-i18n="opt_redl_title">Download latest release files from GitHub (update existing folder)</div>
                <div class="opt-desc" data-i18n="opt_redl_desc">Leave unchecked to keep your current local files and only verify/repair Python, dependencies, and links. User configs &amp; databases are always preserved.</div>
              </div>
            </label>
          </div>
        </section>

        <!-- STEP 3: Location & Options -->
        <section class="step-pane" id="pane-3">
          <div class="eyebrow" data-i18n="s3_eyebrow">STEP 3 OF 5</div>
          <h1 data-i18n="s3_title">Destination &amp; Options</h1>
          <p class="subtitle" data-i18n="s3_sub">
            Install Hecos on any drive or folder. Avoid spaces, accents, or special shell characters.
          </p>

          <div class="panel">
            <div class="panel-title" data-i18n="s3_folders">Installation Folders</div>

            <div class="field" id="field-core-path">
              <label for="input-core-path" data-i18n="lbl_core_path">Hecos Core Folder</label>
              <div class="input-row">
                <input type="text" id="input-core-path" class="text-input" oninput="schedulePathValidation()">
                <button type="button" class="btn btn-secondary" onclick="browseFolder('core')" data-i18n="btn_browse">Browse&hellip;</button>
              </div>
              <div class="path-feedback" id="fb-core-path"></div>
            </div>

            <div class="field" id="field-tray-path" style="margin-bottom:0;">
              <label for="input-tray-path" data-i18n="lbl_tray_path">Hecos Tray Folder</label>
              <div class="input-row">
                <input type="text" id="input-tray-path" class="text-input" oninput="schedulePathValidation()">
                <button type="button" class="btn btn-secondary" onclick="browseFolder('tray')" data-i18n="btn_browse">Browse&hellip;</button>
              </div>
              <div class="path-feedback" id="fb-tray-path"></div>
            </div>
          </div>

          <div class="panel">
            <div class="panel-title" data-i18n="s3_opts">Options</div>
            <div class="opt-list">
              <label class="opt-row" id="row-opt-autostart">
                <input type="checkbox" id="opt-autostart" checked>
                <div>
                  <div class="opt-title" data-i18n="opt_auto_title">Start Hecos Tray automatically at login</div>
                  <div class="opt-desc" data-i18n="opt_auto_desc">Creates a native Windows Startup / Linux XDG autostart entry.</div>
                </div>
              </label>

              <label class="opt-row" id="row-opt-piper">
                <input type="checkbox" id="opt-piper" checked>
                <div>
                  <div class="opt-title" data-i18n="opt_piper_title">Install local Piper TTS voice engine</div>
                  <div class="opt-desc" data-i18n="opt_piper_desc">Enables fast offline speech synthesis (additional voices can be downloaded anytime inside Hecos WebUI).</div>
                </div>
              </label>

              <label class="opt-row">
                <input type="checkbox" id="opt-shortcut" checked>
                <div>
                  <div class="opt-title" data-i18n="opt_sc_title">Create Desktop shortcut</div>
                  <div class="opt-desc" data-i18n="opt_sc_desc">Adds a Hecos launcher icon to your Desktop.</div>
                </div>
              </label>

              <label class="opt-row">
                <input type="checkbox" id="opt-force-deps">
                <div>
                  <div class="opt-title" data-i18n="opt_force_title">Force dependency verification / repair</div>
                  <div class="opt-desc" data-i18n="opt_force_desc">Leave unchecked for fast smart check (skips pip when all tested packages are already installed).</div>
                </div>
              </label>
            </div>
          </div>
        </section>

        <!-- STEP 4: Live Installation -->
        <section class="step-pane" id="pane-4">
          <div class="eyebrow" data-i18n="s4_eyebrow">STEP 4 OF 5</div>
          <h1 id="install-heading" data-i18n="s4_title">Installing Hecos&hellip;</h1>
          <p class="subtitle" id="install-sub" data-i18n="s4_sub">
            Please keep this window open until the installation finishes.
          </p>

          <div class="panel">
            <div class="progress-wrap"><div class="progress-bar" id="progress-bar"></div></div>
            <div class="progress-meta">
              <span id="progress-phase">Initializing&hellip;</span>
              <span id="progress-pct">0%</span>
            </div>

            <div class="phase-list">
              <div class="phase-item" id="ph-paths"><span class="badge badge-cyan">&#8226;</span> <span data-i18n="ph_paths">Path Validation</span></div>
              <div class="phase-item" id="ph-download"><span class="badge badge-cyan">&#8226;</span> <span data-i18n="ph_download">Core &amp; Tray Files</span></div>
              <div class="phase-item" id="ph-python"><span class="badge badge-cyan">&#8226;</span> <span data-i18n="ph_python">Python 3.11 Runtime</span></div>
              <div class="phase-item" id="ph-core"><span class="badge badge-cyan">&#8226;</span> <span data-i18n="ph_core">Core Dependencies &amp; TTS</span></div>
              <div class="phase-item" id="ph-tray"><span class="badge badge-cyan">&#8226;</span> <span data-i18n="ph_tray">Tray GUI Dependencies</span></div>
              <div class="phase-item" id="ph-finalize"><span class="badge badge-cyan">&#8226;</span> <span data-i18n="ph_finalize">Registry, Autostart &amp; Doctor</span></div>
            </div>

            <button type="button" class="log-toggle" id="log-toggle-btn" onclick="toggleLogBox()">&#9660; <span data-i18n="btn_hide_log">Hide technical log</span></button>
            <div class="log-box" id="log-box"></div>
          </div>
        </section>

        <!-- STEP 5: Ready / Summary -->
        <section class="step-pane" id="pane-5">
          <div class="eyebrow" data-i18n="s5_eyebrow">STEP 5 OF 5</div>
          <h1 id="done-title" data-i18n="s5_title">Hecos is Ready!</h1>
          <p class="subtitle" id="done-sub" data-i18n="s5_sub">
            Installation completed successfully. You can launch Hecos right now.
          </p>

          <div class="panel" id="done-summary-panel"></div>

          <div class="panel" id="done-doctor-panel" style="display:none;">
            <div class="panel-title" data-i18n="s5_doctor">System Verification (Doctor)</div>
            <table class="diag-table" id="done-doctor-table"></table>
          </div>
        </section>
      </main>

      <!-- Bottom Navigation Bar -->
      <footer class="footer-bar">
        <div>
          <button type="button" class="btn btn-secondary" id="btn-back" onclick="prevStep()" style="display:none;" data-i18n="btn_back">&larr; Back</button>
        </div>
        <div style="display:flex; gap:10px;">
          <button type="button" class="btn btn-secondary" id="btn-close" onclick="shutdownInstaller()" style="display:none;" data-i18n="btn_close">Close</button>
          <button type="button" class="btn btn-primary" id="btn-next" onclick="nextStep()" data-i18n="btn_next">Next &rarr;</button>
          <button type="button" class="btn btn-primary" id="btn-launch" onclick="launchHecosNow()" style="display:none;" data-i18n="btn_launch">&#9654; Launch Hecos Now</button>
        </div>
      </footer>
    </div>
  </div>

  <!-- Doctor Modal -->
  <div class="modal-overlay" id="doctor-modal">
    <div class="modal-card">
      <div class="modal-head">
        <h2>&#128269; <span data-i18n="tool_doctor">System Diagnostics</span></h2>
        <button class="btn btn-secondary" style="padding:5px 12px;" onclick="closeModal('doctor-modal')">&#10005;</button>
      </div>
      <div class="modal-body" id="doctor-modal-body">Loading&hellip;</div>
      <div class="modal-foot">
        <button class="btn btn-secondary" onclick="runDoctorIntoModal()" data-i18n="btn_recheck">Re-check</button>
        <button class="btn btn-primary" onclick="closeModal('doctor-modal')" data-i18n="btn_close">Close</button>
      </div>
    </div>
  </div>

  <!-- Uninstall Modal -->
  <div class="modal-overlay" id="uninstall-modal">
    <div class="modal-card">
      <div class="modal-head">
        <h2 style="color:var(--red);">&#128465; <span data-i18n="tool_uninstall">Uninstall / Wipe</span></h2>
        <button class="btn btn-secondary" style="padding:5px 12px;" onclick="closeModal('uninstall-modal')">&#10005;</button>
      </div>
      <div class="modal-body">
        <p style="color:var(--muted); margin-bottom:14px; font-size:0.84rem;" data-i18n="uni_desc">
          Remove Hecos Python packages and autostart shortcuts. Local folders can be deleted afterwards.
        </p>
        <div class="panel" style="margin-bottom:12px;">
          <div class="opt-title" data-i18n="uni_smart_title">Remove Hecos Packages Only (Safe)</div>
          <div class="opt-desc" style="margin:4px 0 12px;" data-i18n="uni_smart_desc">Uninstalls only packages declared in Hecos pyproject.toml and disables autostart.</div>
          <button class="btn btn-danger" onclick="runUninstall('smart')" data-i18n="uni_smart_btn">Remove Hecos Only</button>
        </div>
        <div class="panel" style="border-color:rgba(239,68,68,0.4);">
          <div class="opt-title" style="color:var(--red);" data-i18n="uni_wipe_title">Full Python Environment Wipe</div>
          <div class="opt-desc" style="margin:4px 0 12px;" data-i18n="uni_wipe_desc">Removes ALL pip packages from this Python interpreter. Use only if Python is dedicated to Hecos.</div>
          <button class="btn btn-danger" onclick="runUninstall('wipe')" data-i18n="uni_wipe_btn">Full Environment Wipe</button>
        </div>
        <div class="log-box" id="uninstall-log" style="display:none; height:140px; margin-top:12px;"></div>
      </div>
      <div class="modal-foot">
        <button class="btn btn-secondary" onclick="closeModal('uninstall-modal')" data-i18n="btn_close">Close</button>
      </div>
    </div>
  </div>

{get_wizard_script(status_json, token_json, initial_lang_json)}
</body>
</html>"""
        self.send_html(html)
