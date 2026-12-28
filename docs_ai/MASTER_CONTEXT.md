# MASTER CONTEXT - Hecos

Questo documento stabilisce le regole d'oro per l'evoluzione e la manutenzione di Hecos-Core. Deve essere consultato prima di ogni modifica strutturale.

## Regole Globali

### 1. Integrità delle Funzionalità
- **DIVIETO ASSOLUTO** di rimuovere funzionalità esistenti senza una discussione documentata.
- Ogni modifica deve preservare la retrocompatibilità con la CLI, la WebUI e i Plugin esistenti.

### 2. Fonte di Verità
- I file in `capabilities/*.json` sono la fonte di verità ufficiale per ciò che il sistema "sa fare".
- Ogni volta che viene aggiunta una funzione (nuovo plugin, nuova rotta API, nuovo comando CLI), essa **DEVE** essere registrata nei file delle capabilities.

### 3. Allineamento e Mismatch
- Se durante l'analisi del codice si riscontra una discrepanza tra il codice reale e i file in `capabilities/*.json`, la priorità è segnalare il mismatch e aggiornare la documentazione.
- Non implementare mai soluzioni "fantasma" che non siano tracciate nel sistema di documentazione.

### 4. Sicurezza e Rischio
- Le capacità marcate come `risk: high` (es. `EXECUTOR`, `FILE_MANAGER`) richiedono estrema cautela. 
- Non allentare mai i vincoli di sicurezza di queste capacità senza autorizzazione esplicita.

---

> [!IMPORTANT]
> Hecos-Core is currently at **`v0.59.0` (Phase II: Ghost Fire)** — a **Helping Companion System** (*personal AI operating layer*). Core standards that MUST be documented and preserved across changes include:
> - **Architecture**: decoupled Python Core (`hecos/core/`, 29 subsystems), built-in modules (`hecos/modules/`, 19 modules), and extensible HPM packages (`hecos/hpm/` — multi-store: `Hecos Official`, `Hecos Elite`, custom/private repos).
> - **WebUI**: **Flask-based** (`hecos/modules/web_ui/server_flask.py`, Blueprints) — NOT FastAPI.
> - **Configuration**: **Pydantic + YAML** (`hecos/config/data/*.yaml`) for Core; **Pydantic + TOML** (`HPMBaseConfigManager`) for HPM packages.
> - **Autonomy & Perception**: **Proactive Companion & Live Radar** (`hecos/core/proactive`), **Event Bus** (`hecos/core/events`), **Companion Flow Packs** (`hecos/core/flows_packs`), **Vision Core & Continuous Live Vision** (`hecos/core/vision_core`), **Multimodal Action Plans** (`hecos/core/action_plans`), and **Global Presets** (`hecos/core/global_presets`).
> - **Security & Privacy**: **Hecos PKI (HTTPS Root CA)**, **3-Tier Privacy Architecture** (`Normal`, `Auto-Wipe`, `Incognito`), **Multi-User Auth** & isolated per-user **Vaults** (`hecos/memory/`), **Multi-Registry MCP Discovery Hub**, and **AST Code Jail** (`executor`).

