"""
Monitor del equipo: disparadores por evento y detección de contexto.

Eventos (se configuran en ``rutinas.yaml`` → ``eventos:``):
    inicio                                   al arrancar Jarvis
    bateria_baja (umbral)                    la batería baja del umbral
    cargador_conectado / cargador_desconectado
    app_abierta / app_cerrada (app)          un proceso aparece / desaparece
    usb_conectado / usb_desconectado         se monta / desmonta una unidad
    auriculares_conectados / auriculares_desconectados
    red_conectada / red_desconectada         hay / deja de haber Internet

Contexto: si otra aplicación está usando el micrófono (una videollamada),
Jarvis entra en modo reunión (no habla, no escucha "oye Jarvis"); con un
juego, modo juego (sin sugerencias). Al terminar vuelve al modo normal.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from dataclasses import dataclass, field

_AURICULARES = ("headphone", "auricular", "headset", "buds", "airpods", "bluetooth", "cascos", "wh-", "jabra")


@dataclass
class ReglaEvento:
    evento: str
    ordenes: list[str]
    app: str = ""
    umbral: int = 20
    nombre: str = ""
    ultima: float = field(default=float("-inf"))  # nunca: monotonic() puede empezar cerca de 0 al arrancar


class Monitor:
    def __init__(self, asistente):
        self.asistente = asistente
        self.aj = asistente.aj
        self.reglas: list[ReglaEvento] = []
        self._parar = threading.Event()
        self._estado: dict = {}
        self.situacion_manual = False
        self._detectado = "normal"

    # ── contexto ──────────────────────────────────────────────────
    def fijar_situacion(self, situacion: str, manual: bool = False) -> None:
        anterior = self.asistente.situacion
        self.asistente.situacion = situacion
        self.situacion_manual = manual and situacion != "normal"
        voz = self.asistente.servicios.get("voz")
        if voz is not None:
            pausar = situacion == "reunion" and self.aj.get("contexto.reunion_pausa_microfono", True)
            (voz.pausada.set if pausar else voz.pausada.clear)()
        if situacion != anterior:
            logging.info("Situación: %s → %s", anterior, situacion)
            for fn in self.asistente.al_cambiar_situacion:
                fn(situacion)

    def detectar(self, estado: dict) -> str:
        """Qué situación sugiere el estado del equipo."""
        microfono = estado.get("microfono")
        if microfono:
            ignorar = [a.lower() for a in self.aj.get("contexto.ignorar_microfono", []) or []]
            if any(not any(i in app for i in ignorar) for app in microfono):
                return "reunion"
        juegos = {a.lower() for a in self.aj.get("contexto.apps_juego", []) or []}
        if juegos & set(estado.get("procesos", set())):
            return "juego"
        return "normal"

    def _detectar_situacion(self, estado: dict) -> None:
        if not self.aj.get("contexto.deteccion_automatica", True):
            return
        nueva = self.detectar(estado)
        # Solo se actúa cuando cambia lo detectado: si el usuario dice
        # "modo normal" en mitad de una llamada, se respeta hasta que acabe.
        if nueva == self._detectado:
            return
        self._detectado = nueva
        if self.situacion_manual:  # un modo elegido a mano no se toca
            return
        if nueva != self.asistente.situacion:
            self.fijar_situacion(nueva)
            avisos = {
                "reunion": "Otra aplicación está usando el micrófono: modo reunión, me quedo callado. "
                           "Di o escribe 'modo normal' para desactivarlo.",
                "juego": "Modo juego: sin interrupciones.",
                "normal": "Vuelvo al modo normal.",
            }
            self.asistente._mostrar(avisos[nueva])
            self.asistente.plataforma.notificar("Jarvis", avisos[nueva])

    # ── bucle ─────────────────────────────────────────────────────
    def iniciar(self) -> None:
        threading.Thread(target=self._bucle, name="monitor", daemon=True).start()

    def detener(self) -> None:
        self._parar.set()

    def _bucle(self) -> None:
        self._disparar("inicio")
        intervalo = float(self.aj.get("eventos.intervalo_segundos", 10))
        while not self._parar.wait(intervalo):
            try:
                self.revisar()
            except Exception:
                logging.exception("Error en el monitor")

    def leer_estado(self) -> dict:
        import psutil

        estado: dict = {}
        procesos = set()
        for p in psutil.process_iter(["name"]):
            nombre = (p.info.get("name") or "").lower()
            if nombre:
                procesos.add(nombre.removesuffix(".exe"))
        estado["procesos"] = procesos
        bateria = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        if bateria is not None:
            estado["bateria"] = (bateria.percent, bateria.power_plugged)
        estado["microfono"] = self.asistente.plataforma.apps_usando_microfono()
        estado["discos"] = {d.mountpoint for d in psutil.disk_partitions(all=False)}
        audio = self.asistente.plataforma.dispositivos_audio()
        if audio is not None:
            estado["auriculares"] = any(k in d.lower() for d in audio for k in _AURICULARES)
        ahora = time.monotonic()
        if ahora - self._estado.get("_red_ts", 0) > 30:
            estado["_red_ts"] = ahora
            try:
                socket.create_connection(("1.1.1.1", 443), timeout=2).close()
                estado["red"] = True
            except OSError:
                estado["red"] = False
        else:
            estado["_red_ts"] = self._estado.get("_red_ts", 0)
            if "red" in self._estado:
                estado["red"] = self._estado["red"]
        return estado

    def revisar(self, estado: dict | None = None) -> list[str]:
        """Compara con la revisión anterior y dispara los eventos. Devuelve los eventos."""
        estado = estado if estado is not None else self.leer_estado()
        previo, self._estado = self._estado, estado
        self._detectar_situacion(estado)
        if not previo:
            return []
        eventos: list[tuple[str, dict]] = []

        if "bateria" in estado and "bateria" in previo:
            (pct, enchufado), (pct0, enchufado0) = estado["bateria"], previo["bateria"]
            if enchufado and not enchufado0:
                eventos.append(("cargador_conectado", {}))
            if enchufado0 and not enchufado:
                eventos.append(("cargador_desconectado", {}))
            if not enchufado:
                eventos.append(("_bateria", {"pct": pct, "pct0": pct0}))

        for p in estado.get("procesos", set()) - previo.get("procesos", set()):
            eventos.append(("app_abierta", {"proceso": p}))
        for p in previo.get("procesos", set()) - estado.get("procesos", set()):
            eventos.append(("app_cerrada", {"proceso": p}))
        if estado.get("discos", set()) - previo.get("discos", set()):
            eventos.append(("usb_conectado", {}))
        if previo.get("discos", set()) - estado.get("discos", set()):
            eventos.append(("usb_desconectado", {}))
        if "auriculares" in estado and "auriculares" in previo and estado["auriculares"] != previo["auriculares"]:
            eventos.append(("auriculares_conectados" if estado["auriculares"] else "auriculares_desconectados", {}))
        if "red" in estado and "red" in previo and estado["red"] != previo["red"]:
            eventos.append(("red_conectada" if estado["red"] else "red_desconectada", {}))

        disparados = []
        for evento, datos in eventos:
            disparados += self._disparar(evento, **datos)
        return disparados

    def _disparar(self, evento: str, **datos) -> list[str]:
        disparados = []
        if evento == "_bateria":
            umbral_global = int(self.aj.get("eventos.bateria_baja", 20))
            if datos["pct"] <= umbral_global < datos["pct0"] and not any(r.evento == "bateria_baja" for r in self.reglas):
                self.asistente.notificar(f"Batería al {datos['pct']:.0f} por ciento. Conecta el cargador.", "Batería")
            for regla in self.reglas:
                if regla.evento == "bateria_baja" and datos["pct"] <= regla.umbral < datos["pct0"]:
                    disparados.append(self._ejecutar(regla))
            return disparados
        for regla in self.reglas:
            if regla.evento != evento:
                continue
            if regla.app and regla.app.lower() not in datos.get("proceso", ""):
                continue
            if evento in {"app_abierta", "app_cerrada"} and not regla.app:
                continue
            disparados.append(self._ejecutar(regla))
        return disparados

    def _ejecutar(self, regla: ReglaEvento) -> str:
        # Evita ráfagas (un programa que abre varios procesos a la vez).
        if time.monotonic() - regla.ultima < 60:
            return ""
        regla.ultima = time.monotonic()
        logging.info("Evento %s → %s", regla.evento, regla.ordenes)
        for orden in regla.ordenes:
            self.asistente.procesar(orden, origen="automatizacion")
        return regla.evento
