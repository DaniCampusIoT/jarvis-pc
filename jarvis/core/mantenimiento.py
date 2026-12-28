"""
Mantenimiento del PC: copias de seguridad, limpieza, disco y actualizaciones.

* Copia de seguridad **incremental** de tus carpetas (``copias.carpetas``) a
  ``copias.destino``: un disco externo, una carpeta sincronizada (Google
  Drive, OneDrive, Dropbox...) o un remoto de rclone (``rclone:remoto:ruta``).
  Solo copia lo nuevo o cambiado; lo que borraste se mueve a ``.borrados/``
  del destino y se guarda ``conservar_borrados_dias`` días, por si acaso.
* Limpieza de temporales, miniaturas, cachés y papelera, siempre con
  confirmación y diciendo antes cuánto se libera.
* Aviso de disco casi lleno, comprobación de actualizaciones pendientes e
  informe semanal.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

DIAS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
EXCLUIR = {".git", "node_modules", "__pycache__", ".venv", "venv", ".cache", ".Trash-1000", "$RECYCLE.BIN",
           "System Volume Information"}


def tamano(bytes_: float) -> str:
    for unidad in ("bytes", "KB", "MB", "GB", "TB"):
        if bytes_ < 1024 or unidad == "TB":
            return f"{bytes_:.0f} {unidad}" if unidad == "bytes" else f"{bytes_:.1f} {unidad}".replace(".", ",")
        bytes_ /= 1024
    return ""


def _dias_validos(texto: str) -> set[int]:
    texto = (texto or "todos").lower()
    if texto in {"todos", "diario", "cada dia"}:
        return set(range(7))
    if "entre semana" in texto or "laborables" in texto:
        return set(range(5))
    if "fin de semana" in texto or "fines de semana" in texto:
        return {5, 6}
    return {i for i, d in enumerate(DIAS) if d in texto.replace("é", "e").replace("á", "a")} or set(range(7))


# ─────────────────────────────────────────────────────────────────
#  Copia incremental
# ─────────────────────────────────────────────────────────────────

def _excluido(ruta: Path, raiz: Path, extra: set[str]) -> bool:
    return any(p in EXCLUIR or p in extra for p in ruta.relative_to(raiz).parts)


def espejo(origen: Path, destino: Path, papelera: Path, excluir: set[str] = frozenset(),
           parar: threading.Event | None = None) -> dict:
    """Deja ``destino`` igual que ``origen``. Lo que sobra en destino va a ``papelera``. Devuelve cifras."""
    cifras = {"copiados": 0, "bytes": 0, "retirados": 0, "errores": 0}
    vistos: set[Path] = set()
    destino.mkdir(parents=True, exist_ok=True)
    for raiz, carpetas, archivos in os.walk(origen):
        raiz_p = Path(raiz)
        carpetas[:] = [c for c in carpetas if c not in EXCLUIR and c not in excluir and not (raiz_p / c).is_symlink()]
        for nombre in archivos:
            if parar is not None and parar.is_set():
                return cifras
            src = raiz_p / nombre
            if src.is_symlink() or nombre in excluir:
                continue
            rel = src.relative_to(origen)
            vistos.add(rel)
            dst = destino / rel
            try:
                info = src.stat()
                if dst.exists():
                    d = dst.stat()
                    if d.st_size == info.st_size and abs(d.st_mtime - info.st_mtime) < 2:
                        continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                cifras["copiados"] += 1
                cifras["bytes"] += info.st_size
            except OSError as error:
                logging.warning("Copia: %s: %s", src, error)
                cifras["errores"] += 1
    # lo que ya no está en el origen
    for raiz, _carpetas, archivos in os.walk(destino):
        for nombre in archivos:
            dst = Path(raiz) / nombre
            rel = dst.relative_to(destino)
            if rel in vistos or _excluido(dst, destino, set(excluir)):
                continue
            try:
                (papelera / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(papelera / rel))
                cifras["retirados"] += 1
            except OSError as error:
                logging.warning("Copia: no pude retirar %s: %s", dst, error)
    for raiz, carpetas, archivos in os.walk(destino, topdown=False):  # carpetas vacías
        if not carpetas and not archivos and Path(raiz) != destino:
            try:
                Path(raiz).rmdir()
            except OSError:
                pass
    return cifras


def _purgar_borrados(carpeta: Path, dias: int) -> None:
    if not carpeta.is_dir():
        return
    limite = datetime.now() - timedelta(days=dias)
    for sub in carpeta.iterdir():
        try:
            if sub.is_dir() and datetime.strptime(sub.name[:10], "%Y-%m-%d") < limite:
                shutil.rmtree(sub, ignore_errors=True)
        except ValueError:
            continue


# ─────────────────────────────────────────────────────────────────
#  Limpieza
# ─────────────────────────────────────────────────────────────────

def _peso(ruta: Path) -> int:
    if ruta.is_file() or ruta.is_symlink():
        try:
            return ruta.lstat().st_size
        except OSError:
            return 0
    total = 0
    for raiz, _c, archivos in os.walk(ruta):
        for a in archivos:
            try:
                total += (Path(raiz) / a).lstat().st_size
            except OSError:
                pass
    return total


def candidatos_limpieza(dias_temporales: int = 7) -> list[dict]:
    """[{nombre, rutas, bytes}] de lo que se puede borrar sin perder nada tuyo."""
    casa = Path.home()
    salida = []
    limite = time.time() - dias_temporales * 86400
    temporales = []
    try:
        uid = os.getuid() if hasattr(os, "getuid") else None
        for p in Path(tempfile.gettempdir()).iterdir():
            try:
                info = p.lstat()
                if info.st_mtime < limite and (uid is None or info.st_uid == uid) and not p.name.startswith(("jarvis", "ssh-", "systemd")):
                    temporales.append(p)
            except OSError:
                continue
    except OSError:
        pass
    salida.append({"nombre": f"archivos temporales de más de {dias_temporales} días", "rutas": temporales})
    if sys.platform.startswith("linux"):
        salida.append({"nombre": "miniaturas de imágenes", "rutas": [casa / ".cache" / "thumbnails"]})
        salida.append({"nombre": "caché de pip", "rutas": [casa / ".cache" / "pip"]})
        papelera = casa / ".local" / "share" / "Trash"
        salida.append({"nombre": "papelera", "rutas": [papelera / "files", papelera / "info"]})
    elif sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA", casa / "AppData" / "Local"))
        salida.append({"nombre": "caché de pip", "rutas": [local / "pip" / "Cache"]})
        salida.append({"nombre": "papelera", "rutas": [], "papelera_windows": True})
    for c in salida:
        c["rutas"] = [r for r in c["rutas"] if r.exists()]
        c["bytes"] = sum(_peso(r) for r in c["rutas"])
    return [c for c in salida if c["bytes"] or c.get("papelera_windows")]


def limpiar(candidatos: list[dict]) -> int:
    liberado = 0
    for c in candidatos:
        if c.get("papelera_windows"):
            try:
                import ctypes

                ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7)  # sin confirmación, progreso ni sonido
            except Exception as error:
                logging.warning("Papelera de Windows: %s", error)
        for r in c["rutas"]:
            try:
                if r.is_dir() and not r.is_symlink():
                    # se vacía la carpeta, pero se deja (miniaturas, papelera...)
                    for hijo in r.iterdir():
                        peso = _peso(hijo)
                        shutil.rmtree(hijo) if hijo.is_dir() and not hijo.is_symlink() else hijo.unlink()
                        liberado += peso
                else:
                    peso = _peso(r)
                    r.unlink()
                    liberado += peso
            except OSError as error:
                logging.debug("Limpieza: %s: %s", r, error)
    return liberado


# ─────────────────────────────────────────────────────────────────
#  Actualizaciones
# ─────────────────────────────────────────────────────────────────

def _ejecutar(cmd: list[str], espera: float = 90) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=espera,
                           env={**os.environ, "LC_ALL": "C"} if sys.platform != "win32" else None)
        return r.stdout
    except (OSError, subprocess.TimeoutExpired) as error:
        logging.debug("%s: %s", cmd[0], error)
        return None


def actualizaciones() -> dict[str, list[str]]:
    """{gestor: [paquetes con actualización]} sin instalar nada ni pedir contraseña."""
    salida: dict[str, list[str]] = {}
    if sys.platform == "win32":
        texto = _ejecutar(["winget", "upgrade", "--accept-source-agreements"], 120)
        if texto is not None:
            lineas = [ln for ln in texto.splitlines() if ln.strip()]
            try:
                inicio = next(i for i, ln in enumerate(lineas) if set(ln.strip()) == {"-"}) + 1
            except StopIteration:
                inicio = len(lineas)
            salida["winget"] = [ln.split("  ")[0].strip() for ln in lineas[inicio:]
                                if not ln[:1].isdigit() and "upgrade" not in ln.lower()]
        return salida
    texto = _ejecutar(["apt", "list", "--upgradable"])
    if texto is not None:
        salida["apt"] = [ln.split("/")[0] for ln in texto.splitlines() if "/" in ln and "[upgradable" in ln]
    texto = _ejecutar(["flatpak", "remote-ls", "--updates", "--columns=application"])
    if texto is not None:
        salida["flatpak"] = [ln.strip() for ln in texto.splitlines() if ln.strip() and ln.strip() != "Application ID"]
    texto = _ejecutar(["snap", "refresh", "--list"])
    if texto is not None:
        salida["snap"] = [ln.split()[0] for ln in texto.splitlines()[1:] if ln.strip() and not ln.startswith("All snaps")]
    return salida


def pasos_actualizar(pendientes: dict[str, list[str]]) -> list[tuple[str, list[str]]]:
    """Órdenes para instalar lo pendiente. Las de administrador las autoriza el sistema con su propia ventana
    de contraseña (polkit): Jarvis nunca ve ni guarda la contraseña."""
    pasos: list[tuple[str, list[str]]] = []
    if sys.platform == "win32":
        if shutil.which("winget"):
            pasos.append(("winget", ["winget", "upgrade", "--all", "--silent", "--accept-package-agreements",
                                     "--accept-source-agreements"]))
        return pasos
    if pendientes.get("apt"):
        if shutil.which("pkcon"):  # PackageKit, lo mismo que usa el centro de software
            pasos.append(("apt", ["pkcon", "update", "-y"]))
        elif shutil.which("pkexec"):
            pasos.append(("apt", ["pkexec", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-y",
                                  "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold", "upgrade"]))
    if pendientes.get("snap") and shutil.which("snap"):
        pasos.append(("snap", ["snap", "refresh"]))
    if pendientes.get("flatpak") and shutil.which("flatpak"):
        pasos.append(("flatpak", ["flatpak", "update", "-y", "--noninteractive"]))
    return pasos


def _resultado_paso(gestor: str, codigo: int, salida: str) -> str:
    if codigo == 0 or (gestor == "apt" and codigo == 5):  # pkcon 5 = no había nada que hacer
        return "ok"
    if codigo in (126, 127) or "not authorized" in salida.lower() or "dismissed" in salida.lower():
        return "cancelado: no se autorizó con la contraseña"
    ultima = next((ln.strip() for ln in reversed(salida.splitlines()) if ln.strip()), "")
    return f"error ({codigo}): {ultima[:160]}" if ultima else f"error ({codigo})"


# ─────────────────────────────────────────────────────────────────
#  Servicio
# ─────────────────────────────────────────────────────────────────

class Mantenimiento:
    def __init__(self, asistente):
        self.asistente = asistente
        self.aj = asistente.aj
        self.ruta = Path(self.aj.ruta("datos")) / "mantenimiento.json"
        self.estado: dict = self._cargar()
        self._copiando = threading.Lock()
        self.copia_en_curso = False
        self._actualizando = threading.Lock()
        self.actualizando: dict | None = None  # {"inicio", "paso"} mientras instala
        self._parar = threading.Event()

    def _cargar(self) -> dict:
        try:
            return json.loads(self.ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _guardar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(self.estado, ensure_ascii=False, indent=1), encoding="utf-8")

    # ── copias ────────────────────────────────────────────────────
    def carpetas_copia(self) -> list[tuple[str, Path]]:
        salida = []
        for nombre in self.aj.get("copias.carpetas", ["documentos", "escritorio", "imagenes"]) or []:
            ruta = Path(nombre).expanduser() if ("/" in nombre or "\\" in nombre) else self.asistente.plataforma.carpeta(nombre)
            if ruta and ruta.is_dir():
                salida.append((ruta.name, ruta))
        return salida

    def comprobar_destino(self) -> str | None:
        """Mensaje de error, o None si se puede copiar."""
        destino = str(self.aj.get("copias.destino", "") or "").strip()
        if not destino:
            return ("No hay destino para las copias. Pon en config.yaml, en copias.destino, la carpeta de tu disco "
                    "externo o de Google Drive, o un remoto de rclone.")
        if destino.startswith("rclone:"):
            return None if shutil.which("rclone") else "Para copiar a la nube con rclone instálalo y configura el remoto (rclone config)."
        ruta = Path(destino).expanduser()
        if not ruta.exists() and not ruta.parent.exists():
            return f"No encuentro {ruta}. ¿Está conectado el disco?"
        for _, origen in self.carpetas_copia():
            if ruta.resolve().is_relative_to(origen.resolve()) or origen.resolve().is_relative_to(ruta.resolve()):
                return f"El destino de la copia no puede estar dentro de {origen} (ni al revés)."
        return None

    def copiar(self, avisar: bool = True) -> dict:
        """Hace la copia (bloquea). Usa ``lanzar_copia`` para hacerla en segundo plano."""
        if not self._copiando.acquire(blocking=False):
            return {"error": "Ya hay una copia en marcha."}
        self.copia_en_curso = True
        inicio = time.monotonic()
        resultado: dict = {"fecha": datetime.now().isoformat(timespec="seconds")}
        try:
            error = self.comprobar_destino()
            if error:
                resultado["error"] = error
                return resultado
            destino = str(self.aj.get("copias.destino")).strip()
            excluir = set(self.aj.get("copias.excluir", []) or [])
            marca = datetime.now().strftime("%Y-%m-%d_%H%M")
            totales = {"copiados": 0, "bytes": 0, "retirados": 0, "errores": 0}
            for nombre, origen in self.carpetas_copia():
                if destino.startswith("rclone:"):
                    remoto = destino[len("rclone:"):].rstrip("/")
                    r = subprocess.run(["rclone", "sync", str(origen), f"{remoto}/{nombre}", "--backup-dir",
                                        f"{remoto}/.borrados/{marca}/{nombre}", "--stats-one-line", "-v"]
                                       + [a for e in excluir for a in ("--exclude", e)],
                                       capture_output=True, text=True, timeout=6 * 3600)
                    if r.returncode != 0:
                        totales["errores"] += 1
                        logging.warning("rclone: %s", r.stderr[-500:])
                    continue
                base = Path(destino).expanduser()
                cifras = espejo(origen, base / nombre, base / ".borrados" / marca / nombre, excluir, self._parar)
                for k in totales:
                    totales[k] += cifras[k]
            if not destino.startswith("rclone:"):
                _purgar_borrados(Path(destino).expanduser() / ".borrados", int(self.aj.get("copias.conservar_borrados_dias", 30)))
            resultado.update(totales, destino=destino, segundos=round(time.monotonic() - inicio))
            return resultado
        except Exception as error:
            logging.exception("Copia de seguridad")
            resultado["error"] = f"La copia ha fallado: {error}"
            return resultado
        finally:
            self.estado["ultima_copia"] = resultado
            self._guardar()
            self.copia_en_curso = False
            self._copiando.release()
            if avisar:
                self.asistente.notificar(self.texto_copia(resultado), titulo="Copia de seguridad")

    def lanzar_copia(self) -> bool:
        if self.copia_en_curso:
            return False
        threading.Thread(target=self.copiar, name="copia", daemon=True).start()
        return True

    @staticmethod
    def texto_copia(r: dict | None) -> str:
        if not r:
            return "Todavía no he hecho ninguna copia de seguridad."
        cuando = datetime.fromisoformat(r["fecha"]).strftime("%d/%m a las %H:%M")
        if r.get("error"):
            return f"La última copia ({cuando}) no se pudo hacer: {r['error']}"
        texto = f"Copia de seguridad del {cuando} terminada: {r.get('copiados', 0)} archivos nuevos o cambiados"
        if r.get("bytes"):
            texto += f" ({tamano(r['bytes'])})"
        if r.get("retirados"):
            texto += f", {r['retirados']} borrados guardados aparte"
        if r.get("errores"):
            texto += f", y {r['errores']} con error (mira logs/jarvis.log)"
        return texto + "."

    # ── disco, actualizaciones e informe ──────────────────────────
    def discos_llenos(self) -> list[tuple[str, float, int]]:
        import psutil

        umbral = float(self.aj.get("mantenimiento.aviso_disco_pct", 90))
        salida, vistos = [], set()
        for d in psutil.disk_partitions(all=False):
            if d.fstype in {"squashfs", "tmpfs", "overlay"} or "/snap/" in d.mountpoint or d.device in vistos:
                continue
            vistos.add(d.device)
            try:
                uso = psutil.disk_usage(d.mountpoint)
            except OSError:
                continue
            if uso.percent >= umbral:
                salida.append((d.mountpoint, uso.percent, uso.free))
        return salida

    def revisar_disco(self) -> None:
        hoy = datetime.now().date().isoformat()
        avisados = self.estado.setdefault("aviso_disco", {})
        for punto, pct, libre in self.discos_llenos():
            if avisados.get(punto) == hoy:
                continue
            avisados[punto] = hoy
            self._guardar()
            self.asistente.notificar(f"El disco {punto} está al {pct:.0f} por ciento; quedan {tamano(libre)}. "
                                     "Di «libera espacio» y te digo qué puedo limpiar.", titulo="Disco casi lleno")

    def comprobar_actualizaciones(self) -> dict[str, list[str]]:
        pendientes = actualizaciones()
        self.estado["actualizaciones"] = {"fecha": datetime.now().isoformat(timespec="seconds"),
                                          "pendientes": {k: v[:200] for k, v in pendientes.items()}}
        self._guardar()
        return pendientes

    def lanzar_actualizacion(self, al_terminar=None) -> tuple[bool, str]:
        """Instala en segundo plano lo pendiente. (lanzada, mensaje)."""
        if not self._actualizando.acquire(blocking=False):
            return False, "Ya estoy instalando actualizaciones."
        pendientes = (self.estado.get("actualizaciones") or {}).get("pendientes") or self.comprobar_actualizaciones()
        pasos = pasos_actualizar(pendientes)
        if not pasos:
            self._actualizando.release()
            if pendientes.get("apt"):
                return False, "No encuentro cómo pedir permiso de administrador aquí: abre una terminal y escribe sudo apt upgrade."
            return False, "No hay nada que pueda actualizar."
        self.actualizando = {"inicio": datetime.now().isoformat(timespec="seconds"), "paso": pasos[0][0]}

        def tarea():
            resultados: dict[str, str] = {}
            try:
                for gestor, cmd in pasos:
                    self.actualizando["paso"] = gestor
                    logging.info("Actualizando %s: %s", gestor, " ".join(cmd))
                    try:
                        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3 * 3600)
                        resultados[gestor] = _resultado_paso(gestor, r.returncode, (r.stdout or "") + (r.stderr or ""))
                    except (OSError, subprocess.TimeoutExpired) as error:
                        resultados[gestor] = f"error: {error}"
                    logging.info("Actualización %s: %s", gestor, resultados[gestor])
                quedan = sum(len(v) for v in self.comprobar_actualizaciones().values())
                self.estado["ultima_actualizacion"] = {"fecha": datetime.now().isoformat(timespec="seconds"),
                                                       "resultados": resultados, "quedan": quedan}
                self._guardar()
                bien = [g for g, r in resultados.items() if r == "ok"]
                mal = {g: r for g, r in resultados.items() if r != "ok"}
                texto = ("Actualizaciones instaladas" + (f" ({', '.join(bien)})" if bien else "") + "." if not mal else
                         "Actualizaciones: " + "; ".join([f"{g} bien" for g in bien] + [f"{g} {r}" for g, r in mal.items()]) + ".")
                if quedan:
                    texto += f" Quedan {quedan} pendientes (Ubuntu suelta algunas poco a poco o necesitan reiniciar)."
                (al_terminar or self.asistente.notificar)(texto)
            finally:
                self.actualizando = None
                self._actualizando.release()

        threading.Thread(target=tarea, name="actualizar", daemon=True).start()
        nombres = ", ".join(g for g, _ in pasos)
        aviso = " Si el sistema te pide la contraseña en una ventana, es para eso." if any(g in {"apt", "snap"} for g, _ in pasos) else ""
        return True, f"Instalando actualizaciones ({nombres}) en segundo plano. Te aviso al terminar.{aviso}"

    def informe(self) -> str:
        partes = []
        llenos = self.discos_llenos()
        if llenos:
            partes.append("Discos casi llenos: " + "; ".join(f"{p} al {pct:.0f} %" for p, pct, _ in llenos) + ".")
        else:
            partes.append("Los discos van bien de espacio.")
        partes.append(self.texto_copia(self.estado.get("ultima_copia")))
        pendientes = self.comprobar_actualizaciones()
        n = sum(len(v) for v in pendientes.values())
        if n:
            partes.append(f"Hay {n} actualizaciones pendientes (" + ", ".join(f"{len(v)} de {k}" for k, v in pendientes.items() if v) + ").")
        elif pendientes:
            partes.append("Todo está actualizado.")
        limpiable = sum(c["bytes"] for c in candidatos_limpieza())
        if limpiable > 200 * 1024 * 1024:
            partes.append(f"Puedo liberar unos {tamano(limpiable)} con «limpia el PC».")
        return " ".join(partes)

    # ── bucle ─────────────────────────────────────────────────────
    def iniciar(self) -> None:
        threading.Thread(target=self._bucle, name="mantenimiento", daemon=True).start()

    def detener(self) -> None:
        self._parar.set()

    def _bucle(self) -> None:
        if self._parar.wait(90):
            return
        ultima_revision_disco = 0.0
        while not self._parar.is_set():
            try:
                self.tick(datetime.now())
                if time.monotonic() - ultima_revision_disco > 1800:
                    ultima_revision_disco = time.monotonic()
                    self.revisar_disco()
            except Exception:
                logging.exception("Mantenimiento")
            self._parar.wait(60)

    def _toca(self, ahora: datetime, hora: str, dias: set[int], clave: str, cada_dias: int = 1) -> bool:
        if not hora or ahora.weekday() not in dias:
            return False
        try:
            hh, mm = map(int, hora.split(":"))
        except ValueError:
            return False
        if ahora < ahora.replace(hour=hh, minute=mm, second=0, microsecond=0):
            return False
        ultima = self.estado.get(clave, "")
        return not ultima or (ahora.date() - datetime.fromisoformat(ultima).date()).days >= cada_dias

    def tick(self, ahora: datetime) -> None:
        """Copia programada y informe semanal (si el PC estaba apagado a esa hora, se hacen al encenderlo)."""
        hora = str(self.aj.get("copias.hora", "") or "")
        if hora and self.aj.get("copias.destino") and self._toca(ahora, hora, _dias_validos(self.aj.get("copias.dias", "todos")), "copia_programada"):
            self.estado["copia_programada"] = ahora.isoformat(timespec="seconds")
            self._guardar()
            self.lanzar_copia()
        cfg = self.aj.get("mantenimiento.informe_semanal", {}) or {}
        if cfg.get("activado", True):
            dia = _dias_validos(cfg.get("dia", "lunes"))
            if self._toca(ahora, cfg.get("hora", "10:00"), dia, "ultimo_informe", cada_dias=6):
                self.estado["ultimo_informe"] = ahora.isoformat(timespec="seconds")
                self._guardar()
                threading.Thread(target=lambda: self.asistente.notificar(self.informe(), titulo="Informe semanal del PC"),
                                 daemon=True).start()
