"""
Control remoto por Telegram: manda órdenes a Jarvis desde el móvil.

1. Crea un bot con @BotFather y pon el token en ``.env``:
       TELEGRAM_BOT_TOKEN=123456:ABC...
2. Activa ``integraciones.telegram.activado: true`` en config.yaml.
3. Escribe al bot: te responderá con tu chat_id. Añádelo a
   ``integraciones.telegram.chats_permitidos`` y reinicia Jarvis.

Solo los chats permitidos pueden dar órdenes. Con ``reenviar_avisos``,
los temporizadores, recordatorios y sugerencias también llegan al móvil.
"""

from __future__ import annotations

import json
import logging
import os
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

    def avisar(self, titulo: str, texto: str) -> None:
        if self.aj.get("integraciones.telegram.reenviar_avisos", True):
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
        while not self._parar.is_set():
            try:
                respuesta = self._api("getUpdates", espera=40, offset=self._offset, timeout=30)
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                logging.debug("Telegram: %s", error)
                time.sleep(10)
                continue
            for update in respuesta.get("result", []):
                self._offset = update["update_id"] + 1
                mensaje = update.get("message") or {}
                texto = (mensaje.get("text") or "").strip()
                chat = (mensaje.get("chat") or {}).get("id")
                if not texto or chat is None:
                    continue
                if chat not in self.permitidos:
                    logging.warning("Telegram: chat %s no autorizado", chat)
                    self.enviar(chat, f"No estás autorizado. Tu chat_id es {chat}: añádelo a chats_permitidos.")
                    continue
                if texto == "/start":
                    self.enviar(chat, "Hola, soy Jarvis. Escríbeme órdenes como si me hablaras.")
                    continue
                self.enviar(chat, self.procesar(texto.lstrip("/"), "telegram") or "Hecho.")
