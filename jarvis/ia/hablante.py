"""
Verificación de hablante: que las acciones sensibles solo las confirme tu voz.

Usa Resemblyzer (red neuronal ligera, offline) para sacar una "huella"
de 256 números de cada frase. Al entrenar ("aprende mi voz") se guarda la
media de varias frases; después cada confirmación por voz se compara con
esa huella (similitud coseno).

    pip install resemblyzer
"""

from __future__ import annotations

import logging
from pathlib import Path


class VerificadorVoz:
    def __init__(self, ajustes):
        self.aj = ajustes
        self.ruta = ajustes.ruta("datos") / "huella_voz.npy"
        self.umbral = float(ajustes.get("seguridad.umbral_voz", 0.75))
        self._codificador = None
        self._huella = None
        self.disponible = False
        try:
            import numpy as np
            from resemblyzer import VoiceEncoder  # noqa: F401

            self._np = np
            self.disponible = True
            if self.ruta.exists():
                self._huella = np.load(self.ruta)
        except ImportError:
            logging.debug("Resemblyzer no instalado: sin verificación de voz.")

    @property
    def activo(self) -> bool:
        return self.disponible and self._huella is not None and bool(self.aj.get("seguridad.verificar_voz", True))

    def _embedding(self, wav: Path):
        from resemblyzer import VoiceEncoder, preprocess_wav

        if self._codificador is None:
            self._codificador = VoiceEncoder(verbose=False)
        return self._codificador.embed_utterance(preprocess_wav(Path(wav)))

    def entrenar(self, muestras: list[Path]) -> None:
        np = self._np
        embeddings = [self._embedding(m) for m in muestras]
        huella = np.mean(embeddings, axis=0)
        huella /= np.linalg.norm(huella)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        np.save(self.ruta, huella)
        self._huella = huella

    def similitud(self, wav: Path) -> float:
        e = self._embedding(wav)
        return float(self._np.dot(e, self._huella) / (self._np.linalg.norm(e) * self._np.linalg.norm(self._huella)))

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
