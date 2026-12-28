"""
Control remoto por Telegram: manda órdenes a Jarvis desde el móvil.

1. Crea un bot con @BotFather y pon el token en ``.env``:
       TELEGRAM_BOT_TOKEN=123456:ABC...
2. Activa ``integraciones.telegram.activado: true`` en config.yaml.
3. Escribe al bot: te responderá con tu chat_id. Añádelo a
   ``integraciones.telegram.chats_permitidos`` y reinicia Jarvis.

Solo los chats permitidos pueden dar órdenes. Con ``reenviar_avisos``,
los temporizadores, recordatorios y sugerencias también llegan al móvil
(``reenviar_avisos: ausente`` = solo cuando no estás delante del PC).

Además: las **notas de voz** se transcriben con Whisper en tu PC (necesita
ffmpeg) y se ejecutan como órdenes; las **fotos** se pueden describir, pasar a
texto o guardar (escribe lo que quieres en el pie de foto, o después); y si
una orden genera un archivo (p. ej. «captura de pantalla»), te llega aquí.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


class BotTelegram:
    def __init__(self, ajustes, procesar):
        self.aj = ajustes
        self.procesar = procesar
        self.token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        self.permitidos = {int(c) for c in ajustes.get("integraciones.telegram.chats_permitidos", []) or []}
        self._parar = threading.Event()
        self._offset = 0
        self.asistente = None  # lo pone __main__: para Whisper, visión y archivos generados
        from .telegram_menu import MenuTelegram

        self.menu = MenuTelegram(self)
        self.fotos: dict[int, str] = {}  # chat → última foto recibida, a la espera de qué hacer con ella

    @property
    def disponible(self) -> bool:
        return bool(self.token) and bool(self.aj.get("integraciones.telegram.activado", False))

    def _api(self, metodo: str, espera: float = 40, **params) -> dict:
        url = f"https://api.telegram.org/bot{self.token}/{metodo}"
        datos = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(urllib.request.Request(url, data=datos), timeout=espera) as r:
            return json.loads(r.read())

    def enviar(self, chat_id: int, texto: str) -> None:
        try:
            self._api("sendMessage", espera=15, chat_id=chat_id, text=texto[:4000])
        except Exception as error:
            logging.warning("Telegram: no se pudo enviar: %s", error)

    def enviar_archivo(self, chat_id: int, ruta, texto: str = "") -> None:
        """Envía un archivo (sendDocument, multipart/form-data)."""
        import uuid
        from pathlib import Path

        ruta = Path(ruta)
        limite = "----jarvis" + uuid.uuid4().hex
        partes = []
        for nombre, valor in (("chat_id", str(chat_id)), ("caption", texto[:1000])):
            partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{nombre}"\r\n\r\n{valor}\r\n'.encode())
        cabecera = (f'--{limite}\r\nContent-Disposition: form-data; name="document"; filename="{ruta.name}"\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n").encode()
        cuerpo = b"".join(partes) + cabecera + ruta.read_bytes() + f"\r\n--{limite}--\r\n".encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/sendDocument", data=cuerpo,
                                     headers={"Content-Type": f"multipart/form-data; boundary={limite}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            r.read()

    def enviar_foto(self, chat_id: int, ruta, texto: str = "") -> None:
        """Como enviar_archivo pero se ve como imagen (sendPhoto); si es muy grande, como documento."""
        from pathlib import Path

        if Path(ruta).stat().st_size > 9_000_000:
            return self.enviar_archivo(chat_id, ruta, texto)
        try:
            self._multipart("sendPhoto", chat_id, ruta, "photo", texto)
        except Exception:
            self.enviar_archivo(chat_id, ruta, texto)

    def _multipart(self, metodo: str, chat_id: int, ruta, campo: str, texto: str) -> None:
        import uuid
        from pathlib import Path

        ruta = Path(ruta)
        limite = "----jarvis" + uuid.uuid4().hex
        partes = [f'--{limite}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()
                  for n, v in (("chat_id", str(chat_id)), ("caption", texto[:1000]))]
        cabecera = (f'--{limite}\r\nContent-Disposition: form-data; name="{campo}"; filename="{ruta.name}"\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n").encode()
        cuerpo = b"".join(partes) + cabecera + ruta.read_bytes() + f"\r\n--{limite}--\r\n".encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/{metodo}", data=cuerpo,
                                     headers={"Content-Type": f"multipart/form-data; boundary={limite}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            r.read()

    def descargar(self, file_id: str, destino) -> object:
        """Descarga un archivo que te han mandado (nota de voz, foto) a ``destino``."""
        from pathlib import Path

        info = self._api("getFile", espera=20, file_id=file_id)["result"]
        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(f"https://api.telegram.org/file/bot{self.token}/{info['file_path']}", timeout=60) as r:
            destino.write_bytes(r.read())
        return destino

    def avisar(self, titulo: str, texto: str) -> None:
        modo = self.aj.get("integraciones.telegram.reenviar_avisos", True)
        if modo == "ausente" and not (self.asistente is not None and getattr(self.asistente, "ausente", False)):
            return
        if modo:
            for chat in self.permitidos:
                self.enviar(chat, f"🔔 {texto}")

    def iniciar(self) -> bool:
        if not self.disponible:
            return False
        threading.Thread(target=self._bucle, name="telegram", daemon=True).start()
        logging.info("Bot de Telegram activo (%d chats permitidos).", len(self.permitidos))
        return True

    def detener(self) -> None:
        self._parar.set()

    def _bucle(self) -> None:
        self.menu.preparar()
        while not self._parar.is_set():
            try:
                respuesta = self._api("getUpdates", espera=40, offset=self._offset, timeout=30)
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                logging.debug("Telegram: %s", error)
                time.sleep(10)
                continue
            for update in respuesta.get("result", []):
                self._offset = update["update_id"] + 1
                try:
                    if update.get("callback_query"):
                        self.menu.pulsado(update["callback_query"])
                    else:
                        self.atender(update.get("message") or {})
                except Exception:
                    logging.exception("Telegram: error atendiendo un mensaje")

    def atender(self, mensaje: dict) -> None:
        chat = (mensaje.get("chat") or {}).get("id")
        texto = (mensaje.get("text") or mensaje.get("caption") or "").strip()
        voz = mensaje.get("voice") or mensaje.get("audio")
        foto = (mensaje.get("photo") or [None])[-1]
        documento = mensaje.get("document") or {}
        if not foto and str(documento.get("mime_type", "")).startswith("image/"):
            foto = documento
        if chat is None or not (texto or voz or foto or documento):
            return
        if chat not in self.permitidos:
            logging.warning("Telegram: chat %s no autorizado", chat)
            self.enviar(chat, f"No estás autorizado. Tu chat_id es {chat}: añádelo a chats_permitidos.")
            return
        menu = _MENUS_TEXTO.get(texto.lower().split("@")[0])
        if menu:
            if texto == "/start":
                self.enviar(chat, "Hola, soy Jarvis. Usa los botones, escríbeme o mándame notas de voz, fotos y documentos.")
            self.menu.mostrar(chat, menu)
            return
        if documento and not foto:
            self.menu.documento_recibido(chat, documento)
            return
        if texto and self.menu.pregunta_pendiente(chat, texto):
            return
        if voz:
            texto = self._transcribir(chat, voz["file_id"])
            if not texto:
                return
        if foto:
            self.fotos[chat] = str(self.descargar(foto["file_id"], self._carpeta() / f"foto_{int(time.time())}.jpg"))
            if not texto:
                self.enviar(chat, "📷 Recibida. ¿Qué hago? Dime «descríbela», «copia el texto», «guárdala» "
                                  "o pregúntame algo sobre ella.")
                return
        if chat in self.fotos and (foto or _ES_FOTO.match(texto.lower())):
            self.enviar(chat, self._con_foto(chat, texto))
            return
        self._orden(chat, texto)

    # ── piezas ────────────────────────────────────────────────────
    def _carpeta(self):
        from pathlib import Path

        return Path(self.aj.ruta("datos")) / "telegram"

    def _transcribir(self, chat: int, file_id: str) -> str:
        voz = self.asistente.servicios.get("voz") if self.asistente else None
        if voz is None or getattr(voz, "_whisper", None) is None:
            self.enviar(chat, "Para entender notas de voz necesito Whisper activado en el PC.")
            return ""
        ruta = self.descargar(file_id, self._carpeta() / "nota.ogg")
        try:
            texto = voz.transcribir_archivo(ruta)
        except FileNotFoundError:
            self.enviar(chat, "Me falta ffmpeg en el PC para entender notas de voz (sudo apt install ffmpeg).")
            return ""
        if not texto:
            self.enviar(chat, "No te he entendido en la nota de voz.")
            return ""
        self.enviar(chat, f"🎙 «{texto}»")
        return texto

    def _con_foto(self, chat: int, texto: str) -> str:
        from pathlib import Path

        from ..core.comandos import normalizar

        ruta = Path(self.fotos[chat])
        t = normalizar(texto)
        if re.search(r"guarda", t):
            destino_dir = Path(self.aj.get("integraciones.telegram.carpeta_fotos") or Path.home() / "Imágenes" / "Jarvis").expanduser()
            destino_dir.mkdir(parents=True, exist_ok=True)
            destino = destino_dir / ruta.name
            ruta.replace(destino)
            del self.fotos[chat]
            return f"Guardada en {destino}."
        agente = self.asistente.agente if self.asistente else None
        if agente is None or not agente.disponible:
            return "Necesito una IA con visión para eso."
        if re.search(r"texto|transcribe|copia|lee", t):
            return agente.ver_imagen(ruta, "Transcribe el texto de esta imagen tal cual, sin comentarios.")
        pregunta = texto if not re.fullmatch(r"(describe(la|lo)?|descr[ií]bela|que es( esto)?\??|qu[eé] (es|hay))", t) else ""
        return agente.ver_imagen(ruta, (pregunta or "Describe esta imagen") + ". Responde en español, breve: dos o tres frases.")

    def _orden(self, chat: int, texto: str) -> None:
        respuesta = self.procesar(texto.lstrip("/"), "telegram") or "Hecho."
        self.enviar(chat, respuesta)
        self.enviar_generado(chat)

    def enviar_generado(self, chat: int) -> None:
        """Si la última orden generó un archivo (captura, informe...), lo manda al chat."""
        res = getattr(self.asistente, "ultimo_resultado", None) if self.asistente else None
        ruta = (getattr(res, "datos", None) or {}).get("ruta") or (getattr(res, "datos", None) or {}).get("archivo")
        if ruta:
            from pathlib import Path

            p = Path(ruta)
            if p.is_file():
                (self.enviar_foto if p.suffix.lower() in {".png", ".jpg", ".jpeg"} else self.enviar_archivo)(chat, p)


_MENUS_TEXTO = {"/start": "inicio", "/menu": "inicio", "menu": "inicio", "menú": "inicio", "🏠 menú": "inicio",
                "/pc": "pc", "/musica": "musica", "/graficas": "graficas", "/archivos": "archivos", "/dia": "dia"}
_ES_FOTO = re.compile(r".*(descr[ií]bela|describe|foto|imagen|copia el texto|transcr[ií]bela|l[eé]ela|gu[aá]rdala).*")
