"""
Automejora: Jarvis se programa a sí mismo.

1. Propuestas sin IA, a partir de su propio historial (lo que acabó en la IA muchas veces, lo que falló).
2. Una petición («quiero que aprendas a…») se programa en una copia aparte (git worktree + rama) con un agente
   de programación en modo no interactivo (Claude Code por defecto), con permisos limitados a ese código.
3. Jarvis pasa él mismo las pruebas; si fallan, no se aplica nada.
4. Solo con «aplica la mejora» se integra, se sube (opcional), se instalan dependencias y se reinicia.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

from ..settings import BASE_DIR

PROMPT = """Eres el programador de Jarvis, un asistente de escritorio en Python (Linux/Windows) que está en este repositorio.
El usuario le ha pedido a Jarvis esta mejora: «{peticion}»

Reglas:
- Lee primero el README y el código relacionado (jarvis/core/comandos.py explica el registro @comando; las órdenes
  están en jarvis/skills/, la plataforma en jarvis/plataforma/). Sigue el estilo y los nombres en español del proyecto.
- Filosofía de ahorrar tokens: resuelve con reglas y patrones sin IA siempre que se pueda; si hace falta IA, el
  modelo local primero y solo el contexto mínimo.
- Cambios pequeños y concretos. Nada de secretos ni de tocar .env o data/. Si necesitas una librería nueva,
  añádela a requirements.txt y consulta su documentación oficial o su repositorio.
