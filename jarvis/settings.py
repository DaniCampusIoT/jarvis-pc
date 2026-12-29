"""
Configuración de Jarvis.

Los valores por defecto viven aquí. El usuario los sobrescribe en
``config.yaml`` (ver ``config.example.yaml``) sin tocar código. Los
secretos (claves de API) van en ``.env``.
"""

from __future__ import annotations

import copy
import logging
import os
import platform
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
SISTEMA = platform.system()  # "Windows" | "Linux" | "Darwin"

DEFAULTS: dict[str, Any] = {
    "nombre_usuario": "carri",
    "idioma": "es",
    "rutas": {
        "datos": "data",            # base de datos SQLite, capturas...
        "logs": "logs",
        "modelos": "models",
        "apps": "apps.json",
        "rutinas": "rutinas.yaml",
    },
    "voz": {
        "activada": True,
        "vosk_modelo": "models/vosk-model-small-es-0.42",
        "palabras_activacion": ["jarvis", "oye jarvis", "hey jarvis"],
        "dispositivo_entrada": None,
        "sample_rate": 16000,
        "max_segundos_orden": 10,
        "umbral_silencio_rms": 300,
        "segundos_silencio": 1.2,
        "whisper_modelo": "small",
        "whisper_compute": "int8",
        "whisper_device": "cpu",
        # Tras responder, sigue escuchando unos segundos sin palabra
        # de activación para encadenar órdenes ("modo conversación").
        "seguimiento_segundos": 6,
        # Decir la palabra de activación mientras Jarvis habla le corta.
        "interrumpir": True,
        "oww_umbral_interrupcion": 0.6,
        "cooldown_segundos": 2,
        # auto | openwakeword | vosk. openWakeWord trae "hey_jarvis" y admite
        # modelos propios (.onnx) entrenados con tu voz.
        "motor_activacion": "auto",
        "oww_modelos": ["hey_jarvis"],
        "oww_umbral": 0.5,
    },
    "tts": {
        "activado": True,
        "velocidad": 175,
        "volumen": 1.0,
        "pistas_voz": ["spanish", "español", "helena", "pablo", "es"],
        # auto (piper si está, si no pyttsx3) | piper | pyttsx3
        "motor": "auto",
        "piper_modelo": "models/es_ES-davefx-medium.onnx",
        "piper_velocidad": 1.0,
        # Decir la respuesta de la IA frase a frase según llega.
        "streaming": True,
    },
    "atajos": {
        "activados": True,
        # Sintaxis de pynput: <ctrl>, <alt>, <shift>, <cmd>
        "escuchar": "<ctrl>+<alt>+j",
        "escribir": "<ctrl>+<alt>+k",
        "silenciar": "<ctrl>+<alt>+m",
    },
    "ia": {
        # auto (varios modelos, ver "modelos") | anthropic | ollama | openai | ninguno
        "proveedor": "auto",
        # Modelos del modo auto, por orden de preferencia dentro de cada papel:
        # rapido, potente, local, vision, revisor, ejecutor, planificador.
        # precio: dólares por millón de tokens [entrada, salida] (para el gasto).
        "modelos": [
            {"nombre": "claude-haiku", "proveedor": "anthropic", "modelo": "claude-haiku-5-5", "esfuerzo": "low",
             "roles": ["rapido", "ejecutor", "vision"], "precio": [0.10, 0.50]},
            {"nombre": "gemini", "proveedor": "openai", "url": "https://generativelanguage.googleapis.com/v1beta/openai",
             "clave_env": "GEMINI_API_KEY", "modelo": "auto", "preferir": "flash",
             "roles": ["rapido", "revisor", "ejecutor", "vision"], "precio": [0, 0]},
            {"nombre": "claude-opus", "proveedor": "anthropic", "modelo": "claude-opus-5-6", "esfuerzo": "medium",
             "roles": ["potente", "planificador", "vision"], "precio": [4.0, 20.0]},
            {"nombre": "local", "proveedor": "ollama", "roles": ["local", "rapido", "ejecutor", "vision"], "local": True, "precio": [0, 0]},
        ],
        # Órdenes cortas primero al modelo local (también por voz: "pon el modelo local primero").
        "local_primero": False,
        # Lo personal (correo, documentos, contactos...) solo lo ve el modelo local.
        "privacidad_estricta": False,
        # Límite de gasto en IA al mes (0 = sin límite). Al llegar, solo modelos gratuitos.
        "presupuesto_mensual_usd": 0,
        "anthropic_modelo": "claude-opus-5-6",
        # low | medium | high | xhigh | max. "low" da respuestas rápidas
        # para voz; súbelo para tareas complejas.
        "anthropic_esfuerzo": "low",
        "ollama_url": "http://127.0.0.1:11434",
        "ollama_modelo": "qwen2.5:7b",
        "ollama_modelo_vision": "llava",
        # Modelo local siempre cargado en la GPU (-1), o un tiempo ("30m"); 0 = descargarlo tras cada uso.
        "ollama_mantener": -1,
        "ollama_precargar": True,      # cargarlo al arrancar Jarvis
        "liberar_gpu_en_juego": True,  # soltarlo de la GPU en modo juego y recargarlo al salir
        # Si las palabras clave no lo dejan claro, el modelo local decide si hace falta el potente.
        "enrutador_local": True,
        "enrutador_min_palabras": 5,
        "enrutador_espera_segundos": 3,
        "max_pasos_herramientas": 8,
        "historial_turnos": 10,
        # Guarda como atajo local las frases que la IA resolvió con una
        # sola acción segura, para resolverlas después sin IA.
        "aprender_atajos": True,
        # Búsqueda web integrada de Claude para preguntas de actualidad.
        "busqueda_web": True,
    },
    "habitos": {
        "activado": True,
        "sugerencias_proactivas": True,
        "min_dias_para_habito": 3,
        "min_confianza_siguiente": 0.6,
        "min_apariciones_siguiente": 3,
        "intervalo_revision_minutos": 15,
        # "notificacion" | "voz" | "ambos"
        "canal_sugerencias": "notificacion",
    },
    "seguridad": {
        # Ejecutar comandos de shell arbitrarios (siempre con confirmación).
        "permitir_shell": False,
        "segundos_confirmacion": 30,
        "retraso_apagado_segundos": 30,
        # Con una huella de voz entrenada ("aprende mi voz"), las acciones
        # sensibles solo se confirman por voz si la voz es la tuya.
        "verificar_voz": True,
        # Con varias voces aprendidas («aprende la voz de Ana»), saber quién habla.
        "identificar_hablante": True,
        "umbral_identificar": 0.72,
        "umbral_voz": 0.75,
    },
    "memoria_semantica": {
        "activada": True,
        "motor": "auto",  # auto | fastembed | ollama | lexico
        "modelo": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "ollama_modelo": "nomic-embed-text",
    },
    "contexto": {
        # Reunión: otra app está usando el micrófono (Teams, Zoom, Meet en el
        # navegador...). Tener Teams abierto no basta. Juego: uno de estos
        # procesos (nombre exacto, sin .exe) está en marcha.
        "deteccion_automatica": True,
        "ignorar_microfono": ["pavucontrol", "gnome-control-center", "easyeffects", "pipewire", "wireplumber",
                              "pulseaudio", "obs", "audacity"],
        "apps_juego": ["gamescope", "eldenring", "cs2", "valorant-win64-shipping", "minecraft", "league of legends"],
        # En reunión: no habla (solo notificaciones) y no escucha la palabra de activación.
        "reunion_pausa_microfono": True,
    },
    "eventos": {
        "activados": True,
        "intervalo_segundos": 10,
        "bateria_baja": 20,
    },
    "bandeja": {"activada": True},
    # Avatar flotante: burbuja con una mascota que muestra qué hace Jarvis (necesita PySide6).
    # Historial del portapapeles (solo en memoria): «pega lo que copié antes», «traduce lo copiado».
    "portapapeles": {"historial": True},
    # Dictado: «dicta» … «fin del dictado». Se termina solo tras unos minutos en silencio.
    "dictado": {"minutos_silencio": 3, "max_segundos_frase": 30},
    # Modo foco: «concéntrame 50 minutos». distracciones: textos del título de ventana que cuentan como distracción.
    "foco": {"minutos": 50, "cerrar_pestanas": False, "musica": "pon música para concentrarse", "distracciones": []},
    # Modo ausente: PC bloqueado o sin tocar N minutos → sin voz y avisos solo al móvil; resumen al volver.
    "ausente": {"activado": True, "minutos": 10},
    "dependencias": {"autoinstalar": True},
    "automejora": {"comando": ["claude"], "minutos": 30, "max_turnos": 60, "subir": True},
    "avatar": {"activado": True, "tamano": 1.0, "mostrar_respuestas": False},
    "panel": {"activado": True},
    "integraciones": {
        # URLs iCal secretas (Google Calendar → Configuración → Dirección secreta en formato iCal;
        # Outlook → Calendario → Publicar). Solo lectura.
        "calendarios_ics": [],
        "correo": {"imap": "", "smtp": "", "usuario": "", "puerto_smtp": 587},
        "home_assistant": {"url": "", "entidades": {}},
        "telegram": {"activado": False, "chats_permitidos": [], "reenviar_avisos": True},
    },
    # Perfiles: cada uno sobrescribe ajustes y tiene su propia base de datos
    # y rutinas. Ver config.example.yaml.
    "perfil_activo": "",
    "perfiles": {},
    "permisos": {"categorias_bloqueadas": []},
    "api": {"activada": True, "puerto": 8765},
    "spotify": {"mercado": "ES"},
    # Copias de seguridad incrementales. destino: carpeta de un disco externo o de
    # Google Drive/OneDrive/Dropbox, o "rclone:remoto:ruta". hora "" = solo a mano.
    "copias": {"carpetas": ["documentos", "escritorio", "imagenes"], "destino": "", "hora": "", "dias": "todos",
               "excluir": [], "conservar_borrados_dias": 30},
    "mantenimiento": {"aviso_disco_pct": 90, "dias_temporales": 7,
                      "informe_semanal": {"activado": True, "dia": "lunes", "hora": "10:00"}},
    # Navegador de Jarvis (Playwright). ejecutable: Chromium propio si hace falta.
    "navegador": {"ejecutable": ""},
    "vigilancias": {"intervalo_minutos": 60},
    # Modo agente: encargos largos en segundo plano.
    # multiagente (modo auto): planificador + subtareas en paralelo + revisor.
    "encargos": {"max_pasos": 40, "max_busquedas_web": 10, "simultaneos": 2, "carpeta": "", "enviar_por_telegram": True,
                 "multiagente": True, "max_subtareas": 6, "paralelos": 3, "max_pasos_subtarea": 15, "revisar": True},
    # Búsqueda dentro de tus documentos (índice local en data/documentos.db).
    "documentos": {"indexar": True, "carpetas": ["documentos", "escritorio", "descargas"]},
    # Resumen del día al arrancar Jarvis por primera vez cada mañana.
    "resumen_manana": {"al_iniciar": True, "desde_hora": 5, "hasta_hora": 13, "retraso_segundos": 8},
    "google": {
        "intervalo_minutos": 2,          # cada cuánto mira correo y calendario
        "avisos_correo": True,           # avisar de correos de la lista («avísame cuando me escriba Ana»)
        "aviso_reuniones_minutos": 10,   # 0 para no avisar antes de las reuniones
        "correo_importante": {"remitentes": [], "palabras": [], "importantes_de_gmail": False},
    },
    # Atajos de teclado de cada app para «silencia el micro en Teams», etc.
    # Jarvis trae la app al frente y pulsa la combinación. Puedes añadir apps
    # y acciones en config.yaml (se fusionan con estas).
    "apps_acciones": {
        "teams": {"micro": "ctrl+shift+m", "camara": "ctrl+shift+o", "colgar": "ctrl+shift+h", "mano": "ctrl+shift+k",
                  "aceptar": "ctrl+shift+s", "rechazar": "ctrl+shift+d", "compartir": "ctrl+shift+e", "chat": "ctrl+2",
                  "calendario": "ctrl+4", "buscar": "ctrl+e"},
        "zoom": {"micro": "alt+a", "camara": "alt+v", "colgar": "alt+q", "mano": "alt+y", "compartir": "alt+s", "chat": "alt+h"},
        "meet": {"micro": "ctrl+d", "camara": "ctrl+e"},
        "discord": {"micro": "ctrl+shift+m", "ensordecer": "ctrl+shift+d", "colgar": "ctrl+shift+h"},
        "spotify": {"me gusta": "alt+shift+b", "aleatorio": "ctrl+s", "repetir": "ctrl+r", "buscar": "ctrl+l"},
        "youtube": {"pausa": "k", "pantalla completa": "f", "subtitulos": "c", "silenciar": "m", "adelantar": "l",
                    "retroceder": "j", "siguiente": "shift+n"},
    },
    "clima": {"ciudad": ""},
}


