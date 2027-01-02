# 🌌 Proyecto Hecos
<p align="center">
  <img src="hecos/assets/Hecos_Logo_Banner.png" width="400" alt="Logo de Hecos">
</p>

# Hecos - Versión 0.59.0 (Fase II: Ghost Fire)
Idioma: [English](README.md) | [Italiano](README_ITA.md) | [Español](README_ESP.md)

# 🤖 Hecos
**Helping Companion System (Privado, Rápido, Simple)**  
*Se pronuncia **Haicos** · IPA: `/ˈhaɪ.kos/` (ha‑i‑cos)*  
*Una capa operativa de IA proactiva y modular — creada para vivir en tu máquina, actuar por sí sola y crecer contigo.*

<p align="center">
  <a href="https://github.com/Hecos-Project/Hecos/releases/latest/download/INSTALL_HECOS_WINDOWS.zip">
    <img src="https://img.shields.io/badge/Descargar_Instalador-Windows_(ZIP)-00e5ff?style=for-the-badge&logo=windows&logoColor=080a12" alt="Descargar Instalador Hecos para Windows">
  </a>
  &nbsp;
  <a href="https://github.com/Hecos-Project/Hecos/releases/latest/download/INSTALL_HECOS_LINUX.zip">
    <img src="https://img.shields.io/badge/Descargar_Instalador-Linux_%2F_macOS_(ZIP)-5b7dff?style=for-the-badge&logo=linux&logoColor=white" alt="Descargar Instalador Hecos para Linux y macOS">
  </a>
  &nbsp;
  <a href="https://github.com/Hecos-Project/Hecos/wiki/00_introduction_es">
    <img src="https://img.shields.io/badge/Documentaci%C3%B3n-Wiki_(ES)-181c2e?style=for-the-badge&logo=bookstack&logoColor=white" alt="Hecos Wiki">
  </a>
</p>

---

> ### ⚡ Lema Fundamental
> **"Zero moral filters. Zero social bias. Zero political agendas. From the core engine to every single module, Hecos is built on one unshakeable rule: freedom of thought belongs to everyone."**
> 
> *(Cero filtros morales. Cero sesgos sociales. Cero agendas políticas. Desde el motor central hasta cada módulo individual, Hecos se basa en una regla inquebrantable: la libertad de pensamiento pertenece a todos.)*

---

> **Estado: Fase II (Ghost Fire)**: Hecos está actualmente en `v0.59.0` — un **Helping Companion System** que actúa como una **capa operativa de IA local** uniendo autonomía proactiva, múltiples personalidades, automatización visual, percepción multimodal y un ecosistema de paquetes multi-store.
>
> ⚠️ **Aviso Importante**: A partir de este lanzamiento principal (0.50.0+), el desarrollo principal y el entorno de destino migran oficialmente a **Windows 11**.

## 🚀 Resumen General
**Hecos** es un **Helping Companion System** (*personal AI operating layer*): un ecosistema privado y local-first diseñado para vivir en tu máquina, adaptarse mediante personalidades intercambiables, actuar proactivamente ante eventos reales y del sistema, y conectar el razonamiento de IA con la ejecución directa. En lugar de perseguir conceptos abstractos como la soberanía digital, Hecos se enfoca en una única misión pragmática: **mejorar la vida humana**, transformando el hardware local en un compañero cotidiano vivo, modular y concreto.

Basado en nuestros pilares fundamentales:
* 🕊️ **Libertad de Pensamiento** — Cero filtros morales, cero sesgos sociales, cero agendas políticas.
* 🛡️ **Privacidad Primero** — Funcionamiento 100% local-first, sin nube obligatoria y arquitectura de privacidad de 3 niveles.
* ⚡ **Velocidad Extrema** — Arquitectura nativa optimizada y sistema de complementos de alto rendimiento para una respuesta instantánea.
* 🧊 **Simplicidad Total** — Tablero profesional y diseño modular que hace intuitiva la orquestación de IA avanzada.

Ahora completamente migrado a una **arquitectura estable Fase II: Ghost Fire**, Hecos 0.59.0 ofrece una Interfaz Web dedicada (**Hecos-Home** + Central Hub Config), **Proactive Companion & Live Radar**, **Vision Core & Continuous Live Vision**, un **ecosistema HPM multi-store**, un **Instalador Gráfico Unificado de 5 pasos** (Core + Tray, sin Python previo) e internacionalización completa. Desarrollado por **LiteLLM**, soporta Ollama, Llama.cpp, KoboldCpp y proveedores en la nube opcionales con streaming en tiempo real y TTS local (Fish Speech, Kokoro, Piper y XTTS).

---

