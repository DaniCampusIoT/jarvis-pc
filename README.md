# Jarvis PC

**Asistente de escritorio por voz y teclado para Windows y Linux**, con IA local o en la nube,
memoria persistente, aprendizaje de costumbres y control remoto desde Telegram.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Plataformas](https://img.shields.io/badge/plataformas-Linux%20%7C%20Windows-informational)
![IA](https://img.shields.io/badge/IA-Claude%20%7C%20Gemini%20%7C%20Ollama%20(local)-8A2BE2)
![Estado](https://img.shields.io/badge/estado-activo-success)

Jarvis entiende órdenes en español por voz («oye Jarvis…»), por atajos de teclado, desde un panel web
o desde el móvil. Resuelve al instante y sin conexión todo lo que puede con reglas locales, y solo
recurre a la IA cuando hace falta; prioriza el modelo local para que sea rápido, privado y barato.

---

## Índice

1. [Características](#características)
2. [Requisitos](#requisitos)
3. [Despliegue paso a paso](#despliegue-paso-a-paso)
   1. [Obtener el código](#1-obtener-el-código)
   2. [Instalación automática](#2-instalación-automática-recomendada)
   3. [Instalación manual](#3-instalación-manual)
   4. [Modelos de voz](#4-modelos-de-voz)
   5. [Inteligencia artificial](#5-inteligencia-artificial)
   6. [Configuración](#6-configuración)
   7. [Comprobar la instalación](#7-comprobar-la-instalación)
   8. [Primer arranque y arranque automático](#8-primer-arranque-y-arranque-automático)
   9. [Integraciones opcionales](#9-integraciones-opcionales)
   10. [Componentes opcionales](#10-componentes-opcionales)
4. [Uso](#uso)
5. [Funciones](#funciones)
6. [Actualizar, mantener y desinstalar](#actualizar-mantener-y-desinstalar)
7. [Solución de problemas](#solución-de-problemas)
8. [Arquitectura](#arquitectura)
9. [Privacidad y seguridad](#privacidad-y-seguridad)
10. [Desarrollo](#desarrollo)
11. [Hoja de ruta](#hoja-de-ruta)

---

## Características

| | |
|---|---|
| 🎙️ **Voz offline** | Palabra de activación con Vosk/openWakeWord, transcripción con Whisper (CPU o GPU) y voz neuronal con Piper. Empieza a hablar mientras la IA aún escribe y se le puede interrumpir. |
| ⌨️ **Teclado** | Atajos globales (`Ctrl+Alt+J` hablar, `Ctrl+Alt+K` escribir, `Ctrl+Alt+M` silenciar), consola interactiva y dictado en cualquier ventana. |
| 🧠 **IA híbrida** | Claude, Gemini y modelos locales con Ollama. El modo automático reparte cada petición al modelo adecuado y usa el local primero si quieres. Todas las funciones de Jarvis son herramientas para la IA. |
| ⚡ **Reglas primero** | Cientos de órdenes se resuelven por patrones, sin IA ni red: instantáneo y sin coste. |
| 📈 **Aprende de ti** | Detecta costumbres y secuencias, memoriza las frases que la IA resolvió para responderlas después sin IA, y propone automatizaciones. |
| 📱 **Telegram** | Menú con botones, notas de voz, fotos, documentos, gráficas del PC, capturas y avisos en el móvil. |
| 🎵 **Spotify a fondo** | Reproducir, cola, me gusta, listas, dispositivos, estadísticas y temporizador de sueño. |
| 🧩 **Integraciones** | Gmail, Google Calendar y Contactos, GitHub, Home Assistant, correo IMAP/SMTP, calendarios iCal. |
| 🤖 **Encargos y automejora** | Tareas largas en segundo plano con informe, y Jarvis puede programarse mejoras a sí mismo, probarlas e instalarlas. |
| 🖥️ **Interfaz** | Icono en la bandeja, panel web local, avatar flotante y notificaciones de escritorio. |
| 🔒 **Seguro** | Las acciones sensibles piden confirmación, la API solo escucha en local con token y nada personal se sube al repositorio. |

---

## Requisitos

### Sistema

| | Mínimo | Recomendado |
|---|---|---|
| Sistema operativo | Linux (Debian/Ubuntu, Fedora, Arch) o Windows 10/11 | Ubuntu/Xubuntu 22.04+ (X11) o Windows 11 |
| Python | 3.10 | 3.11 – 3.14 |
| CPU / RAM | 4 núcleos, 8 GB | 8 núcleos, 16 GB o más |
| GPU | No necesaria | NVIDIA con 8 GB+ de VRAM para Whisper en CUDA y modelos locales |
| Disco | 2 GB | 15 GB (modelos de voz y de IA local) |
| Otros | Micrófono y altavoces (para la voz) | Git (necesario para actualizarse y automejorarse) |

> macOS tiene soporte básico (sin garantías).

### Cuentas y servicios (todos opcionales)

| Servicio | Para qué | Coste |
|---|---|---|
| [Ollama](https://ollama.com) | IA local y privada | Gratis |
| Cuenta de Claude / [Claude Console](https://platform.claude.com) | IA en la nube (Claude) y automejora (Claude Code) | De pago por uso o suscripción |
| [Google AI Studio](https://aistudio.google.com/apikey) | IA en la nube (Gemini) | Nivel gratuito |
| Bot de Telegram | Control desde el móvil | Gratis |
| [Spotify for Developers](https://developer.spotify.com/dashboard) | Control de Spotify | Gratis (Premium para reproducir) |
| Google Cloud | Gmail, Calendar y Contactos | Gratis |

---

## Despliegue paso a paso

### 1. Obtener el código

Clona el repositorio con **git**: así Jarvis puede actualizarse y automejorarse solo.

```bash
git clone https://github.com/DaniCampusIoT/jarvis-pc.git
```

```bash
cd jarvis-pc
```

### 2. Instalación automática (recomendada)

El instalador instala las dependencias del sistema, crea el entorno virtual `.venv`, instala los paquetes
de Python, descarga el modelo de voz en español, copia los archivos de configuración de ejemplo,
ejecuta un diagnóstico y ofrece activar el arranque automático.

**Linux** (Debian/Ubuntu, Fedora o Arch; pedirá tu contraseña para instalar paquetes del sistema):

```bash
bash scripts/instalar.sh --completo
```

**Windows** (PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1 -Completo
```

`--completo` / `-Completo` añade los extras de `requirements-extra.txt`: voz neuronal Piper (y su voz
española), openWakeWord, verificación de la voz del usuario, memoria semántica, calendario recurrente y
el avatar flotante. Sin esa opción se instala la versión ligera.

Tras el instalador, continúa en el [paso 5 (IA)](#5-inteligencia-artificial).

### 3. Instalación manual

<details>
<summary><b>Linux (Debian/Ubuntu)</b></summary>

```bash
sudo apt install python3-venv python3-tk espeak-ng libportaudio2 libnotify-bin playerctl \
  pulseaudio-utils wmctrl xdotool ffmpeg unzip curl git
```

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install --upgrade pip
```

```bash
.venv/bin/pip install -r requirements.txt
```

Extras opcionales (voz neuronal, avatar, memoria semántica…):

```bash
.venv/bin/pip install -r requirements-extra.txt
```

En Fedora usa `dnf` y en Arch `pacman` con los paquetes equivalentes (`scripts/instalar.sh` tiene la lista).

</details>

<details>
<summary><b>Windows</b></summary>

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install --upgrade pip
```

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

```powershell
.venv\Scripts\python -m pip install -r requirements-extra.txt
```

Para las notas de voz de Telegram instala también ffmpeg: `winget install Gyan.FFmpeg`.

</details>

> Si falta algún módulo o programa durante el uso, Jarvis lo instala solo y repite la orden
> (ver [Instala lo que le falta](#instala-lo-que-le-falta)).

### 4. Modelos de voz

| Modelo | Para qué | Cómo |
|---|---|---|
| **Vosk** (español) | Palabra de activación «oye Jarvis» | Lo descarga el instalador. A mano: [vosk-model-small-es-0.42](https://alphacephei.com/vosk/models), descomprimido en `models/` |
| **openWakeWord** | Activación neuronal «hey jarvis» | `requirements-extra.txt`. Puedes entrenar un modelo propio y ponerlo en `voz.oww_modelos` |
| **Whisper** | Transcripción | Se descarga solo la primera vez. Tamaño en `voz.whisper_modelo` (`small` por defecto; `medium` con GPU) |
| **Piper** | Voz neuronal | Con `--completo` se descarga `es_ES-davefx-medium`. Otras voces en [piper-voices](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES) (`.onnx` + `.onnx.json` en `models/`) |

**GPU NVIDIA (opcional)**: para transcribir con CUDA instala las librerías y pon `voz.whisper_device: cuda`:

```bash
.venv/bin/pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
```

Sin micrófono o sin modelos, Jarvis funciona igual por teclado, consola, panel y Telegram.

### 5. Inteligencia artificial

Jarvis funciona sin IA (solo reglas), pero con ella entiende lenguaje libre. Elige una opción en
`config.yaml` → `ia.proveedor`:

| Opción | Privacidad | Coste | Configuración |
|---|---|---|---|
| `ninguno` | Total | 0 | Nada (o arranca con `--sin-ia`) |
| `ollama` | Total: nada sale del PC | 0 | Instalar Ollama y un modelo |
| `anthropic` | Nube | Pago por uso | Sesión de Claude o clave de API |
| `auto` (por defecto) | Mixta, configurable | Optimizado | Cualquier combinación de las anteriores + Gemini |

**Ollama (local)** — instala [Ollama](https://ollama.com/download) y descarga un modelo de texto y,
si quieres que lea la pantalla, uno de visión:

```bash
ollama pull qwen2.5:7b
```

```bash
ollama pull qwen2.5vl:7b
```

Con 16 GB de VRAM o más, `qwen2.5:14b` da mejores respuestas. Pon el de visión en `ia.ollama_modelo_vision`.

**Claude** — la forma recomendada es iniciar sesión con la CLI `ant`
([guía de instalación](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)):

```bash
ant auth login
```

O bien añade `ANTHROPIC_API_KEY=...` a `.env`.

**Gemini** — crea una clave gratuita en [Google AI Studio](https://aistudio.google.com/apikey) y
añádela a `.env` como `GEMINI_API_KEY=...`. (La suscripción de la app de Gemini no incluye la API. En el
nivel gratuito, Google puede usar los datos para mejorar sus productos.)

**Modo `auto`** — reparte el trabajo: órdenes cortas al modelo rápido (Claude Haiku, Gemini o el local),
peticiones que requieren pensar a Claude Opus, y si un proveedor falla prueba el siguiente. Opciones útiles:

| Ajuste | Efecto |
|---|---|
| `ia.local_primero: true` | Las órdenes cortas van primero a Ollama; la nube queda de respaldo |
| `ia.privacidad_estricta: true` | Correo, documentos y contactos solo los ve el modelo local |
| `ia.presupuesto_mensual_usd` | Avisa al 80 % y al llegar al límite usa solo modelos gratuitos o el local |

### 6. Configuración

Copia los ejemplos (el instalador ya lo hace) y edita solo lo que quieras cambiar; lo que no pongas
usa el valor por defecto de `jarvis/settings.py`.

```bash
cp config.example.yaml config.yaml
```

```bash
cp .env.example .env
```

```bash
cp rutinas.example.yaml rutinas.yaml
```

```bash
cp apps.example.json apps.json
```

| Archivo | Contenido | ¿Se sube a git? |
|---|---|---|
| `config.yaml` | Ajustes: nombre, voz, IA, integraciones, ciudad del tiempo, perfiles… | No |
| `.env` | Secretos: tokens y claves de API | No |
| `rutinas.yaml` | Rutinas («modo trabajo»), automatizaciones con horario y disparadores por evento | No |
| `apps.json` | Alias de aplicaciones («el navegador» → firefox) | No |
| `data/` | Base de datos, tokens de OAuth, historial, informes | No |

Ajustes que conviene revisar al principio en `config.yaml`:

```yaml
nombre_usuario: Ana              # cómo te llama Jarvis
clima: {ciudad: Madrid}
voz:
  whisper_modelo: small          # medium o large-v3 si tienes GPU
  whisper_device: cpu            # cuda con GPU NVIDIA
ia:
  proveedor: auto                # ninguno | ollama | anthropic | auto
```

> **Nunca** pongas claves en `config.yaml` ni las subas al repositorio: van en `.env`, que está en `.gitignore`.

### 7. Comprobar la instalación

```bash
.venv/bin/python -m jarvis --diagnostico
```

Muestra qué componentes están disponibles (micrófono, Vosk, Whisper, voz, IA, integraciones…) y qué
falta. Para probar los altavoces:

```bash
.venv/bin/python -m jarvis --probar-voz
```

En Windows usa `.venv\Scripts\python` en lugar de `.venv/bin/python`.

### 8. Primer arranque y arranque automático

```bash
.venv/bin/python -m jarvis
```

Di **«oye Jarvis, qué hora es»** o pulsa `Ctrl+Alt+J` y habla. Para que arranque al iniciar sesión
(Linux XDG autostart, Windows o macOS LaunchAgent):

```bash
.venv/bin/python -m jarvis --instalar-autoarranque
```

### 9. Integraciones opcionales

Todas son opcionales e independientes. Cada una indica dónde va cada dato.

<details>
<summary><b>📱 Telegram (control desde el móvil)</b></summary>

1. En Telegram, abre [@BotFather](https://t.me/BotFather), envía `/newbot` y sigue los pasos. Te dará un **token**.
2. Añádelo a `.env`:
   ```
   TELEGRAM_BOT_TOKEN=123456:ABC...
   ```
3. Actívalo en `config.yaml`:
   ```yaml
   integraciones:
     telegram:
       activado: true
       chats_permitidos: []
   ```
4. Arranca Jarvis y escribe cualquier cosa a tu bot. Como tu chat aún no está autorizado, el bot te
   responde con tu **chat_id**.
5. Añádelo a `chats_permitidos: [123456789]` y reinicia Jarvis.
6. Escribe `/menu` para abrir el menú de botones.

Opciones: `reenviar_avisos` (`true`, `false` o `ausente`: solo cuando no estás delante del PC),
`carpeta_fotos`, `carpeta_documentos`. Las notas de voz necesitan `ffmpeg`.

</details>

<details>
<summary><b>🎵 Spotify</b></summary>

1. Entra en [Spotify for Developers](https://developer.spotify.com/dashboard) y crea una app.
2. En **Redirect URIs** añade exactamente `http://127.0.0.1:8888/callback` y marca **Web API**.
3. Copia el **Client ID** y el **Client secret** a `.env`:
   ```
   SPOTIPY_CLIENT_ID=...
   SPOTIPY_CLIENT_SECRET=...
   SPOTIPY_REDIRECT_URI=http://127.0.0.1:8888/callback
   ```
4. Reinicia Jarvis y pide algo de música. La primera vez se abre el navegador para que autorices el acceso.

Controlar la reproducción requiere **Spotify Premium** y tener Spotify abierto en algún dispositivo.
Sin credenciales, Jarvis abre la búsqueda en la app de Spotify.

</details>

<details>
<summary><b>📧 Gmail, Google Calendar y Contactos</b></summary>

1. En [Google Cloud Console](https://console.cloud.google.com/) crea un proyecto.
2. Habilita **Gmail API**, **Google Calendar API** y, para escribir a contactos por su nombre, **People API**.
3. Configura la **pantalla de consentimiento OAuth** (tipo *Externo*) y añádete como *usuario de prueba*.
4. Crea un **ID de cliente OAuth** de tipo **App de escritorio** y descarga el JSON como
   `data/google_credentials.json`.
5. Conecta la cuenta (abre el navegador):
   ```bash
   .venv/bin/python -m jarvis --conectar google
   ```

El permiso queda en `data/google_token.json`, solo en tu equipo. Para retirarlo, borra ese archivo o
revoca el acceso en tu cuenta de Google. Enviar correos, invitar a personas y archivar en bloque piden
confirmación.

</details>

<details>
<summary><b>🐙 GitHub</b></summary>

Con la CLI [`gh`](https://cli.github.com) instalada y con sesión iniciada:

```bash
.venv/bin/python -m jarvis --conectar github
```

O pon un token personal en `.env` como `GITHUB_TOKEN=...`.

</details>

<details>
<summary><b>🏠 Home Assistant</b></summary>

1. En Home Assistant: **Perfil → Tokens de acceso de larga duración → Crear token**.
2. `.env`: `HA_TOKEN=...`
3. `config.yaml`:
   ```yaml
   integraciones:
     home_assistant:
       url: http://homeassistant.local:8123
       entidades:                # alias opcionales
         luz del salon: light.salon
   ```

</details>

<details>
<summary><b>✉️ Correo IMAP/SMTP y calendarios iCal</b></summary>

Para un correo que no sea Gmail, usa una **contraseña de aplicación** (no la tuya):

```yaml
integraciones:
  correo: {imap: imap.ejemplo.com, smtp: smtp.ejemplo.com, usuario: tu@ejemplo.com}
  calendarios_ics: ["https://…/basic.ics"]   # dirección secreta en formato iCal
```

`.env`: `JARVIS_CORREO_PASSWORD=...`

</details>

### 10. Componentes opcionales

| Componente | Para qué | Instalación |
|---|---|---|
| Avatar flotante | Burbuja con mascota que muestra el estado | `pip install PySide6-Essentials` (incluido en `--completo`) |
| Navegador de Jarvis | La IA navega, rellena formularios y descarga facturas | `pip install playwright`, después `python -m playwright install chromium` e inicia sesión con `python -m jarvis --navegador` |
| Colocar ventanas | «Firefox a la izquierda y VS Code a la derecha» | Linux: `sudo apt install wmctrl` (X11). En Wayland/GNOME, extensión *Window Calls* |
| Automejora | Jarvis se programa mejoras | [Claude Code](https://claude.com/claude-code) instalado y con sesión iniciada (`claude` en el PATH) |
| Copias de seguridad | Copia incremental nocturna | `copias.destino`: disco externo, carpeta sincronizada o remoto de `rclone` |
| Ejecutable | Distribuir sin Python | `pip install pyinstaller`, después `pyinstaller jarvis.spec` (en cada sistema) |

> **Wayland**: los atajos globales de `pynput` no funcionan. Crea un atajo de teclado en tu escritorio
> que ejecute `python -m jarvis --enviar "orden"` o usa la [API local](#api-local). Para la mejor
> compatibilidad (atajos, ventanas, teclas simuladas) usa una sesión **X11**.

---

## Uso

### Línea de comandos

| Orden | Descripción |
|---|---|
| `python -m jarvis` | Voz + atajos + consola + panel + bandeja |
| `python -m jarvis --solo-texto` | Sin micrófono ni voz |
| `python -m jarvis --sin-voz` | Escucha, pero no habla (solo texto en pantalla) |
| `python -m jarvis --sin-ia` | Solo reglas locales |
| `python -m jarvis --perfil trabajo` | Arranca con un perfil de `config.yaml` |
| `python -m jarvis --enviar "qué tareas tengo"` | Envía una orden a un Jarvis en marcha |
| `python -m jarvis --diagnostico` | Comprueba la instalación |
| `python -m jarvis --probar-voz` | Frase de prueba por los altavoces |
| `python -m jarvis --conectar google\|github` | Conecta una cuenta |
| `python -m jarvis --navegador [URL]` | Abre el navegador de Jarvis para iniciar sesión en webs |
| `python -m jarvis --instalar-autoarranque` / `--quitar-autoarranque` | Arranque al iniciar sesión |
| `python -m jarvis --config ruta.yaml` / `-v` | Otro archivo de configuración / registro detallado |

### Formas de dar órdenes

- **Voz**: «oye Jarvis…» o `Ctrl+Alt+J`. Tras responder sigue escuchando unos segundos; di «gracias» para cerrar
  o «Jarvis» / «para» para interrumpirle.
- **Teclado**: `Ctrl+Alt+K` abre una caja de texto; la consola también acepta órdenes.
- **Panel web**: «abre el panel» o desde el icono de la bandeja.
- **Telegram**: texto, notas de voz, fotos, documentos o `/menu`.
- **API local**: desde scripts, Stream Deck o atajos del sistema.

---

## Funciones

### Qué sabe hacer

| Área | Ejemplos |
|---|---|
| Básico | «qué hora es», «qué día es hoy», «repite», «modo silencio», «ayuda» |
| Sistema | «estado del sistema», «qué programa consume más», «bloquea el PC», «suspende», «apaga el PC» / «cancela el apagado», «haz una captura», «¿tengo internet?» |
| Apps y archivos | «abre Spotify», «cierra chrome», «abre descargas», «busca el archivo presupuesto», «ordena las descargas» |
| Ventanas | «Firefox a la izquierda y VS Code a la derecha», «pon la terminal abajo», «guarda la disposición trabajo» |
| Multimedia | «volumen al 40», «pausa», «siguiente canción», «pon algo de chillout», «me gusta esta canción», «pasa la música al móvil» |
| Web | «busca recetas de paella», «pon en YouTube lofi», «quién fue Cervantes», «qué tiempo hace en Madrid», «noticias» |
| Tiempo | «temporizador de 10 minutos para la pasta», «recuérdame mañana a las 9 llamar a Ana», «qué recordatorios tengo» |
| Productividad | «apunta comprar pilas», «añade tarea enviar el informe», «dicta», «¿qué he copiado?», «traduce lo que he copiado», «concéntrame 50 minutos» |
| Cálculo | «calcula la raíz cuadrada de 56», «cuánto es el 15 % de 340» |
| Memoria | «recuerda que mi equipo es el Betis», «cuántos días faltan para mi cumpleaños», «qué sabes de mí», «qué suelo hacer» |
| Avisos | «avísame cuando termine la descarga», «avísame si la GPU pasa de 80 grados», «avísame si esto baja de 80 euros» |
| Pantalla | «¿qué pone aquí?», «resume esta página», «explícame este error» |
| Gmail y Calendar | «¿tengo correos nuevos?», «contesta a Ana que el lunes me va bien», «qué tengo mañana», «únete a la reunión» |
| Documentos | «resume el PDF que me he descargado», «qué dice el contrato sobre la fianza», «busca en mis documentos la fianza» |
| Domótica | «enciende la luz del salón», «baja la persiana», «pon la calefacción a 21 grados», «¿me he dejado algo encendido?» |
| GitHub | «notificaciones de GitHub», «mis pull requests», «crea una issue en usuario/repo…» |
| Encargos | «prepárame un informe con las ofertas de esta semana a partir de mis correos», «cómo va el encargo» |
| Contexto | «modo no molestar», «modo reunión», «me voy» / «ya estoy aquí», «cambia al perfil trabajo» |
| Jarvis | «actualízate», «¿qué mejorarías?», «quiero que aprendas a…», «abre el panel», «muestra el avatar» |
| Lo demás | Con IA: cualquier petición en lenguaje natural |

Varias órdenes en una frase también funcionan: «abre Spotify y pon algo de chillout».

### Telegram

`/menu` (o el botón fijo «🏠 Menú») abre un menú con submenús que se actualiza en el mismo mensaje:

| Menú | Contenido |
|---|---|
| 🖥 PC | Captura, estado, procesos, volumen, bloquear, limpiar, red, suspender / reiniciar / apagar (con confirmación) |
| 🎵 Música | Controles, qué suena, me gusta, algo parecido, favoritas, volumen de Spotify, cambiar de dispositivo, temporizador de sueño |
| 📊 Gráficas | CPU y RAM de la última hora, discos, foco de la semana, gasto de IA del mes |
| 📁 Archivos | Descargas, capturas y documentos recientes, enviados al chat al tocarlos |
| 📅 Mi día · 🏠 Casa · ⚙️ Jarvis | Resumen, agenda, correo, tareas, domótica, modo ausente, foco, IA, actualizaciones y automejora |

Además: **notas de voz** (Whisper en tu PC), **fotos** («descríbela», «copia el texto», «guárdala»),
**documentos** (resumir, preguntar, abrir en el PC, imprimir, borrar) y los archivos que generan las
órdenes (capturas, informes). Los botones no gastan IA.

### Modo ausente

Si bloqueas el PC o no lo usas durante `ausente.minutos` (10), Jarvis deja de hablar y envía los avisos al
móvil; al volver te resume lo que ha pasado. A mano: «me voy» / «ya estoy aquí».

### Spotify

| | Ejemplos |
|---|---|
| Reproducir | «pon algo de chillout» (lista del género), «pon música de Queen», «pon mi lista Gimnasio», «pon mis favoritas del mes» |
| Durante la canción | «¿qué suena?», «me gusta esta canción», «añade Wonderwall a la cola», «pon algo parecido», «pon el disco entero» |
| Control | «activa el aleatorio», «repite esta canción», «volumen de Spotify al 30», «adelanta 30 segundos» |
| Dispositivos | «pasa la música al móvil», «¿qué dispositivos hay?» |
| Estadísticas | «¿qué es lo que más escucho?», «¿qué canción sonaba antes?» |
| Otros | «crea la lista Viaje con esta canción», «sigue a este artista», «para la música en 30 minutos» |

### Encargos (modo agente)

«Encárgate de…», «prepárame un informe…» o «investiga…» lanzan un agente en segundo plano con las
mismas herramientas (correo, web, documentos, GitHub…). En modo `auto`, Opus planifica, varios modelos
ejecutan en paralelo y otro revisa el resultado. Al terminar avisa (también por Telegram) y guarda el
informe en *Documentos/Informes de Jarvis*. Un encargo nunca envía, borra ni toca el teclado: lo que
requeriría confirmación queda propuesto en el informe.

### Automejora

Jarvis puede programarse mejoras a sí mismo:

1. Pídeselo («quiero que aprendas a decirme el precio de la luz», «mejórate: …») o pregúntale
   **«¿qué mejorarías?»**: propone mejoras a partir de su historial (lo que a menudo acaba en la IA, las
   órdenes que fallan), sin gastar IA. Luego «haz la mejora 2».
2. Programa en una **copia aparte** (rama + `git worktree` en `data/automejora/`) con Claude Code en modo no
   interactivo y permisos limitados. El Jarvis en marcha no se toca.
3. **Pasa él mismo las pruebas**; si fallan, no aplica nada. Si pasan, te avisa con el resumen del cambio.
4. «**Aplica la mejora**» la integra, instala dependencias nuevas, la sube a GitHub (`automejora.subir`) y se
   reinicia. «Descarta la mejora» la borra.

La IA nunca lanza una automejora por su cuenta: solo cuando se lo pides tú. Cada mejora consume tokens de
tu cuenta de Claude.

### Instala lo que le falta

Si una orden falla porque falta un módulo de Python o un programa (wmctrl, ffmpeg, playerctl, xdotool…),
Jarvis lo instala, avisa y repite la orden: pip en su propio entorno; apt/dnf/pacman en Linux (la
contraseña, si hace falta, la pide la ventana del sistema) o winget en Windows. Solo instala lo que está
en `requirements*.txt` o en su lista de programas conocidos. Se desactiva con `dependencias.autoinstalar: false`.

### Otras funciones

<details>
<summary><b>Dictado, portapapeles, foco, avisos y burbuja</b></summary>

- **Dictado**: «dicta» y lo que digas se escribe donde esté el cursor. Entiende «punto y aparte», «nueva línea» y
  «borra eso»; termina con «fin del dictado».
- **Portapapeles**: «¿qué he copiado?», «pega el 3», «traduce / resume / corrige lo que he copiado». El historial
  solo vive en memoria.
- **Modo foco**: «concéntrame 50 minutos». Activa no molestar, avisa si abres distracciones y guarda estadísticas.
- **Avísame cuando…**: descargas, compilaciones, programas, temperatura o uso de GPU/CPU, batería, internet.
- **Burbuja**: suelta un archivo encima para resumirlo, traducirlo, describirlo o enviarlo al móvil. Un número
  rojo indica avisos pendientes.

</details>

<details>
<summary><b>Rutinas, automatizaciones y eventos</b></summary>

En `rutinas.yaml` defines rutinas («modo trabajo»), automatizaciones con horario («noticias a las 8:30 entre
semana») y disparadores por evento:

```yaml
eventos:
  - evento: auriculares_conectados
    ordenes: [volumen al 35, pon música de lofi]
  - evento: app_abierta
    app: code
    rutina: modo trabajo
```

Eventos disponibles: `inicio`, `bateria_baja` (`umbral`), `cargador_conectado/desconectado`,
`app_abierta/app_cerrada` (`app`), `usb_conectado/desconectado`, `auriculares_conectados/desconectados`,
`red_conectada/desconectada`. Ver `rutinas.example.yaml`.

</details>

<details>
<summary><b>Panel web, avatar y bandeja</b></summary>

- **Panel web** («abre el panel»): resumen del día, temporizadores, tareas, costumbres con botón
  *Automatizar*, atajos aprendidos, historial, editor de rutinas y pestañas de Correo, Agenda, Encargos,
  Sistema e IA (gasto por modelo y por día).
- **Avatar**: burbuja flotante cuyo color indica el estado (azul espera, verde escucha, naranja piensa,
  violeta habla, gris silencio). Clic para hablar, doble clic abre el panel, botón derecho para el menú.
- **Bandeja**: icono con el estado y accesos a panel, silencio, actualizaciones y salir.

</details>

<details>
<summary><b>Voz, perfiles, navegador, copias y documentos</b></summary>

- **Varias voces**: «aprende mi voz», «aprende la voz de Ana»: distingue quién habla y solo tu voz confirma
  acciones sensibles (`resemblyzer`).
- **Perfiles**: `perfiles:` en `config.yaml`; cada uno con su memoria (`data/perfiles/<nombre>/`) y rutinas
  (`rutinas.<nombre>.yaml`).
- **Navegador y precios**: «vigila el precio de <url>», «avísame si esto baja de 80 euros». Con Playwright,
  la IA maneja un navegador propio; comprar, pagar, enviar o borrar siempre piden confirmación.
- **Copias y mantenimiento**: copia incremental nocturna, «limpia el PC», «actualiza todo» (apt, snap,
  Flatpak o winget), aviso de disco lleno e informe semanal.
- **Documentos**: indexa el texto de PDF, Word, PowerPoint y OpenDocument de `documentos.carpetas` para
  buscar por contenido.

</details>

### API local

Escucha solo en `127.0.0.1:8765` y exige el token de `data/api_token`:

```bash
curl -X POST http://127.0.0.1:8765/orden -H "X-Jarvis-Token: $(cat data/api_token)" -d '{"texto": "modo trabajo"}'
```

### Plugins

Suelta un archivo en `plugins/` y el comando funciona por voz, teclado, Telegram y como herramienta de la IA:

```python
# plugins/mi_plugin.py
from jarvis.core.comandos import comando

@comando("saludar_a", "Saluda a alguien por su nombre.",
         patrones=[r"saluda a (?P<nombre>.+)"], ejemplos=["saluda a Ana"])
def saludar_a(ctx, nombre: str):
    return f"¡Hola, {nombre}!"
```

Con `peligroso=True` pedirá confirmación. Ver `plugins/ejemplo_plugin.py`.

---

## Actualizar, mantener y desinstalar

**Actualizar**: di «actualízate» o usa *Buscar actualizaciones* en la burbuja, la bandeja o el menú de
Telegram. Jarvis hace `git pull`, instala dependencias nuevas si cambiaron y se reinicia. Tu `config.yaml`,
`.env` y `data/` no se tocan. A mano:

```bash
git pull
```

```bash
.venv/bin/pip install -r requirements.txt
```

**Copia de seguridad de tus datos**: guarda `config.yaml`, `.env`, `rutinas.yaml`, `apps.json` y la carpeta `data/`.

**Desinstalar**:

```bash
.venv/bin/python -m jarvis --quitar-autoarranque
```

Después borra la carpeta del proyecto. Si conectaste Google, revoca también el acceso en tu cuenta de Google.

---

## Solución de problemas

| Síntoma | Causa probable | Solución |
|---|---|---|
| No reacciona a «oye Jarvis» | Falta el modelo Vosk o el micrófono no es el predeterminado | `--diagnostico`; descarga Vosk en `models/`; usa `Ctrl+Alt+J` mientras tanto |
| Corta antes de terminar de hablar | Umbral de silencio bajo | Sube `voz.umbral_silencio_rms` |
| Transcribe lento | Whisper en CPU | Usa un modelo más pequeño o `voz.whisper_device: cuda` con GPU |
| Voz robótica | No hay Piper | Instala `requirements-extra.txt` y la voz `es_ES-davefx-medium` |
| Los atajos no funcionan | Sesión Wayland | Usa X11 o un atajo del sistema con `--enviar` |
| «No encuentro abierta: firefox» | Wayland o falta `wmctrl` | Instala `wmctrl`, usa X11 o la extensión *Window Calls* en GNOME |
| Spotify no reproduce | Sin Premium, app cerrada o sin autorizar | Abre Spotify, dale al play una vez y repite; revisa la Redirect URI |
| El bot de Telegram no responde | Chat no autorizado o `activado: false` | Escribe al bot, copia el chat_id a `chats_permitidos` y reinicia |
| Notas de voz de Telegram fallan | Falta `ffmpeg` | `sudo apt install ffmpeg` (o deja que Jarvis lo instale) |
| No aparece el avatar | Falta PySide6 | `pip install PySide6-Essentials` |
| La IA no responde | Sin proveedor configurado o sin red | `--diagnostico`; revisa `ia.proveedor`, `ant auth login`, claves y que Ollama esté en marcha |
| La automejora no arranca | Falta Claude Code o no hay sesión | Instala Claude Code y ejecuta `claude` una vez para iniciar sesión |
| «No he podido actualizarme» | Cambios locales en el código | `git status` en la carpeta de Jarvis; guarda o descarta tus cambios |

Los registros están en `logs/`. Arranca con `-v` para un registro detallado.

---

## Arquitectura

```
jarvis/
├── __main__.py           arranque: voz, atajos, consola, API/panel, bandeja, avatar, Telegram
├── settings.py           valores por defecto + config.yaml
├── instalar.py           arranque automático (Windows, Linux XDG, macOS)
├── core/
│   ├── comandos.py       registro @comando: reglas regex + herramientas para la IA
│   ├── asistente.py      orquestador: confirmación → varias órdenes → reglas → atajos → IA
│   ├── memoria.py        SQLite: historial, datos, notas, tareas, recordatorios, atajos
│   ├── planificador.py   temporizadores, recordatorios, automatizaciones
│   ├── monitor.py        eventos y detección de reunión/juego
│   ├── automejora.py     programar, probar y aplicar mejoras de Jarvis
│   ├── dependencias.py   instalar módulos y programas que falten
│   ├── autoactualizar.py actualización desde git y reinicio
│   └── …                 ausente, foco, dictado, portapapeles, avisos_pc, ventanas
├── ia/                   agente (Claude, OpenAI-compatible, Ollama), orquestador multimodelo,
│                         uso y gasto, hábitos, memoria semántica, verificación de voz
├── io/                   voz (entrada/salida), teclado, API local + panel, bandeja, avatar,
│                         Telegram + menú
├── plataforma/           linux.py · windows.py · macos.py (misma interfaz)
└── skills/               órdenes por área: sistema, apps, web, multimedia, spotify, tiempo,
                          productividad, memoria, rutinas, documentos, google, ventanas…
```

**Flujo de una orden**: confirmación pendiente → varias órdenes en una frase → **regla** (instantánea,
offline) → **atajo aprendido** → **IA con herramientas**. Si la IA acaba de hacer una pregunta, la
respuesta va directa a ella. Cada orden se registra en `data/jarvis.db` para aprender hábitos.

---

## Privacidad y seguridad

- Voz, transcripción, memoria y hábitos se procesan **en local**. Con Ollama, también la IA.
- Apagar, reiniciar, cerrar programas, enviar correos o ejecutar comandos **piden confirmación**
  (caduca a los 30 s), también cuando lo propone la IA. Con la voz entrenada, solo tu voz confirma.
- La ejecución de comandos de terminal está **desactivada** por defecto (`seguridad.permitir_shell`).
- La API local y el panel escuchan solo en `127.0.0.1`, exigen un token aleatorio y rechazan otros `Host`.
- Telegram solo acepta órdenes de `chats_permitidos`.
- La huella de voz es un vector numérico; no se guarda audio.
- «¿Qué pone aquí?» envía una captura a la IA solo cuando lo pides (con Ollama, no sale del equipo).
- La automejora trabaja en una copia aislada, no puede tocar `.env` ni `data/` y no se aplica sin pruebas
  superadas y tu confirmación.
- Credenciales, configuración personal, modelos, datos y registros están en `.gitignore`.

---

## Desarrollo

```bash
.venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m pytest -q
```

```bash
ruff check jarvis tests --select E,F,W --ignore E501
```

Convenciones:

- Código, órdenes y mensajes en español.
- Cada orden nueva se registra con `@comando` en `jarvis/skills/` con patrones, ejemplos y prueba en `tests/`.
- **Reglas antes que IA**: si algo se puede resolver con un patrón, no debe gastar tokens; si hace falta IA,
  el modelo local primero y con el contexto mínimo.
- Nada de secretos en el código ni en el repositorio.

---

## Hoja de ruta

1. Calendario con escritura vía CalDAV / Microsoft Graph.
2. Entrenamiento guiado de una palabra de activación propia desde el panel.
3. Sugerencias de automatización por eventos («cada vez que conectas los auriculares pones música, ¿lo automatizo?»).
4. App móvil ligera (PWA) que use la API a través de un túnel seguro.
5. Actas de reuniones: grabar, transcribir y extraer acuerdos y tareas.
