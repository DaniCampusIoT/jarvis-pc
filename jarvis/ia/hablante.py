"""
Voces: verificar que eres tú (acciones sensibles) y reconocer quién habla.

Usa Resemblyzer (red neuronal ligera, offline) para sacar una "huella"
de 256 números de cada frase. Al entrenar ("aprende mi voz") se guarda la
media de varias frases; después cada confirmación por voz se compara con
esa huella (similitud coseno).

Además puede aprender otras voces de casa («aprende la voz de Ana»): en
``data/voces/`` hay una huella por persona y cada orden por voz se atribuye
a quien más se parezca (si supera el umbral). Así Jarvis sabe quién le habla
y, en la conversación continua, solo sigue escuchando a esa persona.

    pip install resemblyzer
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path


class VerificadorVoz:
    def __init__(self, ajustes):
        self.aj = ajustes
        self.ruta = ajustes.ruta("datos") / "huella_voz.npy"
        self.umbral = float(ajustes.get("seguridad.umbral_voz", 0.75))
        self.carpeta = ajustes.ruta("datos") / "voces"
        self.umbral_identificar = float(ajustes.get("seguridad.umbral_identificar", 0.72))
        self._codificador = None
        self._huella = None
        self._otras: dict[str, object] = {}
        self._cache: tuple[str, float, object] | None = None
        self.disponible = False
        try:
            import numpy as np
            from resemblyzer import VoiceEncoder  # noqa: F401

            self._np = np
            self.disponible = True
            if self.ruta.exists():
                self._huella = np.load(self.ruta)
            self._cargar_otras()
        except ImportError:
            logging.debug("Resemblyzer no instalado: sin verificación de voz.")

    @property
    def activo(self) -> bool:
        return self.disponible and self._huella is not None and bool(self.aj.get("seguridad.verificar_voz", True))

    def _embedding(self, wav: Path):
        from resemblyzer import VoiceEncoder, preprocess_wav

        wav = Path(wav)
        clave = (str(wav), wav.stat().st_mtime)
        if self._cache and self._cache[:2] == clave:  # misma frase: verificar e identificar sin repetir el cálculo
            return self._cache[2]
        if self._codificador is None:
            self._codificador = VoiceEncoder(verbose=False)
        e = self._codificador.embed_utterance(preprocess_wav(wav))
        self._cache = (*clave, e)
        return e

    def _huella_de(self, muestras: list[Path]):
        np = self._np
        huella = np.mean([self._embedding(m) for m in muestras], axis=0)
        return huella / np.linalg.norm(huella)

    def entrenar(self, muestras: list[Path]) -> None:
        huella = self._huella_de(muestras)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._np.save(self.ruta, huella)
        self._huella = huella

    def _coseno(self, a, b) -> float:
        np = self._np
        return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))

    def similitud(self, wav: Path) -> float:
        return self._coseno(self._embedding(wav), self._huella)

    # ── otras personas ────────────────────────────────────────────
    @staticmethod
    def _archivo(nombre: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", nombre.lower()).strip("_") or "persona"

    def _cargar_otras(self) -> None:
        indice = self.carpeta / "voces.json"
        try:
            nombres = json.loads(indice.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for nombre, archivo in nombres.items():
            ruta = self.carpeta / archivo
            if ruta.exists():
                self._otras[nombre] = self._np.load(ruta)

    def _guardar_indice(self) -> None:
        self.carpeta.mkdir(parents=True, exist_ok=True)
        (self.carpeta / "voces.json").write_text(
            json.dumps({n: self._archivo(n) + ".npy" for n in self._otras}, ensure_ascii=False, indent=1), encoding="utf-8")

    def entrenar_persona(self, nombre: str, muestras: list[Path]) -> None:
        huella = self._huella_de(muestras)
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self._np.save(self.carpeta / (self._archivo(nombre) + ".npy"), huella)
        self._otras[nombre] = huella
        self._guardar_indice()

    def olvidar_persona(self, nombre: str) -> str | None:
        for conocido in list(self._otras):
            if conocido.lower() == nombre.lower():
                del self._otras[conocido]
                (self.carpeta / (self._archivo(conocido) + ".npy")).unlink(missing_ok=True)
                self._guardar_indice()
                return conocido
        return None

    def personas(self) -> list[str]:
        """Nombres de las voces conocidas (el dueño primero)."""
        duenyo = [self.nombre_duenyo] if self._huella is not None else []
        return duenyo + sorted(self._otras)

    @property
    def nombre_duenyo(self) -> str:
        return self.aj.get("nombre_usuario") or "tú"

    @property
    def identifica(self) -> bool:
        """¿Hay más de una voz con la que comparar?"""
        return self.disponible and len(self.personas()) >= 2 and bool(self.aj.get("seguridad.identificar_hablante", True))

    def identificar(self, wav: Path) -> tuple[str | None, float]:
        """(nombre, similitud) de quien más se parece; nombre None si nadie supera el umbral."""
        candidatos = dict(self._otras)
        if self._huella is not None:
            candidatos[self.nombre_duenyo] = self._huella
        if not candidatos:
            return None, 0.0
        e = self._embedding(wav)
        nombre, valor = max(((n, self._coseno(e, h)) for n, h in candidatos.items()), key=lambda x: x[1])
        logging.info("Hablante: %s (%.2f)", nombre, valor)
        return (nombre if valor >= self.umbral_identificar else None), valor

    def es_usuario(self, wav: Path) -> bool:
        if not self.activo:
            return True
        try:
            valor = self.similitud(wav)
        except Exception:
            logging.exception("Error verificando la voz")
            return False
        logging.info("Verificación de voz: similitud %.2f (umbral %.2f)", valor, self.umbral)
        return valor >= self.umbral

    def borrar(self) -> None:
        self._huella = None
        self.ruta.unlink(missing_ok=True)
