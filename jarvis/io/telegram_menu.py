"""
Menú del bot de Telegram: botones con submenús (PC, música, gráficas, archivos, día, casa, Jarvis), gráficas
dibujadas en el PC con Pillow y documentos que le mandas (resumir, preguntar, abrir, imprimir).

Cada botón lanza una orden que Jarvis ya entiende por reglas: el menú no gasta IA (salvo resumir o
preguntar a un documento).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

# id → frase que entiende Jarvis por reglas. «!» = peligrosa: pide confirmar con botones.
ORDENES = {
    "captura": "captura de pantalla", "estado": "estado del pc", "procesos": "qué programa consume más",
    "bloquear": "bloquea el pc", "vol+": "sube el volumen", "vol-": "baja el volumen", "mute": "silencia el volumen",
    "limpiar": "limpia el pc", "red": "estado de la red",
    "apagar": "!apaga el ordenador", "reiniciar": "!reinicia el ordenador", "suspender": "!suspende el ordenador",
    "no_apagar": "cancela el apagado",
    "play": "pausa", "sig": "siguiente", "ant": "anterior", "suena": "qué suena", "megusta": "me gusta esta canción",
    "aleat": "activa el aleatorio", "parecido": "pon algo parecido", "movil": "pasa la música al móvil",
    "pc_musica": "pasa la música al ordenador", "favs": "pon mis favoritas del mes", "megustas": "pon mis me gusta",
    "sueno": "para la música en 30 minutos", "spot+": "sube spotify", "spot-": "baja spotify", "top": "qué es lo que más escucho",
    "agenda": "qué tengo hoy", "correos": "tengo correos nuevos", "tareas": "qué tareas tengo", "recordatorios": "qué recordatorios tengo",
    "resumen": "resumen del día", "tiempo": "qué tiempo hace", "noticias": "noticias de hoy",
    "encendido": "me he dejado algo encendido", "casa": "estado de la casa",
    "actualizar": "busca actualizaciones de jarvis", "estado_ia": "estado de la ia", "gasto": "cuánto llevo gastado en ia",
    "ausente": "me voy", "vuelvo": "ya estoy aquí", "foco": "modo foco 25 minutos", "fin_foco": "termina el modo foco",
    "stats_foco": "estadísticas de foco", "mejoras": "qué mejorarías", "estado_mejora": "cómo va la mejora",
    "aplicar_mejora": "!aplica la mejora", "descartar_mejora": "descarta la mejora", "descargas": "ordena mis descargas", "copia": "haz una copia de seguridad",
}

MENUS = {
    "inicio": ("🤖 *Jarvis* — ¿qué hacemos?", [
        [("🖥 PC", "m:pc"), ("🎵 Música", "m:musica")],
        [("📊 Gráficas", "m:graficas"), ("📁 Archivos", "m:archivos")],
        [("📅 Mi día", "m:dia"), ("🏠 Casa", "m:casa")],
        [("⚙️ Jarvis", "m:jarvis")]]),
    "pc": ("🖥 *PC*", [
        [("📸 Captura", "o:captura"), ("📈 Estado", "o:estado"), ("🔥 Procesos", "o:procesos")],
        [("🔉 −", "o:vol-"), ("🔇", "o:mute"), ("🔊 +", "o:vol+")],
        [("🔒 Bloquear", "o:bloquear"), ("🧹 Limpiar", "o:limpiar"), ("🌐 Red", "o:red")],
        [("🌙 Suspender", "o:suspender"), ("🔁 Reiniciar", "o:reiniciar"), ("⏻ Apagar", "o:apagar")],
        [("⛔ Cancelar apagado", "o:no_apagar")],
        [("⬅️ Volver", "m:inicio")]]),
    "musica": ("🎵 *Música*", [
        [("⏮", "o:ant"), ("⏯", "o:play"), ("⏭", "o:sig")],
        [("🎶 ¿Qué suena?", "o:suena"), ("❤️ Me gusta", "o:megusta")],
        [("✨ Algo parecido", "o:parecido"), ("🔀 Aleatorio", "o:aleat")],
        [("⭐ Favoritas del mes", "o:favs"), ("💚 Mis me gusta", "o:megustas")],
        [("🔉 Spotify −", "o:spot-"), ("🔊 Spotify +", "o:spot+")],
        [("📱 Al móvil", "o:movil"), ("💻 Al PC", "o:pc_musica"), ("💤 Parar en 30′", "o:sueno")],
        [("🏆 Lo que más escucho", "o:top")],
        [("⬅️ Volver", "m:inicio")]]),
    "graficas": ("📊 *Gráficas*", [
        [("🧠 CPU y RAM (última hora)", "g:cpu")],
        [("💽 Discos", "g:disco"), ("🎯 Foco de la semana", "g:foco")],
        [("💸 Gasto de IA del mes", "g:gasto")],
        [("⬅️ Volver", "m:inicio")]]),
    "archivos": ("📁 *Archivos*\nMándame cualquier documento y te digo qué hacer con él.", [
        [("📥 Descargas recientes", "f:descargas"), ("🖼 Mis capturas", "f:capturas")],
        [("📄 Documentos recientes", "f:documentos")],
        [("🗂 Ordenar Descargas", "o:descargas"), ("💾 Copia de seguridad", "o:copia")],
        [("⬅️ Volver", "m:inicio")]]),
    "dia": ("📅 *Mi día*", [
        [("☀️ Resumen", "o:resumen"), ("🌦 Tiempo", "o:tiempo")],
        [("📅 Agenda", "o:agenda"), ("✉️ Correos", "o:correos")],
        [("✅ Tareas", "o:tareas"), ("⏰ Recordatorios", "o:recordatorios")],
        [("📰 Noticias", "o:noticias")],
        [("⬅️ Volver", "m:inicio")]]),
    "casa": ("🏠 *Casa*", [
        [("💡 ¿Qué hay encendido?", "o:encendido"), ("🏠 Estado", "o:casa")],
        [("⬅️ Volver", "m:inicio")]]),
    "jarvis": ("⚙️ *Jarvis*", [
        [("🚶 Me voy", "o:ausente"), ("👋 Ya estoy aquí", "o:vuelvo")],
        [("🎯 Foco 25′", "o:foco"), ("🏁 Fin foco", "o:fin_foco"), ("📈 Mi foco", "o:stats_foco")],
        [("🧠 Estado IA", "o:estado_ia"), ("💸 Gasto IA", "o:gasto")],
        [("🔄 Buscar actualizaciones", "o:actualizar")],
        [("🛠 ¿Qué mejorarías?", "o:mejoras"), ("⏳ ¿Cómo va la mejora?", "o:estado_mejora")],
        [("✅ Aplicar mejora", "o:aplicar_mejora"), ("🗑 Descartar mejora", "o:descartar_mejora")],
        [("⬅️ Volver", "m:inicio")]]),
}

TECLADO_FIJO = {"keyboard": [[{"text": "🏠 Menú"}]], "resize_keyboard": True, "is_persistent": True}
COMANDOS_BOT = [("menu", "Abrir el menú"), ("pc", "Controlar el PC"), ("musica", "Música"), ("graficas", "Gráficas"),
                ("archivos", "Archivos"), ("dia", "Mi día")]

# ── gráficas ─────────────────────────────────────────────────────────────────
_FONDO, _TINTA, _SUAVE, _REJILLA = (24, 26, 32), (232, 234, 240), (150, 156, 170), (52, 56, 66)
_AZUL, _NARANJA, _VERDE = (92, 148, 255), (255, 159, 67), (72, 199, 142)


def _fuente(tam: int):
    from PIL import ImageFont

    for ruta in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(ruta, tam)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=tam)
    except TypeError:
        return ImageFont.load_default()


def _lienzo(titulo: str, subtitulo: str = ""):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (1200, 700), _FONDO)
    d = ImageDraw.Draw(img)
    d.text((60, 40), titulo, font=_fuente(40), fill=_TINTA)
    if subtitulo:
        d.text((60, 96), subtitulo, font=_fuente(24), fill=_SUAVE)
    return img, d


def _guardar(img, nombre: str, carpeta: Path) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{nombre}_{time.time_ns()}.png"
    img.save(ruta)
    return ruta


def grafica_lineas(titulo: str, series: list[tuple[str, list[float], tuple]], etiquetas_x: list[str], carpeta: Path,
                   maximo: float = 100, unidad: str = "%", subtitulo: str = "") -> Path:
    img, d = _lienzo(titulo, subtitulo)
    x0, y0, x1, y1 = 110, 160, 1050, 620
    f = _fuente(20)
    for i in range(5):  # rejilla recesiva
        y = y1 - (y1 - y0) * i / 4
        d.line([(x0, y), (x1, y)], fill=_REJILLA, width=1)
        d.text((x0 - 14, y), f"{maximo * i / 4:g}{unidad}", font=f, fill=_SUAVE, anchor="rm")
    n = max(len(s[1]) for s in series) if series else 0
    for nombre, valores, color in series:
        if len(valores) < 2:
            continue
        pts = [(x0 + (x1 - x0) * i / (n - 1), y1 - (y1 - y0) * min(v, maximo) / maximo) for i, v in enumerate(valores)]
        d.line(pts, fill=color, width=3, joint="curve")
        ex, ey = pts[-1]
        d.ellipse([ex - 6, ey - 6, ex + 6, ey + 6], fill=color, outline=_FONDO, width=2)
        d.text((ex + 14, ey), f"{nombre} {valores[-1]:.0f}{unidad}", font=_fuente(22), fill=_TINTA, anchor="lm")
    for i, et in enumerate(etiquetas_x):
        if et:
            d.text((x0 + (x1 - x0) * i / max(1, len(etiquetas_x) - 1), y1 + 16), et, font=f, fill=_SUAVE, anchor="ma")
    return _guardar(img, "grafica", carpeta)


def grafica_barras(titulo: str, etiquetas: list[str], valores: list[float], carpeta: Path, unidad: str = "",
                   color=_AZUL, subtitulo: str = "", formato="{:g}", maximo: float | None = None) -> Path:
    img, d = _lienzo(titulo, subtitulo)
    x0, y0, x1, y1 = 90, 170, 1140, 610
    tope = maximo or max(valores + [0]) or 1
    d.line([(x0, y1), (x1, y1)], fill=_REJILLA, width=2)
    ancho = (x1 - x0) / max(1, len(valores))
    f, fv = _fuente(20 if len(valores) > 12 else 24), _fuente(22)
    for i, (et, v) in enumerate(zip(etiquetas, valores)):
        cx = x0 + ancho * (i + .5)
        alto = (y1 - y0) * v / tope
        mitad = max(3, min(ancho * .34, 46))
        if alto > 0:
            d.rounded_rectangle([cx - mitad, y1 - alto, cx + mitad, y1], radius=6, fill=color)
            d.rectangle([cx - mitad, y1 - min(alto, 6), cx + mitad, y1], fill=color)  # base recta, apoyada en el eje
        if v and len(valores) <= 12 or v == max(valores):  # etiquetas selectivas
            d.text((cx, y1 - alto - 10), formato.format(v) + unidad, font=fv, fill=_TINTA, anchor="md")
        if len(valores) <= 12 or i % 5 == 0 or i == len(valores) - 1:
            d.text((cx, y1 + 14), et, font=f, fill=_SUAVE, anchor="ma")
    return _guardar(img, "grafica", carpeta)


class Muestreo:
    """CPU y RAM cada 30 s durante la última hora, para la gráfica."""

    def __init__(self, intervalo: float = 30, tamano: int = 120):
        self.cpu, self.ram, self.horas = deque(maxlen=tamano), deque(maxlen=tamano), deque(maxlen=tamano)
        self.intervalo, self._hilo = intervalo, None

    def tomar(self) -> None:
        import psutil

        self.cpu.append(psutil.cpu_percent(interval=None))
        self.ram.append(psutil.virtual_memory().percent)
        self.horas.append(datetime.now().strftime("%H:%M"))

    def iniciar(self, parar: threading.Event) -> None:
        def bucle():
            while not parar.is_set():
                try:
                    self.tomar()
                except Exception:
                    pass
                parar.wait(self.intervalo)

        self._hilo = threading.Thread(target=bucle, name="telegram-muestreo", daemon=True)
        self._hilo.start()


# ── el menú ─────────────────────────────────────────────────────────────────

class MenuTelegram:
    def __init__(self, bot):
        self.bot = bot
        self.muestreo = Muestreo()
        self.documentos: dict[int, str] = {}  # chat → último documento recibido
        self.preguntando: set[int] = set()      # chats que van a preguntar algo del documento
        self.archivos: dict[str, str] = {}      # id corto → ruta (para los botones de enviar archivo)

    @property
    def _carpeta(self) -> Path:
        return Path(self.bot.aj.ruta("datos")) / "telegram"

    # ── envío ─────────────────────────────────────────────────────
    @staticmethod
    def _teclado(filas) -> str:
        return json.dumps({"inline_keyboard": [[{"text": t, "callback_data": c} for t, c in fila] for fila in filas]},
                          ensure_ascii=False)

    def _pintar(self, chat: int, texto: str, filas, mensaje_id: int | None = None) -> None:
        params = {"chat_id": chat, "text": texto[:4000], "parse_mode": "Markdown", "reply_markup": self._teclado(filas)}
        try:
            if mensaje_id:
                self.bot._api("editMessageText", espera=15, message_id=mensaje_id, **params)
            else:
                self.bot._api("sendMessage", espera=15, **params)
        except Exception as error:
            if "not modified" in str(getattr(error, "read", lambda: b"")() or error):
                return
            params.pop("parse_mode")  # por si el texto trae _ o * sueltos
            try:
                self.bot._api("editMessageText" if mensaje_id else "sendMessage", espera=15,
                              **({"message_id": mensaje_id} if mensaje_id else {}), **params)
            except Exception as error2:
                logging.debug("Telegram menú: %s", error2)

    def preparar(self) -> None:
        """Al arrancar: la lista de comandos del bot (botón «Menú» de Telegram) y el muestreo de CPU/RAM."""
        try:
            self.bot._api("setMyCommands", espera=15, commands=json.dumps(
                [{"command": c, "description": d} for c, d in COMANDOS_BOT], ensure_ascii=False))
        except Exception as error:
            logging.debug("Telegram setMyCommands: %s", error)
        self.muestreo.iniciar(self.bot._parar)

    def mostrar(self, chat: int, menu: str = "inicio", mensaje_id: int | None = None, nota: str = "") -> None:
        titulo, filas = MENUS.get(menu, MENUS["inicio"])
        if not mensaje_id:
            try:  # el botón fijo «🏠 Menú» abajo del todo
                self.bot._api("sendMessage", espera=15, chat_id=chat, text="🏠", reply_markup=json.dumps(TECLADO_FIJO))
            except Exception:
                pass
        self._pintar(chat, (nota + "\n\n" if nota else "") + titulo, filas, mensaje_id)

    # ── botones ───────────────────────────────────────────────────
    def pulsado(self, cq: dict) -> None:
        chat = (cq.get("message") or {}).get("chat", {}).get("id")
        mensaje_id = (cq.get("message") or {}).get("message_id")
        datos = cq.get("data", "")
        try:
            self.bot._api("answerCallbackQuery", espera=10, callback_query_id=cq.get("id"))
        except Exception:
            pass
        if chat not in self.bot.permitidos:
            return
        tipo, _, valor = datos.partition(":")
        menu = self._menu_de(datos)
        if tipo == "m":
            self.mostrar(chat, valor, mensaje_id)
        elif tipo == "o":
            self._orden(chat, valor, mensaje_id, menu)
        elif tipo == "s":  # sí a una peligrosa
            self._ejecutar(chat, ORDENES[valor].lstrip("!"), mensaje_id, menu, confirmar=True)
        elif tipo == "g":
            self._grafica(chat, valor)
        elif tipo == "f":
            self._archivos(chat, valor, mensaje_id)
        elif tipo == "e":
            ruta = self.archivos.get(valor)
            if ruta and Path(ruta).is_file():
                self.bot.enviar_archivo(chat, Path(ruta))
        elif tipo == "d":
            self._con_documento(chat, valor)

    @staticmethod
    def _menu_de(datos: str) -> str:
        for nombre, (_, filas) in MENUS.items():
            if any(c == datos for fila in filas for _, c in fila) and nombre != "inicio":
                return nombre
        return "inicio"

    def _orden(self, chat: int, clave: str, mensaje_id, menu: str) -> None:
        frase = ORDENES.get(clave)
        if frase is None:
            return
        if frase.startswith("!"):
            nombre = frase[1:].split()[0].capitalize()
            self._pintar(chat, f"⚠️ ¿Seguro? *{frase[1:].capitalize()}*", [[(f"✅ Sí, {nombre.lower()}", f"s:{clave}"),
                                                                            ("❌ No", f"m:{menu}")]], mensaje_id)
            return
        self._ejecutar(chat, frase, mensaje_id, menu)

    def _ejecutar(self, chat: int, frase: str, mensaje_id, menu: str, confirmar: bool = False) -> None:
        respuesta = self.bot.procesar(frase, "telegram") or "Hecho."
        if confirmar and self.bot.asistente is not None and getattr(self.bot.asistente, "ultimo_resultado", None) is not None \
                and (self.bot.asistente.ultimo_resultado.datos or {}).get("pendiente"):
            respuesta = self.bot.procesar("sí", "telegram") or "Hecho."
        self.bot.enviar_generado(chat)
        self.mostrar(chat, menu, mensaje_id, nota=f"💬 {respuesta}")

    # ── gráficas ──────────────────────────────────────────────────
    def _grafica(self, chat: int, cual: str) -> None:
        try:
            ruta = getattr(self, f"_g_{cual}")()
        except Exception as error:
            logging.exception("Gráfica %s", cual)
            self.bot.enviar(chat, f"No he podido hacer la gráfica: {error}")
            return
        if isinstance(ruta, str):
            self.bot.enviar(chat, ruta)
        else:
            self.bot.enviar_foto(chat, ruta)

    def _g_cpu(self):
        m = self.muestreo
        if len(m.cpu) < 2:
            m.tomar()
            time.sleep(1)
            m.tomar()
        horas = list(m.horas)
        paso = max(1, len(horas) // 6)
        etiquetas = [h if i % paso == 0 or i == len(horas) - 1 else "" for i, h in enumerate(horas)]
        return grafica_lineas("CPU y RAM", [("CPU", list(m.cpu), _AZUL), ("RAM", list(m.ram), _NARANJA)], etiquetas,
                              self._carpeta, subtitulo=f"Última hora · cada {m.intervalo:g} s")

    def _g_disco(self):
        import psutil

        nombres, usos, detalle = [], [], []
        for p in psutil.disk_partitions(all=False):
            if p.fstype in {"squashfs", "tmpfs", "devtmpfs", "overlay"} or "/snap" in p.mountpoint or "loop" in p.device:
                continue
            try:
                u = psutil.disk_usage(p.mountpoint)
            except OSError:
                continue
            nombres.append(p.mountpoint if len(p.mountpoint) < 14 else "…" + p.mountpoint[-12:])
            usos.append(u.percent)
            detalle.append(f"{p.mountpoint} {u.free / 1e9:.0f} GB libres")
        if not usos:
            return "No encuentro discos."
        return grafica_barras("Discos: % ocupado", nombres[:10], usos[:10], self._carpeta, unidad="%", maximo=100,
                              subtitulo=" · ".join(detalle[:3]), color=_AZUL)

    def _g_foco(self):
        from ..core.foco import ModoFoco

        a = self.bot.asistente
        if a is None:
            return "No tengo acceso al modo foco."
        e = a.servicios.setdefault("foco", ModoFoco(a)).estadisticas()
        return grafica_barras("Foco de la semana", ["L", "M", "X", "J", "V", "S", "D"], [float(x) for x in e["semana"]],
                              self._carpeta, unidad=" min", color=_VERDE,
                              subtitulo=f"{e['semana_min']} min esta semana · racha {e['racha_dias']} días · "
                                        f"{e['distracciones_semana']} distracciones")

    def _g_gasto(self):
        a = self.bot.asistente
        contador = getattr(getattr(a, "agente", None), "contador", None)
        if contador is None:
            return "No llevo la cuenta del gasto de IA (necesita el modo automático)."
        dias = contador.por_dia()
        total = sum(d["coste"] for d in dias)
        return grafica_barras("Gasto de IA este mes", [d["dia"][8:].lstrip("0") for d in dias], [d["coste"] for d in dias],
                              self._carpeta, unidad=" $", color=_NARANJA, formato="{:.2f}",
                              subtitulo=f"Total {total:.2f} $ · {sum(d['llamadas'] for d in dias)} llamadas")

    # ── archivos ──────────────────────────────────────────────────
    def _archivos(self, chat: int, cual: str, mensaje_id) -> None:
        from ..core.avisos_pc import carpeta_descargas

        casa = Path.home()
        carpetas = {"descargas": [carpeta_descargas()],
                    "capturas": [casa / "Imágenes" / "Capturas", casa / "Pictures" / "Screenshots", Path(self.bot.aj.ruta("datos"))],
                    "documentos": [casa / "Documentos", casa / "Documents", casa / "Escritorio", casa / "Desktop"]}[cual]
        extensiones = {"capturas": {".png", ".jpg", ".jpeg"},
                       "documentos": {".pdf", ".docx", ".odt", ".xlsx", ".ods", ".pptx", ".txt", ".md", ".csv"}}.get(cual)
        vistos = []
        for c in carpetas:
            if not c or not Path(c).is_dir():
                continue
            for p in Path(c).iterdir() if cual != "capturas" else Path(c).rglob("*.png"):
                if p.is_file() and not p.name.startswith(".") and (extensiones is None or p.suffix.lower() in extensiones):
                    vistos.append(p)
        vistos = sorted(set(vistos), key=lambda p: p.stat().st_mtime, reverse=True)[:8]
        if not vistos:
            self.mostrar(chat, "archivos", mensaje_id, nota="No hay archivos ahí.")
            return
        filas = []
        for p in vistos:
            clave = f"{abs(hash(str(p))) % 10**8:x}"
            self.archivos[clave] = str(p)
            tam = p.stat().st_size
            filas.append([(f"📎 {p.name[:38]} · {tam / 1e6:.1f} MB" if tam > 1e5 else f"📎 {p.name[:42]}", f"e:{clave}")])
        filas.append([("⬅️ Volver", "m:archivos")])
        self._pintar(chat, "Toca uno y te lo mando:", filas, mensaje_id)

    def documento_recibido(self, chat: int, documento: dict) -> None:
        nombre = Path(documento.get("file_name") or f"documento_{int(time.time())}").name
        destino_carpeta = Path(os.path.expanduser(self.bot.aj.get("integraciones.telegram.carpeta_documentos",
                                                                   str(Path.home() / "Descargas" / "Jarvis"))))
        if documento.get("file_size", 0) > 20_000_000:
            self.bot.enviar(chat, "Telegram no deja a los bots bajar archivos de más de 20 MB.")
            return
        ruta = self.bot.descargar(documento["file_id"], destino_carpeta / nombre)
        self.documentos[chat] = str(ruta)
        self._pintar(chat, f"📄 *{nombre}* guardado en el PC.\n¿Qué hago con él?", [
            [("📝 Resúmelo", "d:resumir"), ("❓ Preguntar", "d:preguntar")],
            [("📂 Abrir en el PC", "d:abrir"), ("🖨 Imprimir", "d:imprimir")],
            [("🗑 Borrar", "d:borrar")]])

    def _con_documento(self, chat: int, accion: str, pregunta: str = "") -> None:
        ruta = self.documentos.get(chat)
        if not ruta or not Path(ruta).exists():
            self.bot.enviar(chat, "Ya no tengo ese documento. Mándamelo otra vez.")
            return
        a = self.bot.asistente
        if accion == "preguntar":
            self.preguntando.add(chat)
            self.bot.enviar(chat, "Escríbeme la pregunta sobre el documento.")
        elif accion in {"resumir", "responder"} and a is not None:
            cmd = a.registro.obtener("resumir_documento")
            res = a.ejecutar_comando(cmd, {"nombre": ruta, "pregunta": pregunta})
            self.bot.enviar(chat, res.texto or "No he podido leerlo.")
        elif accion == "abrir" and a is not None:
            a.plataforma.abrir(ruta)
            self.bot.enviar(chat, "Abierto en el PC.")
        elif accion == "imprimir":
            impresora = shutil.which("lp") or shutil.which("lpr")
            if impresora:
                import subprocess

                subprocess.run([impresora, ruta], capture_output=True, timeout=30)
                self.bot.enviar(chat, "🖨 Enviado a la impresora.")
            elif os.name == "nt":
                os.startfile(ruta, "print")  # type: ignore[attr-defined]
                self.bot.enviar(chat, "🖨 Enviado a la impresora.")
            else:
                self.bot.enviar(chat, "No encuentro el sistema de impresión (instala cups).")
        elif accion == "borrar":
            Path(ruta).unlink(missing_ok=True)
            self.documentos.pop(chat, None)
            self.bot.enviar(chat, "🗑 Borrado.")

    def pregunta_pendiente(self, chat: int, texto: str) -> bool:
        """Si el chat iba a preguntar algo del documento, responde con él y devuelve True."""
        if chat not in self.preguntando:
            return False
        self.preguntando.discard(chat)
        self._con_documento(chat, "responder", texto)
        return True
