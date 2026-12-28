"""
«Avísame cuando…»: vigila algo del ordenador y avisa (voz, notificación y
Telegram si lo tienes) cuando se cumple.

* ``descarga``: termina la descarga en curso (archivos .part, .crdownload…).
* ``proceso``: se cierra un programa o termina una compilación / actualización.
* ``temperatura`` / ``uso`` de la ``gpu`` o la ``cpu``: baja o sube de un valor.
* ``bateria``: llega a (o baja de) un porcentaje.
* ``internet``: vuelve (o se cae) la conexión.

Las vigilancias viven en memoria: si reinicias Jarvis, se olvidan.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .comandos import normalizar
from .tiempo import palabras_a_numeros

TEMPORALES = (".part", ".crdownload", ".download", ".partial", ".opdownload", ".!qb", ".aria2")
GRUPOS = {
    "compilacion": ["make", "ninja", "cmake", "cargo", "rustc", "gcc", "g++", "cc1", "cc1plus", "clang", "javac", "gradle",
                    "mvn", "tsc", "webpack", "vite", "go build", "dotnet build", "msbuild", "npm run build", "pyinstaller"],
    "actualizacion": ["apt", "apt-get", "dpkg", "unattended-upgr", "snap refresh", "pkcon", "packagekitd", "flatpak", "winget"],
    "copia": ["rclone", "rsync"],
}


@dataclass
class Condicion:
    tipo: str  # descarga | proceso | temperatura | uso | bateria | internet
    descripcion: str
    objetivo: str = ""  # gpu/cpu, nombre de proceso, "vuelva"/"caiga"
    umbral: float = 0.0
    menor: bool = True  # condición «baje de» (True) o «suba de» (False)
    creada: float = field(default_factory=time.time)
    estado: dict = field(default_factory=dict)


def carpeta_descargas() -> Path:
    try:
        r = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True, timeout=3)
        if r.returncode == 0 and r.stdout.strip() and Path(r.stdout.strip()) != Path.home():
            return Path(r.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    for nombre in ("Descargas", "Downloads"):
        if (Path.home() / nombre).is_dir():
            return Path.home() / nombre
    return Path.home() / "Downloads"


def _nvidia(campo: str) -> float | None:
    if not shutil.which("nvidia-smi"):
        return None
    try:
        r = subprocess.run(["nvidia-smi", f"--query-gpu={campo}", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=5)
        return float(r.stdout.split()[0]) if r.returncode == 0 and r.stdout.strip() else None
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def temperatura_cpu() -> float | None:
    import psutil

    try:
        sensores = psutil.sensors_temperatures() or {}
    except (AttributeError, OSError):
        return None
    for nombre in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
        for s in sensores.get(nombre, []):
            if s.current and (s.label in ("Package id 0", "Tctl", "Tdie", "") or nombre != "coretemp"):
                return float(s.current)
    valores = [s.current for lista in sensores.values() for s in lista if s.current]
    return max(valores) if valores else None


def medir(vig: Condicion) -> float | None:
    import psutil

    if vig.tipo == "temperatura":
        return _nvidia("temperature.gpu") if vig.objetivo == "gpu" else temperatura_cpu()
    if vig.tipo == "uso":
        return _nvidia("utilization.gpu") if vig.objetivo == "gpu" else psutil.cpu_percent(interval=None)
    if vig.tipo == "bateria":
        b = psutil.sensors_battery()
        return float(b.percent) if b else None
    return None


def hay_internet() -> bool:
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 53), timeout=2).close()
            return True
        except OSError:
            continue
    return False


def procesos(nombres: list[str]) -> list[int]:
    import psutil

    buscados = [n.lower() for n in nombres]
    yo = os.getpid()
    hallados = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if p.info["pid"] == yo:
                continue
            nombre = (p.info["name"] or "").lower()
            linea = " ".join(p.info["cmdline"] or []).lower()
            if any(b == nombre or (" " in b and b in linea) or (len(b) >= 4 and b in nombre) for b in buscados):
                hallados.append(p.info["pid"])
        except Exception:
            continue
    return hallados


def interpretar(texto: str) -> Condicion | str:
    """«cuando termine la descarga», «cuando la gpu baje de 50 grados»… → Condicion, o un mensaje si no se entiende."""
    t = palabras_a_numeros(normalizar(texto))
    t = re.sub(r"^(avisame|dime|notificame|mandame un aviso)( (cuando|si))?\s*", "", t).strip()
    numero = re.search(r"(\d+(?:[.,]\d+)?)", t)
    valor = float(numero.group(1).replace(",", ".")) if numero else None
    menor = bool(re.search(r"\b(baje|bajen|bajes|enfrie|por debajo|menos|caiga|descienda)\b", t))
    if re.search(r"\b(internet|conexion|red|wifi)\b", t):
        caida = bool(re.search(r"\b(se vaya|se caiga|caiga|no haya|pierda|se pierda|se corte|falle|desconecte)\b", t))
        return Condicion("internet", "se vaya internet" if caida else "vuelva internet", "caiga" if caida else "vuelva")
    if re.search(r"\bbateria\b", t):
        if valor is None:
            if re.search(r"\b(cargue|cargada|llena|complete)\b", t):
                valor = 100
            else:
                return "¿A qué porcentaje de batería te aviso?"
        return Condicion("bateria", f"la batería {'baje del' if menor else 'llegue al'} {valor:g} %", "bateria", valor, menor)
    dispositivo = "gpu" if re.search(r"\b(gpu|grafica|tarjeta grafica|nvidia)\b", t) else \
        "cpu" if re.search(r"\b(cpu|procesador|ordenador|pc|equipo)\b", t) else ""
    if dispositivo and (valor is not None or re.search(r"\b(enfrie|temperatura)\b", t)):
        uso = bool(re.search(r"%|por ciento|\buso\b|\bcarga\b|\bocupacion\b", t))
        if valor is None:
            valor = 50.0  # «cuando se enfríe la gpu»
            menor = True
        tipo = "uso" if uso else "temperatura"
        unidad = "%" if uso else "°C"
        que = ("el uso" if uso else "la temperatura") + (" de la GPU" if dispositivo == "gpu" else " del procesador")
        return Condicion(tipo, f"{que} {'baje de' if menor else 'pase de'} {valor:g} {unidad}", dispositivo, valor, menor)
    if re.search(r"\bdescargas?\b", t):
        return Condicion("descarga", "termine la descarga")
    m = re.search(r"\b(termine|acabe|finalice|se cierre|cierre|se complete|pare|muera)\b( de)?( la| el| las| los)? (?P<x>.+)", t)
    if m:
        objetivo = re.sub(r"^(proceso|programa|app|aplicacion|tarea) (de )?", "", m.group("x")).strip()
        for grupo in GRUPOS:
            if objetivo.startswith(grupo[:6]):
                nombre = {"compilacion": "compilación", "actualizacion": "actualización"}.get(grupo, grupo)
                return Condicion("proceso", f"termine la {nombre}", grupo)
        return Condicion("proceso", f"se cierre {objetivo}", objetivo)
    return ("No sé vigilar eso. Puedo avisarte cuando termine una descarga, una compilación o un programa, cuando la GPU "
            "o el procesador bajen o suban de una temperatura o un uso, con la batería o cuando vuelva internet.")


class VigilantePC:
    def __init__(self, asistente, intervalo: float = 5.0):
        self.asistente = asistente
        self.intervalo = intervalo
        self.activas: list[Condicion] = []
        self._cerrojo = threading.Lock()
        self._hilo: threading.Thread | None = None

    def anadir(self, vig: Condicion) -> str | None:
        """Prepara y guarda la vigilancia. Devuelve un mensaje de error si no se puede vigilar."""
        error = self._preparar(vig)
        if error:
            return error
        with self._cerrojo:
            self.activas.append(vig)
        if self._hilo is None or not self._hilo.is_alive():
            self._hilo = threading.Thread(target=self._bucle, name="vigilancias", daemon=True)
            self._hilo.start()
        return None

    def cancelar(self, texto: str = "") -> int:
        """Cancela las que mencionan ``texto`` (todas si está vacío). Devuelve cuántas."""
        palabras = [p for p in normalizar(texto).split() if len(p) > 2 and p not in {"las", "los", "del", "que"}]
        with self._cerrojo:
            antes = len(self.activas)
            self.activas = [v for v in self.activas
                            if palabras and not any(p[:5] in normalizar(v.descripcion + " " + v.objetivo) for p in palabras)]
            return antes - len(self.activas)

    def _preparar(self, vig: Condicion) -> str | None:
        if vig.tipo == "proceso":
            pids = procesos(GRUPOS.get(vig.objetivo, [vig.objetivo]))
            if not pids:
                return f"Ahora mismo no veo nada de «{vig.objetivo}» en marcha."
            vig.estado["pids"] = pids
        elif vig.tipo == "descarga":
            carpeta = carpeta_descargas()
            vig.estado.update(carpeta=str(carpeta), temporales=self._temporales(carpeta), vistos=0)
        elif vig.tipo in {"temperatura", "uso", "bateria"}:
            actual = medir(vig)
            if actual is None:
                return {"bateria": "No encuentro la batería de este equipo.",
                        "gpu": "No puedo leer la GPU (necesito nvidia-smi)."}.get(
                    vig.tipo if vig.tipo == "bateria" else vig.objetivo, "No puedo leer ese sensor en este equipo.")
            if (actual <= vig.umbral) if vig.menor else (actual >= vig.umbral):
                unidad = "%" if vig.tipo != "temperatura" else " °C"
                return f"Ya se cumple: ahora está en {actual:g}{unidad}."
        elif vig.tipo == "internet":
            if hay_internet() == (vig.objetivo == "vuelva"):
                return "Ya tienes internet." if vig.objetivo == "vuelva" else "Ahora mismo no tienes internet."
        return None

    @staticmethod
    def _temporales(carpeta: Path) -> list[str]:
        try:
            return sorted(p.name for p in carpeta.iterdir() if p.name.lower().endswith(TEMPORALES))
        except OSError:
            return []

    def _cumplida(self, vig: Condicion) -> str | None:
        """Texto del aviso si ya se cumple; None si aún no."""
        if vig.tipo == "proceso":
            import psutil

            vivos = [p for p in vig.estado["pids"] if psutil.pid_exists(p)]
            if not vivos:
                return f"Ya ha terminado: {vig.descripcion.replace('termine ', '').replace('se cierre ', '')}."
            vig.estado["pids"] = vivos
        elif vig.tipo == "descarga":
            carpeta = Path(vig.estado["carpeta"])
            temporales = self._temporales(carpeta)
            if temporales:
                vig.estado["temporales"], vig.estado["vistos"] = temporales, 0
                return None
            nuevos = []
            try:
                nuevos = sorted((p for p in carpeta.iterdir() if p.is_file() and p.stat().st_mtime > vig.creada - 60),
                                key=lambda p: p.stat().st_mtime, reverse=True)
            except OSError:
                pass
            if vig.estado["temporales"] or nuevos:
                vig.estado["vistos"] += 1
                if vig.estado["vistos"] >= 2:  # dos comprobaciones seguidas sin temporales
                    return f"Ha terminado la descarga{': ' + nuevos[0].name if nuevos else ''}."
        elif vig.tipo in {"temperatura", "uso", "bateria"}:
            actual = medir(vig)
            if actual is not None and ((actual <= vig.umbral) if vig.menor else (actual >= vig.umbral)):
                unidad = " °C" if vig.tipo == "temperatura" else " %"
                return f"Aviso: {vig.descripcion.replace('baje', 'ha bajado').replace('pase', 'ha pasado').replace('llegue', 'ha llegado')} (ahora {actual:g}{unidad})."
        elif vig.tipo == "internet":
            if hay_internet() == (vig.objetivo == "vuelva"):
                return "Ha vuelto internet." if vig.objetivo == "vuelva" else "Se ha caído internet."
        return None

    def comprobar(self) -> None:
        for vig in list(self.activas):
            try:
                aviso = self._cumplida(vig)
            except Exception:
                logging.exception("Condicion %s", vig.descripcion)
                continue
            if aviso:
                with self._cerrojo:
                    if vig in self.activas:
                        self.activas.remove(vig)
                self.asistente.notificar(aviso, "Jarvis te avisa")

    def _bucle(self) -> None:
        while self.activas and not self.asistente.salir.is_set():
            self.comprobar()
            self.asistente.salir.wait(self.intervalo)
