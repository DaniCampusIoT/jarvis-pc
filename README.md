# Jarvis PC 2.1

Asistente de escritorio **por voz y teclado** para **Windows y Linux** (macOS básico),
con IA opcional, memoria persistente y aprendizaje de tus costumbres.

- 🎙️ **Voz**: "Hey Jarvis" con openWakeWord (o Vosk), transcripción con Whisper y voz neuronal
  con Piper, todo offline. Empieza a hablar mientras la IA aún está escribiendo.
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
- 👁️ **Ve tu pantalla**: "¿qué pone aquí?", "resume esta página", "explícame este error".
- 🧩 **Integraciones**: calendario (iCal de Google/Outlook), correo, Home Assistant y Telegram
  para darle órdenes desde el móvil.
- ⚡ **Disparadores por evento**: al conectar auriculares, abrir una app, bajar la batería, meter un USB...
- 🤫 **Contexto**: si otra app usa el micrófono (una videollamada) entra en modo reunión; también detecta juegos. O di "modo no molestar".
- 🗂️ **Memoria semántica**: "¿qué te dije sobre el viaje?" busca por significado en notas y conversaciones.
- 👥 **Perfiles** (trabajo/casa) con ajustes, rutinas, memoria y permisos propios.
- 🖥️ **Bandeja del sistema y panel web** con historial, costumbres (automatízalas con un clic) y editor de rutinas.
- 🔒 **Seguro**: apagar, reiniciar, cerrar programas, enviar correos o ejecutar comandos
  siempre piden confirmación, también cuando lo propone la IA; y, si entrenas tu voz,
  solo tu voz puede confirmarlo.

## Qué sabe hacer

| Área | Ejemplos |
|---|---|
| Básico | "qué hora es", "qué día es hoy", "repite", "modo silencio", "ayuda" |
| Sistema | "estado del sistema", "qué programa consume más", "bloquea el PC", "suspende", "apaga el PC" / "cancela el apagado", "haz una captura", "¿tengo internet?" |
| Apps y archivos | "abre Spotify" (detecta las apps instaladas), "cierra chrome", "abre descargas", "busca el archivo presupuesto", "ordena las descargas" |
| Multimedia | "volumen al 40", "sube el volumen", "pausa", "siguiente canción", "pon música de Queen" (Spotify) |
| Web | "busca recetas de paella", "pon en YouTube lofi" (abre el primer vídeo), "abre github.com", "quién fue Cervantes" (Wikipedia), "qué tiempo hace en Madrid", "noticias" |
| Tiempo | "temporizador de 10 minutos para la pasta" (varios a la vez), "cuánto queda", "recuérdame mañana a las 9 llamar a Ana", "qué recordatorios tengo" |
| Productividad | "apunta comprar pilas", "añade tarea enviar el informe", "qué tareas tengo", "he terminado el informe", "escribe …" (teclea por ti), "lee el portapapeles" |
| Memoria | "recuerda que mi equipo es el Betis", "mi cumpleaños es el 14 de marzo", "cuántos días faltan para mi cumpleaños", "qué sabes de mí", "qué suelo hacer", "qué podría automatizar", "qué atajos has aprendido" |
| Rutinas | "modo trabajo", "automatiza noticias a las 8:30 entre semana", "recarga rutinas" |
| Pantalla | "¿qué pone aquí?", "resume esta página", "tradúceme esta ventana", "explícame este error" |
| Gmail | "¿tengo correos nuevos?", "léeme el último correo y resúmelo", "busca correos de Amazon", "contesta a Ana que el lunes me va bien", "archiva los de Glassdoor", "marca como leídos los de Amazon" |
| Avisos de correo | "avísame cuando me escriba Ana", "avísame de los correos sobre factura", "de qué correos me avisas", "deja de avisarme de Ana" |
| Calendar y reuniones | "qué tengo mañana", "crea un evento dentista mañana a las 10", "cuál es mi próxima reunión", "únete a la reunión" (abre el enlace de Meet/Teams/Zoom); aviso automático 10 minutos antes |
| GitHub | "notificaciones de GitHub", "mis pull requests", "mis issues", "crea una issue en usuario/repo …", "abre usuario/repo" |
| Manejar apps | "cambia a Teams", "silencia el micro en Teams", "quita la cámara", "cuelga", "levanta la mano", "me gusta en Spotify", "pantalla completa en YouTube", "pulsa control shift m", "¿qué suena?" |
| Resumen del día | "resumen del día", "ponme al día": tiempo, agenda, correos importantes, recordatorios, tareas y GitHub. Se dice solo la primera vez que arrancas Jarvis cada mañana |
| Contactos | "escribe a Ana que llego tarde", "invita a Luis a la reunión", "¿cuál es el correo de Ana?" (sin decir la dirección) |
| Documentos | "resume el PDF que me he descargado", "qué dice el contrato del piso sobre la fianza", "busca en mis documentos la fianza" (dentro del texto), "convierte la última imagen a PDF" |
| Encargos (modo agente) | "prepárame un informe con las ofertas de ingeniero óptico de esta semana a partir de mis correos", "encárgate de comparar tarifas de luz", "cómo va el encargo", "abre el informe" |
| Domótica | "enciende la luz del salón", "pon la luz al 40 %", "baja la persiana", "pon la calefacción a 21 grados", "activa la escena cine", "¿me he dejado algo encendido?" |
| Al móvil | "mándame esto al móvil" (portapapeles), "envíame al móvil el pdf factura" (por Telegram) |
| Integraciones | "agenda de la semana", "cómo está el sensor de temperatura" |
| Contexto y perfiles | "modo no molestar", "modo reunión", "modo normal", "cambia al perfil trabajo", "en qué perfil estoy" |
| Memoria semántica | "¿qué te dije sobre el viaje?", "busca en mis notas el wifi" |
| Voz y panel | "aprende mi voz", "olvida mi voz", "abre el panel" |
| Lo demás | Con IA activada: cualquier cosa ("resúmeme lo que hay en el portapapeles", "¿cuánto es 15% de 340?", "¿quién ganó ayer el Madrid?") |