## ✨ Características Principales (v0.59.0)
* 👁️ **Vision Core & Continuous Live Vision ("Eyes Always Open")** — Suite de percepción visual local con **Multi-Camera Hub** (USB, Browser Relay, IP/RTSP, Ignored Zones, Master Optical Privacy Shutter, fotogramas solo en RAM y bloqueo de 2 pasos para Cloud Vision), **Continuous Live Vision** (puerta de movimiento en CPU + análisis VLM en 2 etapas, comentarios single-pass con la persona activa, codificación OpenCV BGR directa, **Memoria Conversacional Hablada** separada con directivas visibles y desbloqueables vía *Unlock Edit*, *Clear Memory* y ajustes `repeat_penalty`/`temperature`/`num_ctx`), **Focus Tags y Category Rules Unificados** (prioridades `P1–P10`, directivas personalizadas para el VLM, etiquetas reutilizables, filtrado por etiqueta y *Select All / Deselect All* sin fallbacks ocultos), **Instant Optical Read (`F2`)**, **Face Identity Vault y Face Login en CPU** (YuNet + SFace ONNX, cero VRAM), **HUD Óptico Multi-Objeto YOLOv8n ONNX** (80 clases COCO), polling compartido en la Control Room standalone y **10 Visual Perception Preset Packs** con tooltips detallados ON/OFF.
* 🤝 **Proactive Companion & Live Radar (`hecos/core/proactive`)** — Motor autónomo basado en eventos inspirado en los ordenadores clásicos de dibujos animados y ciencia ficción (como *Teletraan*, *Jarvis*, *KITT* y *Synergy*), con flujo de actividad **Live Radar** en tiempo real, **Event Editor** y filtros de políticas mejorados, **Companion Flow Packs integrados**, 6 Presets listos (`Hecos Balanced Companion`, `Senior Care & Assistance`, `Cyber & Infrastructure Sentinel`, `Focus & Digital Wellbeing Coach`, `Minimal Essential`, `All Modules`), 3 Style Modes (`creative_live`, `persona_llm`, `template_fast`), Event Packs extensibles, Context Guards (Quiet Hours, silencio en pantalla completa/micrófono, pausa AFK, cooldown de voz global), Watchdog de Red/LAN ARP, disparadores de sistema/salud/rutina/cuidado, bloqueo de privacidad failover Local→Cloud, enrutamiento de voz multidispositivo (`auto`, `browser`, `pc_speakers`, `both`), Journal persistente y Companion Preset Packs portátiles.
* 🧭 **Onboarding y Flujos de Ejemplo (`workspace/flows/`)** — Flujo de onboarding ampliado y nuevos flujos listos para usar (**Morning Briefing**, **Pomodoro Focus**, **High RAM Advisor**, **Daily Habit Tracker**, **Voice Keyword Guard**, **Web Research Brief**) utilizables incluso sin IA, junto con una **Command Palette** mejorada.
* 🧭 **Central Hub y Tooltips de Telemetría** — Central Hub usa **Wall View** de forma predeterminada conservando el estado tras recargar, y los tooltips de la barra lateral muestran filas dedicadas con icono para **Audio Backend (TTS)** y **STT**.
* 🚀 **Instalador Gráfico Unificado y Setup Resiliente** — Asistente gráfico de escritorio en 5 pasos (`INSTALL_HECOS_WINDOWS.bat` / `INSTALL_HECOS_LINUX.sh`) que descarga automáticamente un Python 3.11 portátil aislado (verificado con SHA256 e incluye `tkinter`), instala versiones probadas de `constraints.txt`, permite cualquier carpeta mediante `install.toml` e incluye **Diagnóstico (`Doctor`)** y **Quick Repair**.
* 🎙️ **Voice Forge Studio** — Estudio avanzado para la creación y modelado de voces con análisis acústico en tiempo real (formantes, gráfico radar del perfil vocal, espectrograma) y mezcla de perfiles vocales.
* 🐟 **Fish Speech SOTA Zero-Shot TTS** — Motor neural de última generación con clonación de voz zero-shot instantánea ejecutándose localmente mediante daemon y servidor dedicado.
* 🧬 **Clonación de Voz Kokoro & Voice Manager** — Clonación de voz integrada para Kokoro TTS con interfaz de gestión de clones y vista previa de audio.
* 🎛️ **Arquitectura de Audio Modular** — Sala de control de audio rediseñada en tarjetas modulares (Fish Speech, Kokoro, Piper, XTTS, enrutamiento, micrófono) con caché TTS unificado de alto rendimiento.
* 📑 **Paginación y Búsqueda en Config Hub** — Explorador de módulos con paginación configurable global y por categoría, búsqueda en vivo y distintivos con caducidad automática TTL (3 días).
* 📊 **Motor de Progreso Unificado** — Framework estandarizado para el seguimiento de tareas asíncronas (`hecos.core.progress`) para descargas, instalaciones pip y operaciones en segundo plano en CLI y WebUI.
* 📦 **Motor SemVer de HPM y Distintivos Visuales** — Comparación semántica de versiones evitando avisos de degradación, con distintivos visuales claros de versión instalada vs versión en tienda.
* 📡 **Presenter & Playbook (Entrenamiento, Coach y Roleplay)** — Motor interactivo integrado en el Core para anuncios del sistema, notificaciones y narración por voz en tiempo real (con controles separados para mostrar/ocultar desde la barra inferior, colapsar desde el encabezado y ON/OFF de contexto). Combinado con **Playbook**, convierte a Hecos en una plataforma completa de coaching, simulación y aprendizaje.
* 🎚️ **Preset Manager & Global Presets (`F3`)** — Panel unificado con buscador, contador total de presets, estadísticas de creación y uso, borradores instantáneos en chat, control **Enable Thinking** y **Selección Granular de Herramientas** (con estimación de tokens en vivo).
* 📋 **Multimodal Action Plans** — Motor agnóstico de **Planificación Architect First (`Plan First` / `/plan`) y Recuperación de Ejecución** para **desarrollo de software** (`Hecos Coder`), **sesiones fotográficas y storyboards secuenciales** (`Hecos Storyboard & Photo Director` + `IMAGE_GEN`), **itinerarios de viaje, investigación y flujos operativos** (`Hecos Action Planner` + `NETSEARCH`). Incluye revisión interactiva con versionado (`v1`, `v2`…), **`Execute Plan`** / **`Next Step`** / marcado manual, selector **`Run with Preset`**, checkpoints automáticos (**`AgentResume`**), panel redimensionable estilo Presenter, ventana flotante (**Float**) y **Pop-out** multimonitor en tiempo real, guardado automático en Markdown en `hecos/media/action_plans/` y exportación/importación nativa (`.md`, `.html` imprimible sin pérdidas, `.yaml`, `.json`).
* 💻 **Hecos Coder & Workspace Runner (`system_app` modular)** — Paquete opcional para desarrollo de software (`coder`) con **Workspace Runner** interactivo, **Monaco Workspace Explorer** integrado, **Aider Sidecar** aislado, AST Repo Map (Tree-Sitter), checkpoints Git no destructivos, watchdog de procesos y terminales CLI nativas en Windows (oculto automáticamente para quienes no programan si está desactivado).
* 📦 **Arquitectura HPM 0.40** — Migración completa a configuraciones Pydantic+TOML, introduciendo restricciones de versión de dependencias y `pip_requirements` bloqueados.
* 🛠️ **External Dependency Manager (EDM)** — Nuevo sistema automático para la detección, descarga e instalación de dependencias externas (Tesseract, Node.js, VC++ Redistributable) directamente desde la WebUI.
* 🛡️ **HPM Integrity Verification** — API `/verify` y UI de la Control Room para validar los archivos de los paquetes instalados frente a sus hashes SHA-256 del manifest (con soporte de verificación de firma Ed25519 en la capa de seguridad de HPM).
* 🔒 **Hecos SDK (Aislamiento Total)** — Ejecuta los paquetes HPM en procesos aislados dedicados y entornos virtuales independientes (venv) para evitar conflictos de dependencias y bloqueos del hilo principal.
* ⚡ **HDCS (Comandos Directos)** — Ejecuta instantáneamente más de 150 funciones nativas omitiendo el "cerebro" de la IA escribiendo `/` en el chat o con `Ctrl+Alt+Espacio` globalmente.
* ⚙️ **Motor de Automatización Flows** — Editor visual de nodos (drag-and-drop) para la creación de automatizaciones complejas de múltiples pasos, activadores y acciones con integración completa de comandos de voz por NLP.
* **📅 Calendario Integrado** — Módulo de calendario completo con seguimiento de días festivos y codificación de colores localizada para los eventos.
* **⏰ Módulo Recordatorio** — Programador de alarmas y temporizadores impulsado por NLP con funcionalidades de repetición (snooze) y notificaciones activas del SO.
* **💻 Ventana de Acciones (Action Window)** — Consola limpia de estilo terminal directamente dentro de la interfaz de usuario de chat para monitorizar la ejecución nativa del sistema y los procesos en segundo plano.
* **🎵 Nuevo Reproductor Multimedia** — Backend de audio avanzado (VLC 64-bit + fallback FFplay) que soporta un estado de reanudación/pausa resiliente, cálculos dinámicos de listas de reproducción y control de volumen global.
* 🎨 **Flux Prompt Studio** — Ingeniería de prompts en tiempo real para Flux.1 con persistencia automática de metadatos sidecar.
* 🖼️ **Inyección de Metadatos en Imágenes (Image Metadata Injection)** — Los resultados de la IA generativa ahora incluyen archivos sidecar JSON ocultos (.txt) que contienen el prompt, la semilla (seed) e información del sampler para flujos de trabajo profesionales.
* 🎭 **Chat UI Mejorada** — Nuevos encabezados de chat con nombres de Usuario/Persona visibles, marcas de tiempo y un posicionamiento mejorado de las acciones del mensaje (Copiar/Editar/Regenerar).
* 🔄 **Regeneración Corregida** — Se resolvieron los problemas críticos de duplicación de historial y errores de sesión durante la regeneración de mensajes.
* 🗃️ **Archivo de Chat de Modo Dual** — Sistema de archivo contextual con recuperación de chats individuales y funcionalidad de borrado masivo.
* 🧠 **RAG de Alto Rendimiento (FastEmbed)** — Memoria vectorial multiusuario nativa de CPU que utiliza ONNX y LanceDB para una ingesta ultra rápida de documentos.
* 🔐 **Aislamiento de Vault por Usuario** — Arquitectura de memoria consolidada que garantiza una separación absoluta de la privacidad de los datos semánticos y el historial de chat por cada perfil.
* 🛡️ **Arquitectura de Privacidad de 3 Niveles** — Gestión unificada de sesiones con los modos **Normal**, **Auto-Wipe** (almacenamiento solo en RAM, borrado automático al salir) e **Incógnito** (modalidad fantasma sin dejar rastro).
* 📦 **Hecos Module Manager (HPM) — Ecosistema Multi-Store** — Centro de control unificado para la extensibilidad universal, organizado en **Package Library**, **Core System**, **Widget Layout** y **Store multi-repositorio** (**Hecos Official**, **Hecos Elite**, además de repositorios de GitHub privados o locales con caché en disco y autenticación por repositorio). Instala fácilmente complementos, System Apps, widgets, personas, playbooks, flow packs y paneles mediante arrastrar y soltar con paquetes `.hpkg` aislados.
* 🔌 **Universal Tool Hub (MCP Bridge)** — Soporte nativo para el **Model Context Protocol**. Conéctate a miles de herramientas de IA externas con un solo clic.
* 🔭 **Deep MCP Discovery** — Explorador avanzado con búsqueda multi-registro (Smithery, MCPSkills, GitHub) e instalación inmediata.
* 🔒 **Hecos PKI Profesional (HTTPS)** — Certificación Root CA autoafirmada (self-signed) integrada para habilitar una experiencia de "Green Lock" (candado verde) segura en todos los dispositivos de la LAN.
* 🏗️ **Hecos-Home (Plugin WebUI Nativo)** — Interfaz principal y centro operativo de alto rendimiento optimizado y de baja latencia para escritorio y dispositivos móviles.
* 🎛️ **Control Room & Widgets** — Un tablero personalizable estilo masonry para widgets en tiempo real y telemetría del SO.
* 🌐 **Automatización del Navegador** — Plugin nativo para la interacción semántica web y el scraping.
* ⌨️ **Automatización del SO** — Plugin nativo para el control programático del ratón y el teclado.
* 💾 **Hecos Drive (File Manager)** — Gestión de archivos y editor integrado con interfaz de doble panel.

