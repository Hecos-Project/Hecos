# DEVELOPMENT RULES - Hecos

Regole tecniche per lo sviluppo del sistema standalone (Flask-based).

## Standard di Sviluppo

### 1. Registrazione Capabilities
Ogni modulo Python che introduce una nuova interazione deve essere accompagnato da un aggiornamento nei file `capabilities/*.json`.

### 2. Coding & Documentation Language (MANDATORY)
- **English Only:** Tutto il codice sorgente (classi, funzioni, variabili) e TUTTI i commenti nel codice devono essere scritti in inglese.
- **No Translation:** Non tradurre termini tecnici nella lingua della conversazione. Il codebase deve essere internazionalizzato.

### 3. Architettura Modulare (Flask Blueprints + HPM)
Hecos è un ecosistema nativo e modulare (*Helping Companion System / personal AI operating layer*):
- Le interfacce Web (Chat, Config, Control Room, Extensions) devono essere sviluppate come **Flask Blueprints** dentro `hecos/modules/web_ui/` (server principale: `hecos/modules/web_ui/server_flask.py`).
- I moduli built-in risiedono in `hecos/modules/`; i pacchetti estensibili installati via HPM risiedono in `hecos/hpm/` (inclusi `plugin`, `app`, `core_module`, `extension`, `library`, `playbook`, `flow_packs`, ecc.).

### 4. Integrità e Sincronizzazione
- Il sistema segue un'architettura dove il nucleo (`main.py`) comunica con i Blueprints.
- Lo stato del sistema (`StateManager`) deve essere sempre sincronizzato tra i diversi moduli web e il core.

### 5. Gestione Errori Web
- Ogni rotta Flask deve includere un blocco `try/except` che restituisca un errore loggato correttamente.
- Non far mai crashare il server principale per un errore in un plugin.

### 6. Configurazione Persistente (YAML / TOML + Pydantic)
- Il sistema ha deprecato `config.json`: il **Core** usa schemi **Pydantic v2** serializzati in `.yaml` dentro `hecos/config/data/` (`system.yaml`, `audio.yaml`, `companion.yaml`, `vision.yaml`, ecc.).
- I pacchetti **HPM** usano schemi **Pydantic + TOML** tramite `HPMBaseConfigManager` (`hecos/core/package_manager/config.py`).
- Nessuna modifica raw va fatta al JSON storico.

### 7. Mobile Responsiveness (MANDATORY)
- Tutte le interfacce WebUI devono essere **Responsive**. Utilizzare media query per garantire il corretto funzionamento su schermi ≤ 768px.
- La navigazione principale su mobile deve passare attraverso il **Menu Hamburger** (off-canvas).

### 8. Internationalized Scripts (I18N)
- Tutti i file di avvio e utility (`.bat`, `.sh`, `.py`) devono mostrare messaggi di log e istruzioni esclusivamente in **Inglese**.
- Questo garantisce la compatibilità cross-platform e l'accessibilità internazionale.

### 9. Secure Contexts (PKI)
- Con l'introduzione di **Hecos PKI**, gran parte del traffico WebUI avviene su HTTPS.
- Utilizzare percorsi assoluti (quando possibile via Flask `url_for`) per gli asset e caricare i file tramite protocolli sicuri per evitare avvisi di "Contenuto Misto" sui browser moderni.

---

> [!WARNING]
> La modifica del `plugin_loader.py` (Kernel) può compromettere l'intero ecosistema. Procedere con test isolati.

### 10. HPM Backup Contract (MANDATORY for packages with persistent data)

Any HPM package that stores user data **must** opt into the Global Backup system by declaring a `[backup]` section in its `hpkg_manifest.toml`.

#### Required fields

```toml
[backup]
enabled            = true
backup_endpoint    = "/api/<package-id>/backup"   # POST → must return { ok: bool, data: any }
restore_endpoint   = "/api/<package-id>/restore"  # POST ← receives { data: any }
icon               = "📦"                         # optional — emoji shown in the UI
```

#### API contract

| Endpoint | Method | Description |
|---|---|---|
| `backup_endpoint` | `POST` | Export all package data. Return `{"ok": true, "data": <serializable>}`. |
| `restore_endpoint` | `POST` | Import data from backup. Receives `{"data": <serializable>}`. Return `{"ok": true}`. |

#### How discovery works