def _fusionar(base: dict, extra: dict) -> dict:
    resultado = copy.deepcopy(base)
    for clave, valor in (extra or {}).items():
        if isinstance(valor, dict) and isinstance(resultado.get(clave), dict):
            resultado[clave] = _fusionar(resultado[clave], valor)
        else:
            resultado[clave] = valor
    return resultado


class Ajustes:
    """Acceso por puntos: ``ajustes.get("voz.sample_rate")``."""

    def __init__(self, datos: dict[str, Any]):
        self.datos = datos

    def get(self, ruta: str, defecto: Any = None) -> Any:
        nodo: Any = self.datos
        for parte in ruta.split("."):
            if not isinstance(nodo, dict) or parte not in nodo:
                return defecto
            nodo = nodo[parte]
        return nodo

    def set(self, ruta: str, valor: Any) -> None:
        partes = ruta.split(".")
        nodo = self.datos
        for parte in partes[:-1]:
            nodo = nodo.setdefault(parte, {})
        nodo[partes[-1]] = valor

    def ruta(self, clave: str) -> Path:
        """Resuelve una ruta de ``rutas.*`` o cualquier ruta relativa."""
        valor = self.get(f"rutas.{clave}", clave)
        p = Path(valor).expanduser()
        return p if p.is_absolute() else BASE_DIR / p


