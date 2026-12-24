# Jarvis PC 2.0

Asistente de escritorio **por voz y teclado** para **Windows y Linux** (macOS básico),
con IA opcional, memoria persistente y aprendizaje de tus costumbres.

- 🎙️ **Voz**: "Oye Jarvis" (Vosk, offline) + transcripción multilingüe (Whisper, offline).
- ⌨️ **Teclado**: atajos globales — `Ctrl+Alt+J` habla sin palabra de activación,
  `Ctrl+Alt+K` abre una cajita para escribir, `Ctrl+Alt+M` silencia — y consola interactiva.
- 🧠 **IA**: Claude (con búsqueda web) o un modelo **100% local con Ollama**. La IA usa
  todas las funciones de Jarvis como herramientas, así que entiendes lenguaje natural libre
  ("que no se me olvide comprar leche", "ponme algo para concentrarme y baja el volumen").
- 📈 **Aprende de ti** (todo en local): detecta costumbres por hora y día, secuencias
  habituales ("después de abrir VS Code sueles poner música") y frases nuevas que la IA
  resolvió, para responderlas después al instante y sin IA.
- 🔁 **Rutinas y automatizaciones** en un YAML: "modo trabajo", "buenos días a las 8:30"...
- 🔌 **Plugins**: suelta un `.py` en `plugins/` y tus comandos funcionan por voz, teclado e IA.
- 🌐 **API local** (`127.0.0.1:8765`) para lanzar órdenes desde scripts, Stream Deck o atajos de Wayland.
- 🔒 **Seguro**: apagar, reiniciar, cerrar programas, ordenar carpetas o ejecutar comandos
  siempre piden confirmación, también cuando lo propone la IA.

## Qué sabe hacer

| Área | Ejemplos |
|---|---|
| Básico | "qué hora es", "qué día es hoy", "repite", "modo silencio", "ayuda" |
| Sistema | "estado del sistema", "qué programa consume más", "bloquea el PC", "suspende", "apaga el PC" / "cancela el apagado", "haz una captura", "¿tengo internet?" |
| Apps y archivos | "abre Spotify" (detecta las apps instaladas), "cierra chrome", "abre descargas", "busca el archivo presupuesto", "ordena las descargas" |
| Multimedia | "volumen al 40", "sube el volumen", "pausa", "siguiente canción", "pon música de Queen" (Spotify) |
| Web | "busca recetas de paella", "pon en YouTube lofi", "abre github.com", "quién fue Cervantes" (Wikipedia), "qué tiempo hace en Madrid", "noticias" |
| Tiempo | "temporizador de 10 minutos para la pasta" (varios a la vez), "cuánto queda", "recuérdame mañana a las 9 llamar a Ana", "qué recordatorios tengo" |
| Productividad | "apunta comprar pilas", "añade tarea enviar el informe", "qué tareas tengo", "he terminado el informe", "escribe …" (teclea por ti), "lee el portapapeles" |
| Memoria | "recuerda que mi equipo es el Betis", "qué sabes de mí", "qué suelo hacer", "qué podría automatizar", "qué atajos has aprendido" |
| Rutinas | "modo trabajo", "automatiza noticias a las 8:30 entre semana", "recarga rutinas" |
| Lo demás | Con IA activada: cualquier cosa ("resúmeme lo que hay en el portapapeles", "¿cuánto es 15% de 340?", "¿quién ganó ayer el Madrid?") |

## Instalación

Requiere **Python 3.10+**.

### Windows

```powershell
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

### Linux (Debian/Ubuntu)

```bash
sudo apt install python3-venv python3-tk espeak-ng libportaudio2 libnotify-bin playerctl
```

```bash
python3 -m venv .venv && source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

> En **Wayland** los atajos globales de `pynput` no funcionan: crea un atajo en tu escritorio
> que ejecute `python -m jarvis --enviar "orden"` o use la API local.

### Modelo de palabra de activación