- Añade pruebas en tests/ y deja pasando todas: {python} -m pytest -q
- No hagas commits: de eso me encargo yo.
- Al terminar, responde SOLO con 2-3 frases en español para el usuario: qué has hecho y cómo se usa.
"""

HERRAMIENTAS = ["Read", "Edit", "Write", "Glob", "Grep", "WebFetch", "WebSearch", "Bash(git diff:*)", "Bash(git status:*)",
                "Bash(ruff:*)"]


class Automejora:
    def __init__(self, asistente, raiz: Path = BASE_DIR):
        self.a = asistente
        self.raiz = Path(raiz)
        self.estado = "libre"  # libre | trabajando | lista | fallida
        self.peticion = ""
        self.rama = ""
        self.carpeta: Path | None = None
        self.resumen = ""
        self.propuestas_hechas: list[str] = []
        self._cerrojo = threading.Lock()

    # ── utilidades ────────────────────────────────────────────────
    def _git(self, *args: str, cwd: Path | None = None, timeout: float = 120) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(cwd or self.raiz), *args], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL)

    def _avisar(self, texto: str) -> None:
        self.a.notificar(texto, "Mejora de Jarvis")

    def _agente(self) -> list[str] | None:
        orden = self.a.aj.get("automejora.comando", ["claude"])
        orden = orden.split() if isinstance(orden, str) else list(orden)
        return orden if orden and (shutil.which(orden[0]) or Path(orden[0]).exists()) else None

    # ── propuestas sin IA ─────────────────────────────────────────
    def propuestas(self, n: int = 5) -> list[str]:
        from .comandos import normalizar

        try:
            filas = self.a.memoria.historial(30)
        except Exception:
            filas = []
        a_la_ia = Counter(normalizar(f["texto"]) for f in filas if f["via"] == "ia" and f["comando"] == "chat_ia")
        fallos = Counter((f["comando"], normalizar(f["texto"])) for f in filas if not f["ok"] and f["via"] in {"regla", "atajo"})
        ideas = [f"Que «{t}» funcione con una orden directa, sin pasar por la IA (lo has pedido {c} veces)"
                 for t, c in a_la_ia.most_common() if c >= 2 and len(t.split()) <= 12]
        ideas += [f"Arreglar la orden {cmd}: «{t}» ha fallado {c} veces" for (cmd, t), c in fallos.most_common() if c >= 2]
        self.propuestas_hechas = ideas[:n]
        return self.propuestas_hechas

    # ── programar ─────────────────────────────────────────────────
    def empezar(self, peticion: str, en_segundo_plano: bool = True) -> str:
        if not (self.raiz / ".git").exists():
            return "No puedo programarme: esta copia de Jarvis no está instalada con git."
        if self._agente() is None:
            return ("Para programarme necesito Claude Code instalado y con la sesión iniciada en este PC "
                    "(o otro agente en automejora.comando).")
        with self._cerrojo:
            if self.estado == "trabajando":
                return f"Ya estoy programando «{self.peticion}». Te aviso al terminar."
            if self.estado == "lista":
                return f"Tengo pendiente de aplicar «{self.peticion}». Di «aplica la mejora» o «descarta la mejora» antes."
            self.estado, self.peticion, self.resumen = "trabajando", peticion.strip(), ""
        if en_segundo_plano:
            threading.Thread(target=self._trabajo, name="automejora", daemon=True).start()
            return (f"Me pongo a programar «{self.peticion}» en una copia aparte. Puede tardar unos minutos; "
                    "te aviso cuando esté probado.")
        self._trabajo()
        return self.resumen

    def _trabajo(self) -> None:
        try:
            self._programar()
        except Exception as error:
            logging.exception("Automejora")
            self._fallo(f"No he podido programar la mejora: {error}")

    def _fallo(self, texto: str) -> None:
        self.estado, self.resumen = "fallida", texto
        self._limpiar()
        self._avisar(texto)

    def _asegurar_pytest(self) -> None:
        """Las pruebas son la red de seguridad: si falta pytest (requirements-dev.txt), lo instala."""
        ver = subprocess.run([sys.executable, "-m", "pytest", "--version"], capture_output=True, text=True, timeout=60)
        if ver.returncode == 0:
            return
        dev = self.raiz / "requirements-dev.txt"
        orden = ["-r", str(dev)] if dev.exists() else ["pytest"]
        logging.info("Automejora: instalando las herramientas de pruebas")
        p = subprocess.run([sys.executable, "-m", "pip", "install", "-q", *orden], capture_output=True, text=True, timeout=600)
        if p.returncode != 0:
            raise RuntimeError(f"no puedo instalar pytest para probar la mejora. Instálalo con: {sys.executable} -m pip install pytest")

    def _programar(self) -> None:
        self._asegurar_pytest()
        marca = time.strftime("%Y%m%d-%H%M%S")
        self.rama = f"jarvis/mejora-{marca}"
        self.carpeta = Path(self.a.aj.ruta("datos")) / "automejora" / marca
        self.carpeta.parent.mkdir(parents=True, exist_ok=True)
        r = self._git("worktree", "add", "-q", "-b", self.rama, str(self.carpeta), "HEAD")
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or "git worktree")

        python = sys.executable
        orden = self._agente() + ["-p", PROMPT.format(peticion=self.peticion, python=python),
                                  "--permission-mode", "acceptEdits", "--output-format", "json",
                                  "--max-turns", str(int(self.a.aj.get("automejora.max_turnos", 60))),
                                  "--allowedTools", ",".join(HERRAMIENTAS + [f"Bash({python} -m pytest:*)"])]
        logging.info("Automejora: programando «%s» en %s", self.peticion, self.carpeta)
        p = subprocess.run(orden, cwd=self.carpeta, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           timeout=float(self.a.aj.get("automejora.minutos", 30)) * 60)
        resumen = p.stdout.strip()
        try:
            datos = json.loads(resumen)
            resumen = datos.get("result") or ""
            if datos.get("is_error"):
                raise RuntimeError(resumen or "el agente terminó con error")
        except ValueError:
            resumen = resumen[-600:]
        if p.returncode != 0 and not resumen:
            raise RuntimeError((p.stderr or "el agente de programación falló").strip()[-300:])

        self._git("add", "-A", cwd=self.carpeta)
        cambios = self._git("diff", "--cached", "--numstat", cwd=self.carpeta).stdout.split("\n")
        archivos = [c.split("\t") for c in cambios if c.strip()]
        if not archivos:
            self._fallo("He mirado cómo hacerlo, pero no he cambiado nada. " + resumen)
            return
        prohibidos = [a[2] for a in archivos if a[2].startswith(("data/", ".env")) or a[2].endswith(".env")]
        if prohibidos:
            self._fallo(f"Descarto la mejora: tocaba archivos que no debe ({', '.join(prohibidos)}).")
            return

        pruebas = subprocess.run([python, "-m", "pytest", "-q", "-x"], cwd=self.carpeta, capture_output=True, text=True,
                                 timeout=900, stdin=subprocess.DEVNULL)
        if pruebas.returncode != 0:
            ultima = (pruebas.stdout or pruebas.stderr).strip().splitlines()[-1:] or [""]
            self._fallo(f"He programado «{self.peticion}», pero las pruebas fallan ({ultima[0]}). No aplico nada.")
            return

        self._git("-c", "user.name=Jarvis", "-c", "user.email=jarvis@localhost", "commit", "-q", "-m",
                  f"Automejora: {self.peticion}\n\n{resumen}".strip(), cwd=self.carpeta)
        mas = sum(int(a[0]) for a in archivos if a[0].isdigit())
        menos = sum(int(a[1]) for a in archivos if a[1].isdigit())
        self.estado = "lista"
        self.resumen = (f"Mejora lista: «{self.peticion}». {resumen} "
                        f"Cambia {len(archivos)} archivo{'s' if len(archivos) != 1 else ''} (+{mas} −{menos}) y las pruebas pasan. "
                        "Di «aplica la mejora» para instalarla y reiniciarme, o «descarta la mejora».")
        self._avisar(self.resumen)

    # ── aplicar o descartar ──────────────────────────────────────
    def aplicar(self, reiniciar_en: float = 4) -> str:
        if self.estado != "lista":
            return {"trabajando": "Aún la estoy programando.", "fallida": self.resumen}.get(self.estado,
                                                                                         "No tengo ninguna mejora pendiente.")
        if self._git("status", "--porcelain", "--untracked-files=no").stdout.strip():
            return "Hay cambios sin guardar en mi carpeta: no aplico la mejora para no pisarlos."
        antes = self._git("rev-parse", "HEAD").stdout.strip()
        r = self._git("merge", "--ff-only", "-q", self.rama)
        if r.returncode != 0:
            r = self._git("-c", "user.name=Jarvis", "-c", "user.email=jarvis@localhost", "merge", "--no-edit", "-q", self.rama)
            if r.returncode != 0:
                self._git("merge", "--abort")
                return "No he podido integrar la mejora con la versión actual. La dejo sin aplicar."
        cambiados = self._git("diff", "--name-only", antes, "HEAD").stdout.split()
        aviso = ""
        if "requirements.txt" in cambiados:
            p = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(self.raiz / "requirements.txt")],
                               capture_output=True, text=True, timeout=900)
            if p.returncode != 0:
                aviso += " No he podido instalar alguna dependencia nueva; revisa el registro."
        if self.a.aj.get("automejora.subir", True):
            subida = self._git("push", "-q", timeout=120)
            aviso += " Subida a GitHub." if subida.returncode == 0 else " Solo está en este PC: no he podido subirla a GitHub."
        peticion = self.peticion
        self._limpiar()
        self.estado = "libre"
        self.a.reiniciar = True
        threading.Timer(reiniciar_en, self.a.salir.set).start()
        return f"Aplicada «{peticion}».{aviso} Me reinicio."

    def descartar(self) -> str:
        if self.estado == "trabajando":
            return "Aún la estoy programando; descártala cuando termine."
        hubo = self.estado == "lista"
        self._limpiar()
        self.estado = "libre"
        return "Mejora descartada." if hubo else "No había ninguna mejora pendiente."

    def _limpiar(self) -> None:
        if self.carpeta and self.carpeta.exists():
            self._git("worktree", "remove", "--force", str(self.carpeta))
            shutil.rmtree(self.carpeta, ignore_errors=True)
            self._git("worktree", "prune")
        if self.rama:
            self._git("branch", "-D", self.rama)
        self.carpeta, self.rama = None, ""

    def texto_estado(self) -> str:
        return {"libre": "No estoy programando nada.", "trabajando": f"Sigo programando «{self.peticion}».",
                "lista": self.resumen, "fallida": self.resumen}[self.estado]


def servicio(asistente) -> Automejora:
    return asistente.servicios.setdefault("automejora", Automejora(asistente))