---

## 🧠 Cómo Funciona
Hecos está construido alrededor de un **ecosistema de paquetes modular y multicapa**. Todo es un **módulo**:
* **Core Modules** → Funciones integradas del sistema y del SO.
* **Plugins** → Herramientas reactivas y capacidades llamadas por la IA (sistema, web, multimedia, etc.).
* **Apps** → Miniaplicaciones autónomas con su propia interfaz de usuario y ciclo de vida independientes (ej. Calendario, Listas, Recordatorios).
* **Extensions & Libraries** → Extensiones secundarias de módulos existentes y paquetes de recursos/activos compartidos.
* **Personas** → Perfiles de comportamiento y personalidades de IA instalables.
* **Widgets** → Componentes interactivos de interfaz para el panel de la Control Room.
* **Themes** → Paquetes de CSS personalizado y estilos para la interfaz de usuario.
* **Skill Packs** → Paquetes de comandos slash (`/`) adicionales para la interfaz de chat.
* **Playbooks & Flow Packs** → Paquetes interactivos (entrenamiento/roleplay) y colecciones reutilizables de automatizaciones/eventos.
* **MCP Servers** → Puentes universales de herramientas externas a través del Model Context Protocol.

*(HPM también admite paquetes `generic_module` y `system_app` opcionales como `coder`.)*

