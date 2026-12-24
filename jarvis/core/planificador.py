"""
Planificador en segundo plano.

Cada pocos segundos revisa:
  * temporizadores en memoria (varios a la vez),
  * recordatorios persistentes (SQLite),
  * automatizaciones de ``rutinas.yaml`` (a una hora, ciertos días),
  * hábitos: sugerencias proactivas según la hora.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime

DIAS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}


@dataclass
class Temporizador:
    id: int
    etiqueta: str
    vence: float  # time.monotonic()
    segundos: int

    def restante(self) -> int:
        return max(0, int(self.vence - time.monotonic()))


@dataclass
class Automatizacion:
    nombre: str
    hora: str  # "HH:MM"
    dias: set[int]
    ordenes: list[str]
    ultima: str = field(default="")  # fecha de última ejecución


class Planificador:
    def __init__(self, asistente, intervalo: float = 5.0):
        self.asistente = asistente
        self.intervalo = intervalo
        self.temporizadores: dict[int, Temporizador] = {}
        self.automatizaciones: list[Automatizacion] = []
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._parar = threading.Event()
        self._ultima_revision_habitos = 0.0
        self._ultimo_reentreno = time.monotonic()

    # ── temporizadores ────────────────────────────────────────────
    def nuevo_temporizador(self, segundos: int, etiqueta: str) -> Temporizador:
        with self._lock:
            t = Temporizador(next(self._ids), etiqueta, time.monotonic() + segundos, segundos)
            self.temporizadores[t.id] = t
            return t

    def cancelar_temporizadores(self, etiqueta: str | None = None) -> int:
        with self._lock:
            ids = [i for i, t in self.temporizadores.items() if not etiqueta or etiqueta in t.etiqueta]
            for i in ids:
                del self.temporizadores[i]
            return len(ids)

    # ── bucle ─────────────────────────────────────────────────────
    def iniciar(self) -> None:
        threading.Thread(target=self._bucle, name="planificador", daemon=True).start()

    def detener(self) -> None:
        self._parar.set()

    def _bucle(self) -> None:
        while not self._parar.wait(self.intervalo):
            try:
                self.tick(datetime.now())
            except Exception:
                logging.exception("Error en el planificador")

    def tick(self, ahora: datetime) -> None:
        self._revisar_temporizadores()
        self._revisar_recordatorios(ahora)
        self._revisar_automatizaciones(ahora)
        self._revisar_habitos(ahora)

    def _revisar_temporizadores(self) -> None:
        with self._lock:
            vencidos = [t for t in self.temporizadores.values() if t.restante() <= 0]
            for t in vencidos:
                del self.temporizadores[t.id]
        for t in vencidos:
            self.asistente.notificar(f"Temporizador terminado: {t.etiqueta}.", "Temporizador")

    def _revisar_recordatorios(self, ahora: datetime) -> None:
        memoria = self.asistente.memoria
        for r in memoria.recordatorios_vencidos(ahora):
            memoria.marcar_recordatorio(r["id"])
            self.asistente.notificar(f"Recordatorio: {r['texto']}", "Recordatorio")

    def _revisar_automatizaciones(self, ahora: datetime) -> None:
        hoy = ahora.date().isoformat()
        for auto in self.automatizaciones:
            if auto.ultima == hoy or ahora.weekday() not in auto.dias:
                continue
            hh, mm = map(int, auto.hora.split(":"))
            programada = ahora.replace(hour=hh, minute=mm, second=0, microsecond=0)
            # Ventana de 2 minutos para no perderla si el PC iba lento.
            if 0 <= (ahora - programada).total_seconds() < 120:
                auto.ultima = hoy
                logging.info("Automatización '%s'", auto.nombre)
                for orden in auto.ordenes:
                    self.asistente.procesar(orden, origen="automatizacion")

    def _revisar_habitos(self, ahora: datetime) -> None:
        aj = self.asistente.aj
        if not (aj.get("habitos.activado", True) and aj.get("habitos.sugerencias_proactivas", True)):
            return
        if self.asistente.situacion != "normal":
            return
        if time.monotonic() - self._ultimo_reentreno > 3600:
            self._ultimo_reentreno = time.monotonic()
            self.asistente.reentrenar_habitos()
        intervalo = float(aj.get("habitos.intervalo_revision_minutos", 15)) * 60
        if time.monotonic() - self._ultima_revision_habitos < intervalo:
            return
        self._ultima_revision_habitos = time.monotonic()

        memoria = self.asistente.memoria
        hoy = ahora.date().isoformat()
        mostradas = memoria.kv_get("sugerencias_" + hoy, [])
        hechas_hoy = {
            (f["comando"], f["argumentos"]) for f in memoria.historial(dias=1) if f["ts"].startswith(hoy)
        }
        for habito in self.asistente.habitos.habitos_para(ahora):
            clave = f"{habito.accion.comando}|{habito.accion.argumentos}"
            if clave in mostradas or (habito.accion.comando, habito.accion.argumentos) in hechas_hoy:
                continue
            mostradas.append(clave)
            memoria.kv_set("sugerencias_" + hoy, mostradas)
            canal = aj.get("habitos.canal_sugerencias", "notificacion")
            texto = f"Sueles pedirme {habito.accion.describir()} a estas horas. Di 'jarvis, hazlo' si quieres."
            self.asistente.notificar(texto, "Sugerencia", hablar=canal in {"voz", "ambos"})
            self.asistente.preparar_sugerencia(habito.accion)
            break
