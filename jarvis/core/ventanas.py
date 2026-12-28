"""
Colocar ventanas por voz: «Firefox a la izquierda y VS Code a la derecha», y
disposiciones con nombre: «guarda la disposición trabajo» / «pon la disposición
trabajo». Linux con wmctrl (X11), Windows nativo. Sin IA.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .comandos import normalizar

# (x, y, ancho, alto) como fracción del escritorio
POSICIONES = {
    "izquierda": (0, 0, .5, 1), "derecha": (.5, 0, .5, 1), "arriba": (0, 0, 1, .5), "abajo": (0, .5, 1, .5),
    "arriba izquierda": (0, 0, .5, .5), "arriba derecha": (.5, 0, .5, .5),
    "abajo izquierda": (0, .5, .5, .5), "abajo derecha": (.5, .5, .5, .5),
    "centro": (.15, .1, .7, .8), "completa": (0, 0, 1, 1),
    "tercio izquierdo": (0, 0, 1 / 3, 1), "tercio central": (1 / 3, 0, 1 / 3, 1), "tercio derecho": (2 / 3, 0, 1 / 3, 1),
}
ALIAS = {"vs code": "code", "visual studio code": "code", "vscode": "code", "el navegador": "firefox", "navegador": "firefox",
         "chrome": "chrom", "google chrome": "chrom", "la terminal": "terminal", "el terminal": "terminal",
         "explorador de archivos": "thunar", "archivos": "thunar", "spotify": "spotify", "telegram": "telegram"}
_POS = (r"(?P<pos>(arriba|abajo) (a la )?(izquierda|derecha)|izquierda|derecha|arriba|abajo|(en el )?centro|"
        r"(en )?pantalla completa|maximizad[ao]|tercio (izquierdo|central|derecho))")
_TROZO = re.compile(r"(pon |mueve |coloca |manda |lleva )?(?P<app>.+?) (a la |al |en la |en el |en |a )?(la )?(parte de )?" + _POS + r"$")


def posicion(texto: str) -> str | None:
    t = normalizar(texto).replace(" a la ", " ").replace("en el ", "").replace("en ", "")
    if "maximizad" in t or "pantalla completa" in t:
        return "completa"
    return next((p for p in sorted(POSICIONES, key=len, reverse=True) if t.endswith(p)), None)


def interpretar(frase: str) -> list[tuple[str, str]]:
    """«firefox a la izquierda y vs code a la derecha» → [("firefox", "izquierda"), ("vs code", "derecha")]."""
    pares = []
    for trozo in re.split(r",| y (?=\w+.* (izquierda|derecha|arriba|abajo|centro|completa|maximizad[ao]|tercio))", normalizar(frase)):
        if not trozo or trozo in {"izquierda", "derecha", "arriba", "abajo", "centro", "completa"}:
            continue
        m = _TROZO.fullmatch(trozo.strip())
        if m and posicion(m.group("pos")):
            pares.append((m.group("app").strip(), posicion(m.group("pos"))))
    return pares


def buscar(ventanas: list[dict], nombre: str) -> dict | None:
    n = normalizar(nombre)
    n = ALIAS.get(n, re.sub(r"^(el|la|los|las) ", "", n))
    for campo in ("clase", "titulo"):
        for v in ventanas:
            if n in normalizar(v[campo]) or (campo == "clase" and normalizar(v[campo]) in n and len(v[campo]) > 2):
                return v
    return None


class Ventanas:
    def __init__(self, plataforma, carpeta: Path):
        self.p = plataforma
        self.ruta = Path(carpeta) / "disposiciones.json"

    def _area(self):
        return self.p.area_trabajo() or (0, 0, 1920, 1080)

    def colocar(self, pares: list[tuple[str, str]]) -> tuple[list[str], list[str]]:
        """Devuelve (colocadas, no encontradas)."""
        ventanas = self.p.listar_ventanas()
        if ventanas is None:
            raise RuntimeError("Para colocar ventanas instala wmctrl: sudo apt install wmctrl")
        ax, ay, aw, ah = self._area()
        hechas, faltan = [], []
        for nombre, pos in pares:
            v = buscar(ventanas, nombre)
            if v is None:
                faltan.append(nombre)
                continue
            fx, fy, fw, fh = POSICIONES[pos]
            self.p.mover_ventana(v["id"], int(ax + fx * aw), int(ay + fy * ah), int(fw * aw), int(fh * ah))
            hechas.append(nombre)
        return hechas, faltan

    def _leer(self) -> dict:
        try:
            return json.loads(self.ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def guardar(self, nombre: str) -> int:
        ventanas = self.p.listar_ventanas()
        if ventanas is None:
            raise RuntimeError("Para guardar disposiciones instala wmctrl: sudo apt install wmctrl")
        todas = self._leer()
        todas[normalizar(nombre)] = [{k: v[k] for k in ("clase", "x", "y", "w", "h")} for v in ventanas if v["clase"]]
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(todas, ensure_ascii=False, indent=1), encoding="utf-8")
        return len(todas[normalizar(nombre)])

    def nombres(self) -> list[str]:
        return list(self._leer())

    def cargar(self, nombre: str) -> tuple[int, list[str]] | None:
        guardadas = self._leer().get(normalizar(nombre))
        if guardadas is None:
            return None
        ventanas = self.p.listar_ventanas() or []
        usadas, colocadas, faltan = set(), 0, []
        for g in guardadas:
            v = next((v for v in ventanas if v["clase"] == g["clase"] and v["id"] not in usadas), None)
            if v is None:
                faltan.append(g["clase"])
                continue
            usadas.add(v["id"])
            self.p.mover_ventana(v["id"], g["x"], g["y"], g["w"], g["h"])
            colocadas += 1
        return colocadas, sorted(set(faltan))