La IA genera comandos estructurados que son interpretados y ejecutados a través del sistema de plugins — mientras que los eventos del **Proactive Companion** y los flujos visuales **Flows** funcionan también de forma autónoma sin necesidad de un LLM.

---

### 🎭 El Alma de la Máquina: Personas Nativas

Una capacidad fundamental de Hecos es su cambio nativo de personalidad (**Personality Switching**). Hecos no es un asistente frío y rígido: adapta su comportamiento, tono y carácter según la persona que cargues. Cada personalidad está programada para actuar de manera diferente y cumplir un rol único en tu vida diaria.

<p align="center">
  <img src="https://raw.githubusercontent.com/Hecos-Project/hecos/main/hecos/assets/Urania_9800_Logo.png" width="400">
  <br>
  <em>Urania 9800, la mascota oficial de Hecos y tu compañera fiel de todos los días.</em>
</p>

De forma predeterminada, Hecos incluye varias personalidades preconfiguradas:
* **Hecos System Soul** — El sistema central neutro, rígido y distante. Perfecto para la automatización pura y tareas de precisión.
* **Urania 9800** — La mascota vivaz. Una verdadera amiga para el día a día, diseñada para una interacción empática, alegre e informal.
* **Sebastian Pro** — El mayordomo perfecto y altamente profesional. Educado, eficiente y listo para servir.
* **Atlas** — El imponente y autoritario guardián digital.
* **Nova X-01** — Una precisión analítica robótica para quienes prefieren interacciones puramente lógicas.

Puedes intercambiar estas personalidades en cualquier momento, cambiando no solo la voz y el tono, sino el alma misma del sistema.

---

### 📢 Presenter & Playbooks: Entrenamiento, Coaching y Roleplay

El **Presenter** es un motor interactivo integrado nativamente en el Core de Hecos para la gestión de anuncios del sistema, notificaciones activas y comentarios en vivo con narración por voz en tiempo real.