## Instalación

Requiere **Python 3.10+**. Lo más rápido es el instalador, que crea el entorno, descarga
los modelos, copia la configuración y ofrece el arranque automático:

```bash
bash scripts/instalar.sh --completo
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1 -Completo
```

Sin `--completo`/`-Completo` se omiten los extras pesados (`requirements-extra.txt`:
Piper, openWakeWord, verificación de voz, memoria semántica neuronal). O a mano:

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

### Modelo de palabra de activación y voz

- Descarga [vosk-model-small-es-0.42](https://alphacephei.com/vosk/models) en `models/` para
  "oye Jarvis" en español (acepta pronunciaciones como "yarvis" o "jarbis").
- Con `openwakeword` instalado se usa además su modelo "hey jarvis" (en inglés). Puedes
  entrenar uno propio y poner su ruta en `voz.oww_modelos`.
- Sin ninguno, la voz funciona igual con el atajo push-to-talk (`Ctrl+Alt+J`).
- Voz neuronal: `pip install piper-tts` y descarga una voz española de
  [piper-voices](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES)
  (`.onnx` y `.onnx.json`) en `models/`. Sin Piper, usa la voz del sistema.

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
cp .env.example .env                     # claves (Spotify, Anthropic, correo, Home Assistant, Telegram)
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
python -m jarvis --perfil trabajo
python -m jarvis --instalar-autoarranque       # arrancar al iniciar sesión (--quitar-autoarranque)
```

`python main.py` sigue funcionando como antes. Para un ejecutable sin Python:
`pip install pyinstaller && pyinstaller jarvis.spec` (en cada sistema).

### Panel web

Di "abre el panel" o usa el menú del icono de la bandeja. Muestra el resumen del día,
temporizadores, recordatorios, tareas, costumbres detectadas (con botón **Automatizar**), atajos
aprendidos, historial y un editor de `rutinas.yaml`. Con Google conectado tiene pestaña
**Correo** (bandeja, lector, archivar, destacar y responder) y **Agenda** (vista semanal con las
videollamadas a un clic); en **Encargos** lanzas tareas largas y lees sus informes.

### Dictado, portapapeles, foco y avisos

- **Dictado**: «dicta» y lo que digas se escribe donde esté el cursor, en cualquier programa. Entiende «punto y aparte»,
  «nueva línea» y «borra eso»; termina con «fin del dictado» (o solo, tras 3 minutos en silencio).
- **Portapapeles**: «¿qué he copiado?», «pega lo que copié antes», «pega el 3», y «traduce / resume / corrige / mejora /
  explica lo que he copiado» (lo que cambia te lo deja copiado). El historial solo vive en memoria.
- **Modo foco**: «concéntrame 50 minutos» (o «modo foco una hora con música»). Activa no molestar, te avisa si abres
  YouTube, redes… (`foco.distracciones`, `foco.cerrar_pestanas`) y al terminar dice cuánto has aguantado; estadísticas en
  el panel. «¿Cuánto me queda de foco?», «termina el foco».
- **Avísame cuando…**: termine la descarga, la compilación, la actualización o un programa; la GPU o el procesador bajen o
  suban de una temperatura o uso; la batería llegue a un porcentaje; vuelva o se caiga internet. «¿Qué estás vigilando?»,
  «cancela el aviso de la descarga».
- **Burbuja**: suelta un archivo encima para resumirlo, traducirlo, preguntarle algo, describir una imagen o copiar su texto,
  mandarlo al móvil o abrirlo. Un número rojo indica avisos pendientes (temporizadores, recordatorios de la próxima hora,
  foco, vigilancias, notificaciones y correos sin leer); pasa el ratón por encima para verlos.

### Telegram, modo ausente y ventanas

- **Telegram**: además de texto, mándale **notas de voz** (se transcriben con Whisper en tu PC; necesita `ffmpeg`) y
  **fotos**: «descríbela», «copia el texto», «guárdala» o una pregunta en el pie de foto. Si una orden genera un archivo
  («captura de pantalla»), te llega al chat. «Estado del PC» incluye temperaturas, GPU y descargas en curso; «bloquea el
  PC» y «apaga el PC» (con confirmación) también funcionan desde el móvil.
- **Modo ausente**: si bloqueas el PC o no lo tocas en `ausente.minutos` (10), Jarvis no habla y los avisos van al
  móvil (con `reenviar_avisos: ausente`, solo entonces). Al volver te resume lo que ha pasado. A mano: «me voy» / «ya estoy aquí».
- **Ventanas**: «Firefox a la izquierda y VS Code a la derecha», «pon la terminal abajo», «Spotify arriba a la derecha»,
  centro, tercios o pantalla completa. «Guarda la disposición trabajo» y «pon la disposición trabajo». En Linux necesita
  `wmctrl` (`sudo apt install wmctrl`, X11).

### Instala solo lo que le falta

Si una orden falla porque falta un módulo de Python o un programa (wmctrl, ffmpeg, playerctl, xdotool…), Jarvis
lo instala, te avisa y repite la orden. Los módulos van con pip en su propio entorno; los programas, con
apt/dnf/pacman (si hace falta contraseña, la pide la ventana del sistema) o winget en Windows. Solo instala lo que
está en sus `requirements*.txt` o en su lista de programas conocidos, y si no puede, no insiste en cada orden.
Para desactivarlo: `dependencias.autoinstalar: false`.

### Jarvis se mejora a sí mismo

- «**Quiero que aprendas a** decirme el precio de la luz», «**mejórate:** …», «**programa una función para** …».
- «**¿Qué mejorarías?**» → propuestas sacadas de su propio historial (lo que acabó muchas veces en la IA, las órdenes
  que fallan), sin gastar IA. Luego «haz la mejora 2».
- Programa en una **copia aparte** (rama y `git worktree` en `data/automejora/`) con **Claude Code** en modo no
  interactivo, con permisos limitados: leer y editar esa copia, consultar documentación y pasar las pruebas. El
  Jarvis que está funcionando no se toca.
- Al terminar, **pasa él mismo las pruebas**: si fallan, no aplica nada. Si pasan, te avisa (también por Telegram) con
  lo que ha hecho y cuántos archivos cambia.
- «**Aplica la mejora**» → la integra, instala dependencias nuevas, la sube a GitHub (`automejora.subir`) y se
  reinicia. «**Descarta la mejora**» la borra. «¿Cómo va la mejora?» te dice en qué está.
- Requisito: Claude Code instalado y con la sesión iniciada en el PC (`claude` en el PATH). Otro agente se puede
  poner en `automejora.comando`. La IA nunca lanza una automejora por su cuenta: solo cuando se lo pides tú.
- Programar gasta tokens de tu cuenta de Claude: úsalo para mejoras que merezcan la pena.

### Menú del bot de Telegram

Escribe `/menu` (o toca el botón fijo «🏠 Menú») y tendrás botones con submenús:
- **🖥 PC**: captura, estado, procesos, volumen, bloquear, limpiar, red, suspender/reiniciar/apagar (con confirmación).
- **🎵 Música**: reproducir, saltar, qué suena, me gusta, algo parecido, aleatorio, tus favoritas, volumen de Spotify,
  pasar la música al móvil o al PC, parar en 30 minutos.
- **📊 Gráficas**: CPU y RAM de la última hora, discos, foco de la semana y gasto de IA del mes (imágenes hechas en tu PC).
- **📁 Archivos**: descargas, capturas y documentos recientes; tócalos y te llegan al chat.
- **📅 Mi día**, **🏠 Casa** y **⚙️ Jarvis** (modo ausente, foco, estado y gasto de IA, buscar actualizaciones).

**Documentos**: mándale un PDF, Word, Excel… al bot y lo guarda en `~/Descargas/Jarvis` (`carpeta_documentos`); luego
puedes resumirlo, preguntarle algo, abrirlo en el PC, imprimirlo o borrarlo. Los botones no gastan IA: solo
resumir o preguntar a un documento la usan.

### Spotify a fondo

Con Spotify conectado (Premium, credenciales en `.env`), todo sin IA:
- **Qué suena**: «¿qué suena?» → canción, artista, disco y año, y si ya está en tus me gusta.
- **Me gusta / cola**: «me gusta esta canción», «quítala de me gusta», «añade Wonderwall a la cola», «pon después …».
- **Más de lo mismo**: «pon algo parecido», «pon más de este artista», «pon el disco entero».
- **Tus cosas**: «pon mi lista Gimnasio», «pon mis me gusta», «pon mis favoritas del mes / de siempre», «¿qué listas tengo?»,
  «añade esta canción a la lista Viaje», «crea la lista Viaje con esta canción».
- **Control**: «activa el aleatorio», «repite esta canción / la lista», «quita la repetición», «volumen de Spotify al 30»,
  «adelanta 30 segundos», «vuelve 10 segundos», «empieza la canción de nuevo».
- **Dispositivos**: «pasa la música al móvil», «pon Spotify en el altavoz del salón», «¿qué dispositivos hay?».
- **Estadísticas**: «¿qué es lo que más escucho?», «mis canciones más escuchadas», «¿qué canción sonaba antes?».
- **Otros**: «sigue a este artista», «pásame el enlace de esta canción» (también lo copia), «para la música en 30 minutos»
  (baja el volumen poco a poco en el último minuto; «cancela el temporizador de música»).

La primera vez tras actualizar, Spotify te pedirá autorizar los permisos nuevos en el navegador.

### Actualizar Jarvis

"Actualízate" (o "busca actualizaciones de Jarvis"), o en el menú de la burbuja o del icono de la
bandeja: **Buscar actualizaciones**. Si hay versión nueva en GitHub la descarga (`git pull`), instala
las dependencias nuevas si cambiaron y se reinicia solo. Tu `config.yaml`, `.env` y `data/` no se
tocan; si has cambiado a mano algún archivo del código, avisa y no fuerza nada.

### Avatar flotante

Una burbuja de cristal con una mascota que te dice de un vistazo qué hace Jarvis: el halo es azul
en espera, verde cuando te escucha, naranja mientras piensa, violeta cuando habla y gris en
silencio, y la mascota lo acompaña (orejas atentas, puntitos de pensar, boca que se mueve, zzz).
Con `avatar.mostrar_respuestas: true` también enseña en un globo lo que responde. Clic para hablar, arrástrala para moverla (recuerda
dónde la dejaste), doble clic abre el panel y con el botón derecho tienes el menú.
"Muestra el avatar" / "oculta el avatar". Necesita PySide6 (`.venv/bin/pip install PySide6-Essentials`);
tamaño con `avatar.tamano`.

### Varios modelos de IA (modo auto)

Con `ia.proveedor: auto`, Jarvis reparte el trabajo entre Claude, Gemini y tu modelo local
(Ollama): las órdenes cortas van al modelo rápido (Claude Haiku o Gemini), lo que pide pensar
("explícame…", "compara…", "redacta…", o empezar con "piénsalo bien") al potente (Claude Opus), y
el rápido puede pasarle una petición al potente si se le queda grande. Si un proveedor falla o no
hay red, prueba el siguiente; tres fallos seguidos lo apartan cinco minutos.

- "Modo local" / "modo privado" (nada sale del PC), "modo automático", "modo rápido", "modo potente".
- "Pon el modelo local primero": las órdenes cortas las atiende antes Ollama (gratis y privado) y
  la nube queda de respaldo; lo difícil sigue yendo a Claude Opus. "Quita el modelo local primero"
  lo deshace. Con esa opción también lee las capturas ("¿qué pone aquí?") con el modelo de visión
  local (`ia.ollama_modelo_vision`, por ejemplo `qwen2.5vl:7b`) si está instalado.
- El modelo local se carga en la GPU al arrancar Jarvis y se queda cargado (`ia.ollama_mantener: -1`),
  así la primera orden tras un rato no espera a que Ollama lo recargue. En modo juego se suelta de la
  GPU y vuelve al salir (`ia.liberar_gpu_en_juego`).
- "Activa la privacidad estricta": correo, documentos y contactos solo los ve el modelo local, y a
  los de la nube no les llegan esas herramientas ni tus recuerdos.
- "Esa respuesta está mal" / "pregúntaselo a Opus": repite tu última pregunta con el modelo potente
  (si la resolvió un atajo aprendido, lo olvida). Lo privado se repite con el modelo local.
- Cuando las palabras clave no dejan claro si una petición necesita pensar, lo decide en unas décimas
  tu modelo local (gratis y sin salir del PC); si tarda más de 3 s o está en modo juego, no se consulta
  (`ia.enrutador_local`, `ia.enrutador_espera_segundos`).
- Con Claude, las herramientas, el sistema y los pasos anteriores se reutilizan de la caché (a una
  décima parte del precio); el gasto lo tiene en cuenta y el panel muestra lo ahorrado.
- "¿Qué modelos tienes?", "¿cuánto llevo gastado en IA?". Con `ia.presupuesto_mensual_usd` te avisa
  al 80 % y, al llegar, solo usa modelos gratuitos o el local.
- Pestaña **IA** del panel: modo, privacidad, gasto por modelo y por día, estado de cada modelo y qué
  modelo respondió a cada petición.

Para Gemini hace falta una clave de API de Google AI Studio (https://aistudio.google.com/apikey;
tiene nivel gratuito), en `.env` como `GEMINI_API_KEY=...`. La suscripción de la app de Gemini no
la incluye. En el nivel gratuito Google puede usar lo que le mandes para mejorar sus productos.

### Encargos (modo agente)

"Encárgate de…", "prepárame un informe…" o "investiga…" lanzan un agente aparte que trabaja en
segundo plano con las mismas herramientas que usas por voz (correo, web, documentos, GitHub…),
hasta 40 pasos (`encargos:` en config.yaml). Al terminar te avisa (y por Telegram, con el
archivo) y guarda el informe en Markdown en *Documentos/Informes de Jarvis*. En modo auto trabaja
en equipo: Opus planifica subtareas, varios modelos baratos las hacen en paralelo, Opus redacta el
informe y otro modelo lo revisa contra lo encontrado. Por seguridad un
encargo nunca envía, borra ni toca el teclado: lo que necesitaría tu confirmación lo deja
propuesto en el informe. Necesita la IA configurada.

### Conversación natural por voz

Tras responder, Jarvis sigue escuchando unos segundos: puedes encadenar órdenes sin repetir
"Jarvis", y "gracias" o "nada más" cierra la conversación. Si habla demasiado, di "Jarvis" (o
"para") y se calla al momento. Con "aprende la voz de Ana" (y "aprende mi voz") distingue quién
le habla: "¿quién soy?", "qué voces conoces", "olvida la voz de Ana"; en una conversación ignora
a otra persona que se cuele y la IA sabe con quién está hablando. Necesita `resemblyzer`.

### Navegador y vigilancia de precios

"Avísame si esto baja de 80 euros" (con el enlace de la página copiado), "vigila el precio de
<url>", "avísame cuando cambie <url>", "qué precios estás vigilando", "deja de vigilar…". Cada hora
mira la página y saca el precio de los datos de la tienda (o con la IA). Para vuelos u hoteles,
copia el enlace de una búsqueda concreta.

Con Playwright instalado, la IA y los encargos manejan además un navegador propio (sin ventana):
abrir webs, leerlas, pulsar, rellenar formularios y descargar facturas en Descargas. Pulsar algo
como comprar, pagar, enviar o borrar siempre pide confirmación y nunca escribe contraseñas: para
que entre en tus cuentas, inicia sesión tú una vez:

```
pip install playwright && python -m playwright install chromium
python -m jarvis --navegador
```

### Copias y mantenimiento

Pon en `copias.destino` tu disco externo, una carpeta de Google Drive/OneDrive o un remoto de
rclone y Jarvis hará una copia incremental cada noche (o al pedir "haz una copia de seguridad").
"¿Cuándo fue la última copia?", "limpia el PC" / "libera espacio" (dice cuánto y pide permiso),
"¿hay actualizaciones?", "actualiza todo" o el botón **Actualizar** del panel (apt vía PackageKit, snap, Flatpak o winget; para apt y snap el sistema te pide la contraseña en su propia ventana, Jarvis no la ve) y
"revisa el PC". Avisa si un disco pasa del 90 % y los lunes te da un informe del equipo. Todo
también en la pestaña Sistema del panel.

### Documentos

Jarvis indexa en segundo plano el texto de tus documentos (PDF, Word, PowerPoint, OpenDocument,
texto) de las carpetas de `documentos.carpetas` en `data/documentos.db`, así que puedes buscar
por lo que *dicen*, no solo por el nombre. Para leer PDF instala `pypdf` (ya está en
requirements.txt).

### Eventos

En `rutinas.yaml`, sección `eventos:` (ver `rutinas.example.yaml`):

```yaml
eventos:
  - evento: auriculares_conectados
    ordenes: [volumen al 35, pon música de lofi]
  - evento: app_abierta
    app: code
    rutina: modo trabajo
```

Eventos: `inicio`, `bateria_baja` (`umbral`), `cargador_conectado/desconectado`,
`app_abierta/app_cerrada` (`app`), `usb_conectado/desconectado`,
`auriculares_conectados/desconectados`, `red_conectada/desconectada`.

### Integraciones

| Integración | config.yaml (`integraciones:`) | .env |
|---|---|---|
| Gmail y Google Calendar | — (ver abajo) | — |
| GitHub | — | `GITHUB_TOKEN` (o `python -m jarvis --conectar github`, que usa `gh`) |
| Calendario | `calendarios_ics: [url iCal secreta]` | — |
| Correo | `correo: {imap, smtp, usuario}` | `JARVIS_CORREO_PASSWORD` (contraseña de aplicación) |
| Home Assistant | `home_assistant: {url, entidades}` | `HA_TOKEN` |
| Telegram | `telegram: {activado: true, chats_permitidos: [tu chat_id]}` | `TELEGRAM_BOT_TOKEN` |

**Google (Gmail y Calendar)**: en [Google Cloud Console](https://console.cloud.google.com/)
crea un proyecto, habilita *Gmail API* y *Google Calendar API*, configura la pantalla de
consentimiento (tipo *Externo*, añádete como usuario de prueba) y crea un *ID de cliente OAuth*
de tipo *App de escritorio*. Descarga el JSON como `data/google_credentials.json` y ejecuta
`python -m jarvis --conectar google`. El permiso queda en `data/google_token.json` (solo en tu
equipo); para retirarlo borra ese archivo o revócalo en tu cuenta de Google. Enviar correos e
invitar a otras personas siempre pide confirmación, igual que responder un correo o archivar más de 5.
Cada 2 minutos Jarvis mira si ha llegado un correo de tu lista de avisos y si alguna reunión empieza
pronto (ajustes en `google:` de config.yaml).

Para escribir a tus contactos por su nombre, habilita también la *People API* en el mismo proyecto
y vuelve a ejecutar `python -m jarvis --conectar google` (pide permiso de solo lectura a tus
contactos). Sin ese paso, Jarvis busca la dirección en los correos que has enviado y recibido.
Si hay varias personas con ese nombre, te pregunta a cuál.

**Home Assistant**: además de encender y apagar, regula brillo, persianas (`cover`), termostatos
(`climate`) y activa escenas o scripts. Los nombres se buscan por el *friendly name*; puedes fijar
alias en `home_assistant.entidades`.

**Manejar otras apps**: Jarvis trae la ventana al frente y pulsa el atajo de cada acción
(`apps_acciones` en config.yaml). En Linux con Wayland las apps nativas solo aceptan teclas
simuladas con [ydotool](https://github.com/ReimuNotMoe/ydotool) (`sudo apt install ydotool`
y el servicio `ydotoold` en marcha); Teams, Chrome y Spotify suelen ir por XWayland y funcionan
con `wmctrl`/`xdotool`.

Con Telegram, escribe a tu bot: si tu chat no está autorizado te responde con su
`chat_id` para que lo añadas. Los avisos (temporizadores, recordatorios, encargos terminados)
también llegan al móvil, y "mándame esto al móvil" te envía el portapapeles o un archivo.

### Perfiles

En `config.yaml`, `perfiles:` define qué cambia en cada uno (cualquier ajuste más
`permisos.categorias_bloqueadas`). Cada perfil guarda su memoria en
`data/perfiles/<nombre>/` y sus rutinas en `rutinas.<nombre>.yaml`.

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
├── __main__.py         arranque: voz, atajos, consola, API/panel, bandeja, Telegram...
├── instalar.py         autoarranque (Windows, Linux XDG, macOS LaunchAgent)
├── settings.py         valores por defecto + config.yaml
├── core/
│   ├── comandos.py     registro @comando → reglas regex + herramientas de IA
│   ├── asistente.py    orquestador: confirmaciones → reglas → atajos aprendidos → IA
│   ├── memoria.py      SQLite: historial, datos, notas, tareas, recordatorios, atajos
│   ├── planificador.py temporizadores, recordatorios, automatizaciones, sugerencias
│   ├── monitor.py      disparadores por evento y detección de reunión/juego
│   └── tiempo.py       "en media hora", "mañana a las 9 y cuarto"...
├── ia/
│   ├── agente.py       Claude / Ollama con tool calling, streaming y visión
│   ├── habitos.py      aprendizaje de costumbres y secuencias
│   ├── semantica.py    memoria semántica (fastembed / Ollama / léxica)
│   └── hablante.py     verificación de tu voz (resemblyzer)
├── io/                 tts · voz_entrada · teclado · api_local + panel.html · bandeja · avatar/burbuja · telegram
├── plataforma/         windows.py · linux.py · macos.py (misma interfaz)
└── skills/             basico, sistema, apps, web, multimedia, tiempo, productividad, memoria,
                        rutinas, avanzado (pantalla, voz, modos, perfiles), integraciones
```

Flujo de una orden: **confirmación pendiente** → **regla rápida** (instantánea, offline) →
**atajo aprendido** → **IA con herramientas**. Cada orden se guarda en `data/jarvis.db`
para aprender hábitos. Nada de ese historial sale del equipo, salvo el resumen de
costumbres y los datos que pidas recordar, que se incluyen como contexto si usas Claude.

## Privacidad y seguridad

- Voz, transcripción, memoria y hábitos son **locales**. Con Ollama, también la IA.
- Acciones sensibles siempre con confirmación (y caducan a los 30 s).
- La ejecución de comandos de terminal está **desactivada** por defecto (`seguridad.permitir_shell`).
- La API local y el panel solo escuchan en `127.0.0.1`, exigen un token aleatorio
  (`data/api_token`) y rechazan peticiones con otro `Host` (anti DNS rebinding).
- La huella de voz (`data/huella_voz.npy`) es un vector numérico; no se guarda tu audio.
- "¿Qué pone aquí?" envía una captura a la IA solo cuando lo pides (con Ollama, ni sale del equipo).
- Telegram solo acepta órdenes de los `chats_permitidos`; las acciones peligrosas siguen pidiendo "confirma".
- No se suben al repositorio credenciales, configuración personal, modelos, datos ni logs.

## Pruebas

```bash
pip install -r requirements-dev.txt && pytest
```

## Hoja de ruta

Las 12 mejoras propuestas en la 2.0 ya están en la 2.1 (bandeja, panel web, openWakeWord,
Piper + streaming, verificación de voz, visión de pantalla, integraciones, eventos,
detección de contexto, instalador/autoarranque, memoria semántica y perfiles). Siguientes ideas:

1. Calendario con escritura (crear eventos vía CalDAV / Microsoft Graph).
2. Entrenamiento guiado de un wake word propio desde el panel.
3. Sugerencias de eventos: "cada vez que conectas los auriculares pones música, ¿lo automatizo?".
4. App móvil ligera (PWA) que use la API a través de un túnel seguro.