def aplicar_perfil(base: dict[str, Any], perfil: str) -> dict[str, Any]:
    """Fusiona los ajustes del perfil y separa sus datos y rutinas."""
    if not perfil:
        return base
    extra = (base.get("perfiles") or {}).get(perfil)
    if extra is None:
        raise KeyError(perfil)
    datos = _fusionar(base, extra)
    datos["perfil_activo"] = perfil
    rutas = datos.setdefault("rutas", {})
    if "datos" not in (extra.get("rutas") or {}):
        rutas["datos"] = str(Path(base["rutas"]["datos"]) / "perfiles" / perfil)
    if "rutinas" not in (extra.get("rutas") or {}):
        rutas["rutinas"] = f"rutinas.{perfil}.yaml"
    return datos


def cargar_ajustes(archivo: Path | None = None, perfil: str | None = None) -> Ajustes:
    try:
        from dotenv import load_dotenv

        load_dotenv(BASE_DIR / ".env")
    except ImportError:
        pass

    archivo = archivo or Path(os.getenv("JARVIS_CONFIG", BASE_DIR / "config.yaml"))
    extra: dict = {}
    if archivo.exists():
        try:
            import yaml

            extra = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
        except ImportError:
            logging.warning("PyYAML no instalado: se ignora %s", archivo)
        except Exception as error:  # YAML inválido
            logging.error("config.yaml no es válido: %s", error)
    datos = _fusionar(DEFAULTS, extra)
    perfil = perfil if perfil is not None else (os.getenv("JARVIS_PERFIL") or datos.get("perfil_activo") or "")
    if perfil:
        try:
            datos = aplicar_perfil(datos, perfil)
        except KeyError:
            logging.error("El perfil '%s' no existe en config.yaml", perfil)
    datos.setdefault("_base", copy.deepcopy(_fusionar(DEFAULTS, extra)))
    return Ajustes(datos)