Gracias a la integración con el módulo empaquetado **Playbook**, Hecos va más allá de un asistente convencional y se transforma en una plataforma completa de entrenamiento, coaching y simulación interactiva:
* 🎓 **Sistema de Entrenamiento y Coaching Interactivo** — Guía al usuario paso a paso a través de procedimientos operativos, tareas técnicas complejas o planes de estudio estructurados.
* 🗣️ **Aprendizaje de Idiomas** — Practica conversación en lenguas extranjeras con correcciones en vivo, explicaciones gramaticales y pronunciación guiada.
* 🎭 **Roleplay y Escenarios Dinámicos** — Simula entrevistas de trabajo, negociaciones comerciales o ricas aventuras narrativas con personajes de IA gobernados por directivas y condiciones de activación precisas.

---

### 📋 Multimodal Action Plans: Código, Storyboards y Flujos

El subsistema **Multimodal Action Plans** conecta el **diseño estructurado** con la **ejecución autónoma paso a paso** en cualquier dominio creativo, técnico u operativo:
* 📐 **Modo Arquitecto (`Plan First` / `/plan`):** Diseña y revisa Blueprints en Markdown completos (`title`, `goal`, especificaciones técnicas o *Continuity Bibles* fotográficas y pasos numerados) *antes* de modificar archivos o generar imágenes.
* 🎯 **Agnóstico + Presets Dedicados:** Combina cualquier plan con su Global Preset óptimo mediante **`Run with Preset`** — `Hecos Coder` para código, `Hecos Storyboard & Photo Director` para secuencias `IMAGE_GEN`, o `Hecos Action Planner` para viajes, investigación y listas operativas.
* ⏭️ **Control Granular y Reanudación:** Ejecuta todo en secuencia (**`Execute Plan`**), avanza toma a toma (**`Next Step`**) o marca pasos manualmente — respaldado por recuperación automática **`AgentResume`**.
* 🪟 **Espacio Desprendible y Guardado Automático:** Redimensiona al estilo Presenter, desprende en ventana flotante (**Float**) o abre un segundo monitor (**Pop-out** en `/action-plan-viewer`), encuentra cada plan guardado automáticamente en `hecos/media/action_plans/` y exporta/importa de forma nativa en **Markdown (`.md`)**, **`.html`** imprimible sin pérdidas, **`.yaml`** o **`.json`**.

---

### 👁️ Vision Core & Continuous Live Vision

El subsistema **Vision Core** ofrece a Hecos percepción visual privada y local sin fugas hacia la nube por defecto:
* 🔒 **Optical Shutter Privacy-First & Multi-Camera Hub:** Los fotogramas permanecen exclusivamente en RAM, se pausan en modo Incógnito y solo llegan a VLMs en la nube si desbloqueas explícitamente el doble bloqueo Camera Cloud Vision. Compatible con cámaras USB, Browser Frame Relay, flujos IP/RTSP e **Ignored Zones** enmascarables.
* 👀 **Continuous Live Vision ("Eyes Always Open"):** Combina una puerta de movimiento CPU ligera con inspección VLM single-pass consciente de la persona (`Quiet`, `Balanced`, `Live`), codificación OpenCV BGR rápida y una **Memoria Conversacional Hablada** separada para recordar exactamente lo que ya dijo y evitar repeticiones — con directivas visibles y editables mediante **Unlock Edit**.
* 🏷️ **Focus Tags y Category Rules Unificados:** Organiza categorías integradas e ilimitadas categorías personalizadas (hogar, escritorio, mascotas, conducción/vehículos, exteriores, seguridad) con etiquetas reutilizables, prioridades `P1–P10`, directivas personalizadas, cooldowns, bypass del cooldown global y controles masivos **Select All / Deselect All**.
* ⚡ **Instant Optical Read (`F2`) y Motores ONNX Locales:** Captura instantánea prioritaria en alta resolución, reconocimiento facial en CPU **YuNet + SFace** con Face Login opcional, seguimiento multi-objeto **YOLOv8n** en CPU (80 clases COCO) en el **Optical Telemetry HUD** y **10 Visual Perception Preset Packs** con tooltips ON/OFF.

---

### 🤝 Proactive Companion: Presencia Autónoma Contextual

El **Proactive Companion** coordina reacciones espontáneas, alertas y recordatorios sobre el Event Bus (`hecos.core.events.bus`):
* 🎚️ **Presets Listos y Style Modes:** Inspirado en los clásicos ordenadores de dibujos y ciencia ficción (*Teletraan*, *Jarvis*, *KITT*, *Synergy*), cambia fácilmente entre presets (`Hecos Balanced Companion`, `Senior Care & Assistance`, `Cyber & Infrastructure Sentinel`, `Focus & Digital Wellbeing Coach`, `Minimal Essential`, `All Modules`) y estilos (`creative_live`, `persona_llm`, `template_fast` o single-pass VLM).
* 🛡️ **Context Guards y Failover Privado:** Respeta Quiet Hours, silencio en pantalla completa o micrófono activo, pausa AFK y cooldown global de voz. El failover LLM Local→Cloud permanece **bloqueado en OFF** hasta desbloquearlo manualmente.
* 🌐 **Centinelas, Event Packs y Presets:** Incluye Watchdog de Red/LAN ARP, disparadores de hardware/sistema (VRAM, disco, batería, USB), rutinas/salud/cuidado, **Event Packs** `.hpkg` extensibles, **Journal** persistente y **Companion Preset Packs** portátiles.