1. `orchestrator.get_backup_fns()` scans every `hpm/<package>/hpkg_manifest.toml` at runtime.
2. Packages with `[backup] enabled = true` and a valid `backup_endpoint` are registered via `_make_hpm_backup_fn()`.
3. `orchestrator.get_backup_metadata()` returns icon + label for each discovered package.
4. `GET /hecos/api/backup/config` exposes `modules_meta` to the frontend.
5. `backup_panel.js → backupLoadConfig()` renders module checkboxes **dynamically** — no hardcoded list needed.

> [!IMPORTANT]
> Never add a new HPM package to the hardcoded arrays in `backup_panel.js` or `api.py`. The discovery system handles it automatically through `hpkg_manifest.toml`.

### 11. HPM Package Extraction (Standalone Modules)

When extracting a legacy built-in module to a standalone HPM package, strictly follow these rules:

1. **Standalone Configuration (`<id>_config.toml`)**:
   HPM packages MUST manage their own configuration via a private `.toml` file. Never write to Hecos core `plugins.yaml`. When extracting a package, ensure you completely remove its legacy configuration block from `config/data/plugins.yaml` to avoid cluttering the system.

2. **Hot-Reloading and Imports**:
   If a package exposes an API route (e.g. `web/routes.py`) that hot-reloads the package logic (`main.py`) after a config change, do **NOT** use relative imports inside `main.py` if you plan to import it directly via `sys.path` hacks. Instead, either use absolute imports across the package, or load `main.py` using `importlib.import_module(f"hpm.{package_id}.main")` to maintain the package context.

3. **Array of Objects in Manifest**:
   Complex manifest properties like `[[slash_commands]]` or `[[tool_schema]]` must be declared as TOML array of tables. The HPM Installer will automatically read them from `hpkg_manifest.toml` inside the package archive.

### 12. HPM Official Guide, Quick Reference & Presenter Tips Contract (MANDATORY)

Every operational HPM package (`plugin`, `app`, `core_module`, `widget`, `extension`) **and** every built-in Core module must ship self-contained official documentation so users can discover features, shortcuts, and voice commands without bloating the Hecos Core Wiki.

#### Required files & manifest fields

1. **Official `README.md`** (English, at the package root, declared via `readme = "README.md"`):
   Must include clear sections for **Overview**, **Key Features**, **Commands / Voice Examples**, **Shortcuts** (when applicable), and **Configuration / Dependencies**. Never ship stub one-line READMEs (< 180 chars) on operational packages.
2. **Optional Specialist HTML Guide (`guide_html`)**:
   Only for highly complex modules (e.g. `webcam_feed_pro`, `document_reader`, `net_search`, `flows`, `browser_automation`, `pc_automation`), bundle a self-contained HTML guide (e.g. `docs/guide.html`) and reference it in `[guide]`. `Read Docs` renders the HTML guide automatically (with tab switch to `README.md`), falling back cleanly to `README.md` when omitted.
3. **Structured `[guide]` block in `hpkg_manifest.toml`**:

```toml
[guide]
guide_html     = ""     # Optional relative path inside package, e.g. "docs/guide.html"
shortcuts      = ["Ctrl+Alt+Space — Read selected text in any app (press again to stop)"]
voice_examples = ["Read my latest document", "Stop reading"]
tips           = [
  "Select text in any Windows app and press Ctrl+Alt+Space to hear it with your active Hecos voice.",
  "Use the Float button to keep an always-on-top mini-player over your browser or editor."
]
```

#### Automatic discovery across Hecos

- **Module Manager → `View Capabilities`**: displays the `Official Quick Reference` card (`shortcuts`, `voice_examples`, `tips`) for both HPM packages and built-in Core modules.
- **Module Manager → `Read Docs`** (enabled for Core modules too) & **Config Panel `?` button**: opens the official `guide.html` (if declared) or `README.md`, with an optional **Listen in Document Reader** action.
- **Presenter Welcome & Tip of the Day**: on package install/update, Hecos broadcasts an official welcome summary to the Presenter; the Presenter's **Tip of the Day** engine rotates tips exclusively from currently installed and enabled modules.
- **Builder Enforcement**: `Hecos_HPM_Builder` (`scaffold.py`, `capabilities_gen.py`, `builder.py`) scaffolds `[guide]` automatically, verifies `guide_html` exists if declared, and warns if an operational package lacks a complete `README.md` or `[guide]`.