Descarga [vosk-model-small-es-0.42](https://alphacephei.com/vosk/models) y descomprímelo en
`models/`. Sin él, la voz funciona igual con el atajo push-to-talk (`Ctrl+Alt+J`).

### IA (opcional)

- **Claude**: inicia sesión con `ant auth login`, o define `ANTHROPIC_API_KEY` en `.env`
  ([CLI `ant`](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)).
  Por defecto usa `claude-opus-5-6` con esfuerzo `low` para que responda rápido por voz;
  si el modelo rechaza una petición, se reintenta automáticamente con un modelo alternativo.
- **100% local**: instala [Ollama](https://ollama.com), ejecuta `ollama pull qwen2.5:7b`
  y pon `ia.proveedor: ollama` en `config.yaml`.
- **Sin IA**: `ia.proveedor: ninguno` o arranca con `--sin-ia`.

### Configuración

```bash
cp config.example.yaml config.yaml       # ajustes (solo lo que quieras cambiar)
cp rutinas.example.yaml rutinas.yaml     # rutinas y automatizaciones
cp .env.example .env                     # claves (Spotify, Anthropic)
cp apps.example.json apps.json           # alias de apps (opcional)
```

Comprueba qué está disponible:

```bash
python -m jarvis --diagnostico
```

## Uso

```bash
python -m jarvis                  # voz + atajos + consola
python -m jarvis --solo-texto     # sin micrófono ni voz
python -m jarvis --sin-ia         # solo reglas locales
python -m jarvis --enviar "qué tareas tengo"   # orden a un Jarvis en marcha
```

`python main.py` sigue funcionando como antes.

### API local

```bash
curl -X POST http://127.0.0.1:8765/orden -H "X-Jarvis-Token: $(cat data/api_token)" -d '{"texto": "modo trabajo"}'
```

### Plugins

```python
# plugins/mi_plugin.py
from jarvis.core.comandos import comando

@comando("saludar_a", "Saluda a alguien por su nombre.",
         patrones=[r"saluda a (?P<nombre>.+)"], ejemplos=["saluda a Ana"])
def saludar_a(ctx, nombre: str):
    return f"¡Hola, {nombre}!"
```

Ese comando funciona por voz ("saluda a Ana"), por teclado y como herramienta de la IA.
Con `peligroso=True` pedirá confirmación. Ver `plugins/ejemplo_plugin.py`.

## Arquitectura

```
jarvis/
├── __main__.py         arranque: voz, atajos, consola, API, planificador
├── settings.py         valores por defecto + config.yaml
├── core/
│   ├── comandos.py     registro @comando → reglas regex + herramientas de IA
│   ├── asistente.py    orquestador: confirmaciones → reglas → atajos aprendidos → IA
│   ├── memoria.py      SQLite: historial, datos, notas, tareas, recordatorios, atajos
│   ├── planificador.py temporizadores, recordatorios, automatizaciones, sugerencias
│   └── tiempo.py       "en media hora", "mañana a las 9 y cuarto"...
├── ia/
│   ├── agente.py       Claude / Ollama con tool calling
│   └── habitos.py      aprendizaje de costumbres y secuencias
├── io/                 tts.py · voz_entrada.py · teclado.py · api_local.py
├── plataforma/         windows.py · linux.py · macos.py (misma interfaz)
└── skills/             basico, sistema, apps, web, multimedia, tiempo, productividad, memoria, rutinas
```

Flujo de una orden: **confirmación pendiente** → **regla rápida** (instantánea, offline) →
**atajo aprendido** → **IA con herramientas**. Cada orden se guarda en `data/jarvis.db`
para aprender hábitos. Nada de ese historial sale del equipo, salvo el resumen de
costumbres y los datos que pidas recordar, que se incluyen como contexto si usas Claude.

## Privacidad y seguridad

- Voz, transcripción, memoria y hábitos son **locales**. Con Ollama, también la IA.
- Acciones sensibles siempre con confirmación (y caducan a los 30 s).
- La ejecución de comandos de terminal está **desactivada** por defecto (`seguridad.permitir_shell`).
- La API local solo escucha en `127.0.0.1` y exige un token aleatorio (`data/api_token`).
- No se suben al repositorio credenciales, configuración personal, modelos, datos ni logs.

## Pruebas

```bash
pip install -r requirements-dev.txt && pytest
```

## Hoja de ruta (mejoras propuestas)

1. **Icono en la bandeja del sistema** (`pystray`) con estado (escuchando / pensando / silencio) y menú rápido.
2. **Panel web local** para ver historial, hábitos, editar rutinas y aprobar sugerencias de automatización con un clic.
3. **Wake word propio** con openWakeWord/Porcupine ("Jarvis" entrenado con tu voz) para menos falsos positivos.
4. **Voz neuronal** con Piper TTS (offline, mucho más natural que pyttsx3) y respuestas en streaming.
5. **Identificación de hablante**: que solo obedezca a tu voz para acciones sensibles.
6. **Contexto de pantalla**: "¿qué pone aquí?" → captura + visión de Claude; "resume esta página".
7. **Integraciones**: Google Calendar / Outlook, correo, Home Assistant (domótica), Telegram para órdenes desde el móvil.
8. **Disparadores por evento**: al conectar unos auriculares, al abrir una app, al bajar la batería del 20 %, al llegar un USB.
9. **Detección de contexto**: modo "reunión" (silencia notificaciones si hay una videollamada activa), modo "juego".
10. **Instalador y autoarranque**: servicio de usuario systemd / tarea programada de Windows y empaquetado con PyInstaller.
11. **Memoria semántica**: embeddings locales para recordar conversaciones pasadas y buscar en tus notas por significado.
12. **Multiusuario y perfiles**: trabajo/casa con distintas rutinas y permisos.