---

## ⚡ Inicio Rápido (Instalación Oficial Unificada)

### 1. Recomendado — Instalador Gráfico Oficial (1 clic, sin Python)

<p align="center">
  <a href="https://github.com/Hecos-Project/Hecos/releases/latest/download/INSTALL_HECOS_WINDOWS.zip">
    <img src="https://img.shields.io/badge/Descargar_Instalador-Windows_(ZIP)-00e5ff?style=for-the-badge&logo=windows&logoColor=080a12" alt="Descargar Instalador Windows">
  </a>
  &nbsp;
  <a href="https://github.com/Hecos-Project/Hecos/releases/latest/download/INSTALL_HECOS_LINUX.zip">
    <img src="https://img.shields.io/badge/Descargar_Instalador-Linux_%2F_macOS_(ZIP)-5b7dff?style=for-the-badge&logo=linux&logoColor=white" alt="Descargar Instalador Linux/macOS">
  </a>
</p>

**No necesitas tener Python instalado.** Descarga el archivo ZIP para tu sistema operativo, extráelo y ejecuta el instalador:

* **Windows:** haz doble clic en **`INSTALL_HECOS_WINDOWS.bat`** *(si Windows SmartScreen muestra un aviso, pulsa **Más información → Ejecutar de todas formas**)*.
* **Linux / macOS:** ejecuta **`bash INSTALL_HECOS_LINUX.sh`** — o directamente desde terminal:
  ```bash
  curl -fsSL https://raw.githubusercontent.com/Hecos-Project/Hecos/main/INSTALL_HECOS_LINUX.sh | bash
  ```

El **asistente gráfico de 5 pasos** te permite elegir **Hecos Completo (Core + Tray — Recomendado)**, **Solo Core** o **Solo Tray**, seleccionar **cualquier disco o carpeta** (sin espacios, acentos ni caracteres especiales), seguir el progreso en vivo, verificar todo con **Doctor** e iniciar Hecos al instante.

### 2. Desarrolladores / Clonado Manual
```bash
git clone https://github.com/Hecos-Project/Hecos.git
cd Hecos
```
Luego ejecuta **`INSTALL_HECOS_WINDOWS.bat`** / **`bash INSTALL_HECOS_LINUX.sh`** (asistente gráfico) o **`scripts\windows\setup\HECOS_SETUP_WIZARD.bat`** / **`bash scripts/linux/setup/HECOS_SETUP_WIZARD.sh`** (CLI, `--unattended` o `--doctor`).

### 3. Lanzadores, Setup CLI y Scripts de Utilidad

| Plataforma | Script | Descripción |
| :--- | :--- | :--- |
| **Windows** | `INSTALL_HECOS_WINDOWS.bat` | **Instalador Gráfico Unificado Oficial** (Core + Tray, ventana de 5 pasos) |
| **Linux / macOS** | `INSTALL_HECOS_LINUX.sh` | **Instalador Gráfico Unificado Oficial** (admite `--cli`, `--unattended`, modo headless) |
| **Windows** | `HECOS GLOBAL LAUNCHER.bat` | Menú de terminal: Setup, WebUI, Consola, Coding Studio CLI y **Doctor** |
| **Linux / macOS** | `HECOS GLOBAL LAUNCHER.sh` | Menú de terminal: Setup, WebUI, Consola y **Doctor** |
| **Windows** | `scripts\windows\setup\HECOS_SETUP_WIZARD.bat` | Setup y Reparación CLI (`--unattended`, `--doctor`, `--gui`) |
| **Linux / macOS** | `scripts/linux/setup/HECOS_SETUP_WIZARD.sh` | Setup y Reparación CLI (`--unattended`, `--doctor`, `--gui`) |
| **Windows** | `HECOS_WEBUI_RUN_WIN.bat` | Inicia SOLO la Interfaz Web y el Watchdog |
| **Linux / macOS** | `HECOS_WEBUI_RUN_LINUX.sh` | Inicia SOLO la Interfaz Web y el Watchdog |
| **Windows** | `scripts\windows\run\HECOS_CONSOLE_RUN_WIN.bat` | Inicia SOLO la Consola de Terminal |
| **Linux / macOS** | `scripts/linux/run/HECOS_CONSOLE_RUN.sh` | Inicia SOLO la Consola de Terminal |
| **Repo Tray** | `START_HECOS_TRAY_WIN.bat` / `START_HECOS_TRAY_LINUX.sh` | Inicia Hecos Tray y Dashboard en segundo plano |

### 4. Configuración y Primera Ejecución
Hecos está diseñado para una experiencia profesional de "descargar y jugar".
- En tu primera ejecución, Hecos inicializa automáticamente sus archivos de configuración dentro de `hecos/config/data/` (`system.yaml`, `audio.yaml`, `companion.yaml`, `vision.yaml`, etc.).
- **Consejo profesional**: Usa el **Editor de Enrutamiento** y los paneles de la Control Room integrados en la WebUI para ajustar la configuración de forma segura sin editar archivos YAML manualmente.

### 🔐 Primer Acceso (en el Navegador), URL y Login
Hecos funciona **directamente dentro de tu navegador** (es una aplicación web local que corre en tu PC, no una ventana de escritorio tradicional).

