"""
Modo foco: «concéntrame 50 minutos».

Activa «no molestar», vigila la ventana activa y, si abres algo de la lista
``foco.distracciones`` (YouTube, redes...), te avisa con una notificación
(y cierra la pestaña si ``foco.cerrar_pestanas``). Al terminar dice cuánto
has aguantado y lo guarda en ``data/foco.json`` para las estadísticas.
Todo con reglas: no gasta IA.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

DISTRACCIONES = ["youtube", "twitter", " / x", "instagram", "facebook", "tiktok", "reddit", "netflix", "twitch",
                 "prime video", "disney+", "9gag", "forocoches", "marca.com", "as.com"]


class ModoFoco:
    def __init__(self, asistente):
        self.asistente = asistente
        self.aj = asistente.aj
        self.ruta = Path(self.aj.ruta("datos")) / "foco.json"
        self.activo = False
        self.inicio = self.fin = 0.0
        self.distracciones = 0
        self._previa = "normal"
        self._ultimo_aviso = 0.0
        self._parar = threading.Event()

    # ── sesiones ──────────────────────────────────────────────────
    def iniciar(self, minutos: int) -> None:
        if self.activo:
            self.terminar(guardar=True, avisar=False)
        self.activo, self.distracciones = True, 0
        self.inicio = time.time()
        self.fin = self.inicio + minutos * 60
        self._previa = self.asistente.situacion if self.asistente.situacion != "no_molestar" else "normal"
        self._situacion("no_molestar")
        self._parar = threading.Event()
        threading.Thread(target=self._bucle, args=(self._parar,), name="foco", daemon=True).start()

    def restante(self) -> int:
        return max(0, int(self.fin - time.time())) if self.activo else 0

    def terminar(self, guardar: bool = True, avisar: bool = True) -> str:
        if not self.activo:
            return "No estabas en modo foco."
        self._parar.set()
        self.activo = False
        minutos = round((min(time.time(), self.fin) - self.inicio) / 60)
        planeados = round((self.fin - self.inicio) / 60)
        if guardar and minutos >= 1:
            self._guardar({"fecha": date.today().isoformat(), "hora": datetime.fromtimestamp(self.inicio).strftime("%H:%M"),
                           "minutos": minutos, "planeados": planeados, "distracciones": self.distracciones})
        self._situacion(self._previa)
        completo = minutos >= planeados
        texto = (f"¡Foco completado! {minutos} minutos" if completo else f"Foco terminado: {minutos} de {planeados} minutos")
        texto += (", sin distracciones." if not self.distracciones else
                  f", con {self.distracciones} distracci{'ón' if self.distracciones == 1 else 'ones'}.")
        hoy = self.estadisticas()["hoy_min"]
        if hoy > minutos:
            texto += f" Hoy llevas {hoy} minutos de concentración."
        if avisar:
            self.asistente.notificar(texto, "Modo foco")
        return texto

    def _situacion(self, modo: str) -> None:
        monitor = self.asistente.servicios.get("monitor")
        if monitor is not None:
            monitor.fijar_situacion(modo, manual=True)
        else:
            self.asistente.situacion = modo

    # ── vigilancia ────────────────────────────────────────────────
    def _bucle(self, parar: threading.Event) -> None:
        lista = [d.lower() for d in (self.aj.get("foco.distracciones") or DISTRACCIONES)]
        while not parar.wait(5):
            if time.time() >= self.fin:
                self.terminar()
                return
            try:
                titulo = self.asistente.plataforma.titulo_ventana_activa().lower()
            except Exception:
                titulo = ""
            hallada = next((d.strip(" /") for d in lista if d and d in titulo), None)
            if hallada and time.time() - self._ultimo_aviso > 60:
                self._ultimo_aviso = time.time()
                self.distracciones += 1
                minutos = max(1, self.restante() // 60)
                logging.info("Foco: distracción (%s)", hallada)
                if self.aj.get("foco.cerrar_pestanas", False):
                    self.asistente.plataforma.pulsar_teclas(["ctrl", "w"])
                self.asistente.plataforma.notificar("Modo foco", f"Eso es {hallada.title()}. Te quedan {minutos} min de foco.")

    # ── estadísticas ──────────────────────────────────────────────
    def _leer(self) -> list[dict]:
        try:
            return json.loads(self.ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _guardar(self, sesion: dict) -> None:
        sesiones = (self._leer() + [sesion])[-1000:]
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(sesiones, ensure_ascii=False), encoding="utf-8")

    def estadisticas(self) -> dict:
        sesiones = self._leer()
        hoy = date.today()
        lunes = hoy - timedelta(days=hoy.weekday())
        dias = {s["fecha"] for s in sesiones}
        racha, d = 0, hoy if hoy.isoformat() in dias else hoy - timedelta(days=1)
        while d.isoformat() in dias:
            racha, d = racha + 1, d - timedelta(days=1)
        semana = [0] * 7
        for s in sesiones:
            f = date.fromisoformat(s["fecha"])
            if f >= lunes:
                semana[f.weekday()] += s["minutos"]
        return {
            "activo": self.activo, "restante": self.restante(),
            "hoy_min": sum(s["minutos"] for s in sesiones if s["fecha"] == hoy.isoformat()),
            "semana_min": sum(semana), "semana": semana, "racha_dias": racha,
            "distracciones_semana": sum(s.get("distracciones", 0) for s in sesiones if date.fromisoformat(s["fecha"]) >= lunes),
        }
