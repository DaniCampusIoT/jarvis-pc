"""
Contador de uso de la IA: tokens y coste por modelo y día, presupuesto y
registro de las últimas peticiones (qué modelo respondió, por qué y cuánto
costó). Se guarda en ``data/ia_uso.json`` junto con el modo elegido.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path

MODOS = ("auto", "rapido", "potente", "local")


class Contador:
    def __init__(self, ruta: Path, precios: dict[str, tuple[float, float]] | None = None):
        self.ruta = Path(ruta)
        self.precios = precios or {}  # etiqueta → (USD por millón de tokens de entrada, de salida)
        self._lock = threading.RLock()
        self._local = threading.local()
        self._ultimo_guardado = 0.0
        try:
            self.datos = json.loads(self.ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.datos = {}
        self.datos.setdefault("dias", {})
        self.datos.setdefault("recientes", [])
        self.datos.setdefault("preferencias", {})

    # ── preferencias ──────────────────────────────────────────────
    @property
    def modo(self) -> str:
        modo = self.datos["preferencias"].get("modo", "auto")
        return modo if modo in MODOS else "auto"

    @modo.setter
    def modo(self, valor: str) -> None:
        if valor not in MODOS:
            raise ValueError(f"Modo desconocido: {valor}")
        with self._lock:
            self.datos["preferencias"]["modo"] = valor
        self.guardar(forzar=True)

    def privacidad(self, por_defecto: bool) -> bool:
        valor = self.datos["preferencias"].get("privacidad_estricta")
        return por_defecto if valor is None else bool(valor)

    def preferencia(self, clave: str, por_defecto):
        valor = self.datos["preferencias"].get(clave)
        return por_defecto if valor is None else valor

    def fijar(self, clave: str, valor) -> None:
        with self._lock:
            self.datos["preferencias"][clave] = valor
        self.guardar(forzar=True)

    def fijar_privacidad(self, valor: bool) -> None:
        with self._lock:
            self.datos["preferencias"]["privacidad_estricta"] = bool(valor)
        self.guardar(forzar=True)

    # ── uso ───────────────────────────────────────────────────────
    def coste(self, etiqueta: str, entrada: int, salida: int, cache_lectura: int = 0, cache_escritura: int = 0) -> float:
        """Leer de la caché cuesta una décima parte de la entrada normal; escribir en ella, un 25 % más."""
        p_in, p_out = self.precios.get(etiqueta, (0.0, 0.0))
        return ((entrada + cache_lectura * 0.1 + cache_escritura * 1.25) * p_in + salida * p_out) / 1_000_000

    def sumar(self, etiqueta: str, entrada: int, salida: int, cache_lectura: int = 0, cache_escritura: int = 0) -> None:
        """Lo llaman los modelos tras cada llamada a su API (desde cualquier hilo)."""
        coste = self.coste(etiqueta, entrada, salida, cache_lectura, cache_escritura)
        ahorro = self.coste(etiqueta, entrada + cache_lectura + cache_escritura, salida) - coste  # frente a no usar caché
        entrada += cache_lectura + cache_escritura  # tokens de entrada totales, para mostrar
        hoy = datetime.now().date().isoformat()
        with self._lock:
            fila = self.datos["dias"].setdefault(hoy, {}).setdefault(etiqueta, {"entrada": 0, "salida": 0, "coste": 0.0, "llamadas": 0})
            fila["entrada"] += entrada
            fila["salida"] += salida
            if cache_lectura or cache_escritura:
                fila["cache"] = fila.get("cache", 0) + cache_lectura
                fila["ahorro"] = round(fila.get("ahorro", 0.0) + ahorro, 6)
            fila["coste"] = round(fila["coste"] + coste, 6)
            fila["llamadas"] += 1
        registro = getattr(self._local, "registro", None)
        if registro is not None:
            registro["entrada"] += entrada
            registro["salida"] += salida
            registro["coste"] = round(registro["coste"] + coste, 6)
            if etiqueta not in registro["modelos"]:
                registro["modelos"].append(etiqueta)
        self.guardar()

    def empezar(self, peticion: str, tipo: str = "chat") -> dict:
        registro = {"hora": datetime.now().isoformat(timespec="seconds"), "tipo": tipo, "peticion": peticion[:120],
                    "ruta": "", "modelo": "", "modelos": [], "entrada": 0, "salida": 0, "coste": 0.0, "ms": 0,
                    "ok": True, "_t": time.monotonic()}
        self._local.registro = registro
        return registro

    def terminar(self, registro: dict, modelo: str, ok: bool, ruta: str = "") -> None:
        registro.update(modelo=modelo, ok=ok, ruta=ruta or registro["ruta"],
                        ms=int((time.monotonic() - registro.pop("_t", time.monotonic())) * 1000))
        if getattr(self._local, "registro", None) is registro:
            self._local.registro = None
        with self._lock:
            self.datos["recientes"] = (self.datos["recientes"] + [registro])[-60:]
        self.guardar(forzar=True)

    # ── consultas ─────────────────────────────────────────────────
    def _filas(self, prefijo: str) -> dict[str, dict]:
        total: dict[str, dict] = {}
        with self._lock:
            for dia, modelos in self.datos["dias"].items():
                if not dia.startswith(prefijo):
                    continue
                for etiqueta, f in modelos.items():
                    t = total.setdefault(etiqueta, {"entrada": 0, "salida": 0, "coste": 0.0, "llamadas": 0, "cache": 0, "ahorro": 0.0})
                    for k in t:
                        t[k] += f.get(k, 0)
        return total

    def por_modelo(self, periodo: str = "mes") -> dict[str, dict]:
        ahora = datetime.now()
        return self._filas(ahora.strftime("%Y-%m-%d") if periodo == "hoy" else ahora.strftime("%Y-%m"))

    def por_dia(self) -> list[dict]:
        """Gasto de cada día del mes en curso (hasta hoy), con el desglose por modelo."""
        hoy = datetime.now().date()
        with self._lock:
            dias = {d: dict(m) for d, m in self.datos["dias"].items()}
        salida = []
        for n in range(1, hoy.day + 1):
            dia = hoy.replace(day=n).isoformat()
            modelos = {et: round(f.get("coste", 0.0), 6) for et, f in dias.get(dia, {}).items() if f.get("llamadas")}
            salida.append({"dia": dia, "coste": round(sum(modelos.values()), 6), "modelos": modelos,
                           "llamadas": sum(f.get("llamadas", 0) for f in dias.get(dia, {}).values())})
        return salida

    def gasto(self, periodo: str = "mes") -> float:
        return round(sum(f["coste"] for f in self.por_modelo(periodo).values()), 4)

    def recientes(self, n: int = 20) -> list[dict]:
        with self._lock:
            return list(reversed(self.datos["recientes"][-n:]))

    def aviso_pendiente(self, presupuesto: float, umbral: float = 0.8) -> str | None:
        """Texto de aviso (una vez al mes) al pasar el umbral o el presupuesto."""
        if presupuesto <= 0:
            return None
        gastado, mes = self.gasto("mes"), datetime.now().strftime("%Y-%m")
        nivel = "agotado" if gastado >= presupuesto else "umbral" if gastado >= presupuesto * umbral else None
        if nivel is None:
            return None
        clave = f"{mes}:{nivel}"
        with self._lock:
            if self.datos["preferencias"].get("ultimo_aviso") == clave:
                return None
            self.datos["preferencias"]["ultimo_aviso"] = clave
        self.guardar(forzar=True)
        if nivel == "agotado":
            return (f"He llegado al presupuesto de IA de este mes ({presupuesto:g} $). A partir de ahora solo uso los "
                    "modelos gratuitos o el local. Puedes subirlo en config.yaml, en ia.presupuesto_mensual_usd.")
        return f"Llevas {gastado:.2f} $ de IA este mes, el {gastado / presupuesto:.0%} del presupuesto ({presupuesto:g} $)."

    def guardar(self, forzar: bool = False) -> None:
        if not forzar and time.monotonic() - self._ultimo_guardado < 5:
            return
        self._ultimo_guardado = time.monotonic()
        with self._lock:
            # Solo los últimos 120 días.
            for dia in sorted(self.datos["dias"])[:-120]:
                del self.datos["dias"][dia]
            texto = json.dumps(self.datos, ensure_ascii=False, indent=1)
        try:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            self.ruta.write_text(texto, encoding="utf-8")
        except OSError as error:
            logging.warning("No puedo guardar el uso de la IA: %s", error)
