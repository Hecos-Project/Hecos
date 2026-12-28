# CAPABILITY RULES & DEFINITIONS

Definizione dei parametri e della struttura del sistema delle capacità.

## Struttura della Capability (JSON)

Ogni entry nei file `capabilities/*.json` deve seguire questo schema rigoroso (architettura Blueprints):

```json
{
  "id": "identificativo_univoco",
  "description": "Spiegazione chiara di cosa fa",
  "risk": "low | medium | high",
  "available_in": ["cli", "web", "ai", "plugin"],
  "implementation": {
    "core_files": ["lista dei file fisici principali, es: hecos/modules/<id>/main.py"],
    "entry_points": ["Come viene invocata l'azione, es: F5 / Plugin Call / Route"],
    "config_keys": ["Chiavi di configurazione associate nei file YAML/TOML (hecos/config/data/*.yaml)"]
  },
  "verification_step": "Istruzione breve per verificare a mano o via codice se la feature è funzionante.",
  "notes": "Dettagli tecnici o limitazioni"
}
```

> **NOTA PER IA**: Questo livello di dettaglio è OBBLIGATORIO per evitare "regressioni funzionali". Se un file referenziato scompare dal codebase, l'IA deve attivare un avviso di perdita di codice "Documentation/Code Mismatch".

## Livelli di Rischio

### 🔴 HIGH (Alto)
- Capacità che hanno accesso diretto al file system (scrittura/cancellazione).
- Capacità che eseguono comandi shell arbitrari.
- Capacità che gestiscono dati sensibili o credenziali.
*Esempi: EXECUTOR, FILE_MANAGER.*

### 🟡 MEDIUM (Medio)
- Capacità che modificano lo stato del sistema (reboot, reset memoria).
- Capacità che accedono a hardware periferico (Webcam, Microfono).
- Modifica delle configurazioni core.
*Esempi: WEBCAM, reboot_system, config_editor.*

### 🟢 LOW (Basso)
- Capacità puramente informative (Dashboard, Time, Weather).
- Interazioni sociali o di output (Personalità, TTS).
- Operazioni di sola lettura sicura.

## Regole di Sicurezza

1. **Sandboxing**: Le capacità ad alto rischio dovrebbero operare, dove possibile, entro cartelle specifiche (es. `data/`).
2. **User Confirmation**: Comandi distruttivi (Tabula Rasa) o pericolosi (Executor) dovrebbero richiedere una conferma utente, specialmente se invocati via AI.
3. **Visibility**: Lo stato di ogni capacità (Online/Offline) deve essere visibile nel registro centrale.

## Integrità dei Percorsi & Privacy (v0.59.0)

1. **Hermetic Storage**: È vietata la creazione di cartelle o file al di fuori della directory `hecos/` (eccetto file di configurazione/workspace approvati come `workspace/`).
2. **3-Tier Privacy Enforcement**: Tutte le operazioni di scrittura su disco devono rispettare la modalità di privacy attiva (`Normal`, `Auto-Wipe`, `Incognito`). Le sessioni `Auto-Wipe` e `Incognito` non devono mai persistere cronologia o media personali su disco.
3. **Centralized Paths**: Ogni operazione di I/O su file (Logs, Snapshots, Media, Action Plans) deve importare e utilizzare le costanti definite in `hecos.core.constants` (`LOGS_DIR`, `SNAPSHOTS_DIR`, `PLANS_DIR`, ecc.).
4. **Hardcoding Prohibited**: È severamente vietato calcolare percorsi relativi o assoluti tramite `os.path.join(..., "..", "logs")` o simili. Utilizzare sempre la costante dedicata.

---

> [!NOTE]
> Queste regole servono a garantire che Hecos rimanga un assistente potente ma sicuro.
