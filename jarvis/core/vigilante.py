"""
Vigilante de Google: cada pocos minutos mira si ha llegado un correo de los
que te interesan (lista de «avísame cuando me escriba…») y si alguna reunión
empieza pronto, y te avisa con notificación y voz (respetando el modo:
en reunión o no molestar solo notifica).

Lo ya avisado se guarda en ``data/google_vistos.json`` para no repetir.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta


class VigilanteGoogle:
    def __init__(self, asistente):
        self.asistente = asistente
        self.aj = asistente.aj
        self._parar = threading.Event()
        self._ruta = self.aj.ruta("datos") / "google_vistos.json"
        self._vistos = self._cargar()

    def _cargar(self) -> dict:
        try:
            datos = json.loads(self._ruta.read_text(encoding="utf-8"))
            return {"correos": list(datos.get("correos", [])), "reuniones": list(datos.get("reuniones", []))}
        except (OSError, ValueError):
            return {"correos": [], "reuniones": [], "nuevo": True}

    def _guardar(self) -> None:
        self._vistos["correos"] = self._vistos["correos"][-500:]
        self._vistos["reuniones"] = self._vistos["reuniones"][-200:]
        datos = {"correos": self._vistos["correos"], "reuniones": self._vistos["reuniones"]}
        self._ruta.parent.mkdir(parents=True, exist_ok=True)
        self._ruta.write_text(json.dumps(datos), encoding="utf-8")

    # ── bucle ─────────────────────────────────────────────────────
    def iniciar(self) -> None:
        threading.Thread(target=self._bucle, name="vigilante-google", daemon=True).start()

    def detener(self) -> None:
        self._parar.set()

    def _bucle(self) -> None:
        if self._parar.wait(20):  # deja arrancar al resto primero
            return
        while True:
            self.revisar()
            minutos = max(1.0, float(self.aj.get("google.intervalo_minutos", 2)))
            if self._parar.wait(minutos * 60):
                return

    def revisar(self, ahora: datetime | None = None) -> list[str]:
        from ..skills import google

        if not google.conectado(self.asistente):
            return []
        avisos: list[str] = []
        for tarea in (self._correos, self._reuniones):
            try:
                avisos += tarea(ahora or datetime.now())
            except Exception as error:
                logging.warning("Vigilante de Google: %s", error)
        self._vistos.pop("nuevo", None)
        self._guardar()
        return avisos

    # ── correos importantes ───────────────────────────────────────
    def _correos(self, ahora: datetime) -> list[str]:
        from ..skills import google

        if not self.aj.get("google.avisos_correo", True):
            return []
        q = google.consulta_importantes(google.leer_avisos(self.asistente))
        if q is None:
            return []
        s = google.sesion(self.asistente)
        ids = [m["id"] for m in google._pedir(s, "GET", f"{google.GMAIL}/messages", params={"q": q, "maxResults": 10}).get("messages", [])]
        nuevos = [i for i in ids if i not in self._vistos["correos"]]
        self._vistos["correos"] += nuevos
        if self._vistos.get("nuevo"):  # primera vez: no avisar de lo que ya había
            return []
        avisos = []
        for i in reversed(nuevos[:5]):
            m = google._pedir(s, "GET", f"{google.GMAIL}/messages/{i}", params={"format": "metadata", "metadataHeaders": ["From", "Subject"]})
            c = google._cabeceras(m)
            texto = f"Correo nuevo de {google._remitente(c.get('from', 'alguien'))}: {c.get('subject') or 'sin asunto'}."
            self.asistente.notificar(texto, titulo="Correo")
            avisos.append(texto)
        return avisos

    # ── reuniones que empiezan pronto ─────────────────────────────
    def _reuniones(self, ahora: datetime) -> list[str]:
        from ..skills import google

        antelacion = float(self.aj.get("google.aviso_reuniones_minutos", 10))
        if antelacion <= 0:
            return []
        avisos = []
        for ev in google.eventos_detalle(self.asistente, ahora - timedelta(minutes=1), ahora + timedelta(minutes=antelacion + 1)):
            clave = f"{ev['id']}@{ev['inicio']:%Y%m%d%H%M}"
            if clave in self._vistos["reuniones"] or ev["inicio"] < ahora - timedelta(minutes=1):
                continue
            self._vistos["reuniones"].append(clave)
            minutos = max(0, round((ev["inicio"] - ahora).total_seconds() / 60))
            cuando = "ya" if minutos == 0 else f"en {minutos} minuto{'s' if minutos != 1 else ''}"
            texto = f"«{ev['titulo']}» empieza {cuando}." + (" Di «únete a la reunión» para entrar." if ev["enlace"] else "")
            self.asistente.notificar(texto, titulo="Reunión")
            avisos.append(texto)
        return avisos