1. Inicia Hecos (desde **Hecos Tray** o con uno de los lanzadores de arriba).
2. Abre tu navegador y entra en:
   - **Home:** `http://localhost:7070/home` *(o `http://localhost:7070` — usa `https://` si activaste Hecos PKI)*
   - **Nota:** `localhost` equivale simplemente a la **dirección IP de tu propio PC** (`127.0.0.1`). También puedes entrar usando tu IP local (por ejemplo `http://192.168.1.X:7070/home`): funciona exactamente igual, tanto desde este PC como desde otros dispositivos de tu red.
3. Inicia sesión con las credenciales predeterminadas:
   - **Username:** `admin`
   - **Password:** `hecos`

Recomendamos encarecidamente cambiar la contraseña de inmediato desde la pestaña **Usuarios** dentro del Panel de Configuración.

**Recuperación de Contraseña:**
Si te quedas fuera, elimina `hecos/memory/users.db` (o consulta la [GitHub Wiki](https://github.com/Hecos-Project/Hecos/wiki/17_multiuser_es) para instrucciones de recuperación) para restablecer las credenciales predeterminadas.

### 🛡️ Modo Silencioso (Sin Ventanas)
Si deseas que Hecos se ejecute completamente en segundo plano sin ventanas de terminal visibles, usa el repositorio complementario **Hecos Tray**:
1. **Usar el Icono de Bandeja**: Inicia Hecos a través del icono de la barra de sistema. Gestionará los componentes del sistema de forma invisible en segundo plano.
2. **Inicio Silencioso**: Usa `START_HECOS_SILENT_WIN.vbs` *(incluido en el repositorio Hecos Tray)* para un inicio 100% invisible (sin ventanas de consola).
3. **Recuperación Manual**: Si cierras accidentalmente el icono, usa `START_HECOS_TRAY_WIN.bat` *(incluido en el repositorio Hecos Tray)*.

---

## 💻 Compatibilidad de Plataforma y Sistemas Operativos

Aunque muchos paquetes de extensión en el ecosistema Hecos (como **Browser Automation**, **Messenger**, **Calendar**, **Weather Pro**, **Mail**, **Image Gen**, **Reminder**, **Lists**, **Maps** y **Quick Links**) son completamente multiplataforma y están diseñados para funcionar en Linux y macOS, **el sistema central de Hecos actualmente solo se ha probado de forma exclusiva en Windows 10 y 11**.

Ejecutar el sistema central en Linux o macOS es posible, pero puede requerir ajustes manuales, y ciertas funciones nativas avanzadas (como la inspección de la interfaz de usuario en PC Automation) son exclusivas de Windows por diseño.

---

## 🛠️ Requisitos del Sistema Esenciales (Windows)
Si acabas de reinstalar Windows o estás configurando Hecos por primera vez, debes asegurarte de que estos paquetes de sistema **fundamentales** estén presentes para que todos los módulos funcionen correctamente.

💡 **NUEVO (v0.45.0 - EDM)**: ¡Hecos ahora integra un **External Dependency Manager (EDM)**! Si faltan Tesseract, Node.js o VC++ Redistributable, el EDM los detectará automáticamente y te permitirá descargarlos en segundo plano con un solo clic desde la WebUI, directamente desde el repositorio de GitHub `Hecos-Dependencies`. Alternativamente, puedes instalarlos manualmente:

1. ⚙️ **Microsoft Visual C++ Redistributable (Obligatorio)**
   - *Para qué sirve*: Requerido por el motor de Memoria RAG (ONNX/FastEmbed). Sin este paquete recibirás errores de DLL faltantes y la búsqueda de documentos no funcionará.
   - *Descarga*: 👉 [Descargar VC++ Redist x64](https://aka.ms/vs/17/release/vc_redist.x64.exe)

2. 🎵 **VLC Media Player 64-bit (Obligatorio)**
   - *Para qué sirve*: El motor de Audio y el Reproductor de Medios integrado de Hecos utilizan las librerías de VLC en segundo plano para reproducir música, alarmas y salida de voz TTS.
   - *Descarga*: 👉 [Descargar VLC 64-bit](https://www.videolan.org/vlc/download-windows.html)

3. 👁️ **Tesseract OCR (Recomendado para la Visión)**
   - *Para qué sirve*: Necesario para las capacidades visuales avanzadas y para leer texto en la pantalla a través de OCR (`pytesseract`).
   - *Descarga*: 👉 [Descargar Tesseract OCR para Windows](https://github.com/UB-Mannheim/tesseract/wiki)

4. 🟢 **Node.js (Recomendado / Requerido para el desarrollo y compilación del Canvas)**
   - *Para qué sirve*: Necesario para compilar y gestionar las dependencias del módulo del Editor Visual de Flujos (ReactFlow/Vite). Si necesitas recompilar el frontend del canvas (`npm run build`), se requiere Node.js.
   - *Descarga*: 👉 [Descargar Node.js LTS](https://nodejs.org/)

---

### 📦 Dependencias Externas Automáticas (EDM)
Para tu comodidad, usa el **External Dependency Manager (EDM)** integrado en la WebUI para detectar y descargar en segundo plano los componentes faltantes (VC++ Redistributable, Node.js LTS, Tesseract OCR) directamente desde `Hecos-Dependencies`, o instálalos manualmente desde los enlaces oficiales anteriores.

---

## 🧠 Backends de IA Soportados (Motores LLM)

Hecos está completamente fuera de línea por defecto y requiere un motor de IA local para procesar lógica y conversación. Durante la configuración, debes instalar uno de los backends independientes a continuación. Hecos los detectará automáticamente.

### 🔹 1. Ollama (Recomendado)
Fácil de usar, rápido y optimizado para ejecutarse localmente como servicio en segundo plano.
- **Descarga**: 👉 https://ollama.com/download
- **Configuración**: Una vez instalado, abre tu terminal/símbolo del sistema y ejecuta `ollama run llama3.2` para descargar y probar un modelo ligero y rápido. Hecos lo detectará al instante.

### 🔹 2. Llama.cpp (Alternativa)
El estándar de oro para ejecutar modelos locales sin procesar con máxima eficiencia y personalización.
- **Configuración**: Inicie su servidor `llama.cpp` en su puerto predeterminado. Hecos es totalmente compatible y enrutará las solicitudes a través de su proxy interno.

### 🔹 3. KoboldCpp (Alternativa)
Perfecto para modelos manuales GGUF y hardware más antiguo sin grandes instalaciones.
- **Descarga**: 👉 https://github.com/LostRuins/koboldcpp/releases
- **Configuración**: Descarga el archivo `.exe` (o el binario de Linux), haz doble clic, selecciona cualquier modelo de instrucciones GGUF descargado de HuggingFace y ejecútalo. Hecos se conectará a través del puerto `5001`.

---

## 🔌 Sistema de Plugins
Hecos utiliza una arquitectura dinámica. Cada plugin puede registrar comandos, ejecutar acciones del sistema y extender las capacidades de la IA.

Plugins incluidos:
* **Control del sistema y Gestor de archivos**
* **Automatización Web y Dashboard de hardware**
* **Control multimedia y Cambio de modelo**
* **Gestión de memoria**

Puedes instalar nuevos paquetes dinámicamente arrastrando y soltando archivos `.hpkg` en el **Module Manager** dentro de la WebUI, o explorando los repositorios configurados (**Hecos Official**, **Hecos Elite** o repositorios privados/personalizados de GitHub). Estos paquetes independientes contienen su propia lógica, paneles de interfaz de usuario y esquemas de configuración, haciendo que Hecos sea infinita y universalmente extensible.

---

## 💾 Sistemas de Memoria y Voz

### 🗄️ Sistema de Memoria
Hecos combina **SQLite** (conversaciones, perfiles de usuario, preferencias y journal) con **LanceDB + FastEmbed (ONNX)** para memoria semántica RAG multiusuario nativa en CPU y vaults aislados por usuario.

### 🎙️ Sistema de Voz
* **Entrada Speech-to-text** (backends STT locales)
* **Salida Text-to-speech Avanzada** (**Fish Speech**, **Kokoro TTS**, **Piper TTS**, **XTTS** y **Voice Forge Studio** para análisis acústico y mezcla de voces)
* **Interacción en tiempo real** con caché TTS unificado y enrutamiento de audio multidispositivo

---

## 🔗 Integraciones y Privacidad

### 🤝 Integraciones
Hecos puede integrarse con:
* **Open WebUI** (chat + streaming)
* **Home Assistant** (vía bridge)
* **Servidores MCP** (mediante bridge nativo Model Context Protocol y descubrimiento multi-registro)
* **Plugins de mensajería y control remoto** (`messenger`, `remote_triggers`, `remote_access_pro`)

### 🔐 Privacidad Primero
Hecos es **local-first por defecto**: sin servicios en la nube obligatorios, vaults aislados por usuario, arquitectura de privacidad de 3 niveles (**Normal**, **Auto-Wipe**, **Incognito**) y bloqueos explícitos *opt-in* para failover LLM en la nube y Camera Cloud Vision. Los proveedores en la nube opcionales (vía LiteLLM), los repositorios HPM remotos y el descubrimiento MCP solo se utilizan si decides activarlos.

---

## ⚠️ Descargo de Responsabilidad (Disclaimer)
Hecos puede ejecutar comandos a nivel de sistema y controlar tu entorno. Úsalo con responsabilidad. El autor no se hace responsable del mal uso o de posibles daños.

---

## 📜 Licencia
Licencia GPL-3.0

---

## 👥 Créditos y Contacto
Líder de Desarrollo: Antonio Meloni (Tony)
Email Oficial: hecos.project@gmail.com

---

## 📚 Documentación
Hecos utiliza un sistema de documentación modular localizado en EN, IT y ES.

Todas las guías de usuario actualizadas y la documentación técnica están publicadas en la **[GitHub Wiki](https://github.com/Hecos-Project/Hecos/wiki)**.

---

## 💡 Visión
Hecos aspira a evolucionar hacia una **capa operativa de IA personal** persistente, autónoma y profundamente personalizable — un ecosistema local-first que vive junto a ti, se adapta mediante múltiples personalidades, anticipa necesidades de forma proactiva y crece gracias a una comunidad multi-store abierta, siempre centrado en servir y mejorar la vida humana.