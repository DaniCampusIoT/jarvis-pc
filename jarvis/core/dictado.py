"""
Dictado en cualquier ventana: «dicta» y lo que digas se escribe donde esté el
cursor, frase a frase, hasta «fin del dictado».

Mientras dictas entiende: «punto y aparte» / «nueva línea» / «nuevo párrafo»
(salto de línea), «borra eso» (quita la última frase) y «fin del dictado».
Si pasan unos minutos sin que digas nada, se termina solo.
"""

from __future__ import annotations

import logging
import re
import time

from .comandos import normalizar

FIN = re.compile(r"(fin|final) (del|de) dictado|(termina|terminar|acaba|para|detener|deten|cierra)( el)? dictado|"
                 r"(para|deja) de dictar|ya (esta|he terminado)|stop")
BORRAR = re.compile(r"borra (eso|lo ultimo|la ultima frase)|deshaz( eso)?")
_SALTOS = [
    (re.compile(r"[,.;]?\s*\b(punto y aparte|nuevo parrafo)\b[.,]?\s*", re.I), ".\n"),
    (re.compile(r"[,.;]?\s*\b(nueva linea|salto de linea)\b[.,]?\s*", re.I), "\n"),
]


def _sin_tildes(texto: str) -> str:
    return (texto.replace("á", "a").replace("é", "e").replace("í", "i").replace("ó", "o").replace("ú", "u")
            .replace("Á", "A").replace("É", "E").replace("Í", "I").replace("Ó", "O").replace("Ú", "U"))


def preparar(texto: str) -> str:
    """Convierte «punto y aparte» y «nueva línea» en saltos de línea, sin tocar el resto del texto."""
    for patron, cambio in _SALTOS:
        # Se busca sin tildes pero se sustituye sobre el original (mismas posiciones: solo cambian vocales).
        base = _sin_tildes(texto)
        trozos, pos = [], 0
        for m in patron.finditer(base):
            trozos += [texto[pos:m.start()], cambio]
            pos = m.end()
        texto = "".join(trozos) + texto[pos:]
    return re.sub(r"\.\.\n", ".\n", texto)


class Dictado:
    def __init__(self, asistente):
        self.asistente = asistente
        self.escritos: list[str] = []
        self.ultima_voz = time.monotonic()
        self.activo = False

    @property
    def voz(self):
        return self.asistente.servicios.get("voz")

    def iniciar(self) -> str | None:
        """None si arranca; si no, el motivo."""
        voz = self.voz
        if voz is None or not getattr(voz, "disponible", False) or getattr(voz, "_whisper", None) is None:
            return "Para dictar necesito el micrófono con Whisper activado (voz.motor_stt: whisper)."
        self.escritos, self.ultima_voz, self.activo = [], time.monotonic(), True
        voz.dictado = self.recibir
        return None

    def terminar(self, motivo: str = "") -> str:
        voz = self.voz
        if voz is not None and voz.dictado == self.recibir:
            voz.dictado = None
        self.activo = False
        n = len(self.escritos)
        texto = f"Fin del dictado: {n} frase{'s' if n != 1 else ''}." if n else "Fin del dictado."
        return f"{motivo} {texto}".strip()

    def _escribir(self, texto: str) -> None:
        self.asistente.plataforma.escribir_texto(texto)

    def recibir(self, texto: str) -> None:
        """Lo llama el hilo del micrófono con cada frase ("" = silencio)."""
        if not self.activo:
            return
        limite = float(self.asistente.aj.get("dictado.minutos_silencio", 3)) * 60
        if not texto.strip():
            if time.monotonic() - self.ultima_voz > limite:
                self.asistente.notificar(self.terminar("Llevas un rato sin dictar."), "Dictado", hablar=False)
            return
        self.ultima_voz = time.monotonic()
        orden = normalizar(texto)
        if FIN.fullmatch(orden):
            self.asistente.notificar(self.terminar(), "Dictado")
            return
        if BORRAR.fullmatch(orden):
            if self.escritos:
                ultimo = self.escritos.pop()
                for _ in range(len(ultimo)):
                    self.asistente.plataforma.pulsar_teclas(["backspace"])
            return
        trozo = preparar(texto.strip())
        if self.escritos and not self.escritos[-1].endswith("\n") and not trozo.startswith("\n"):
            trozo = " " + trozo
        logging.info("Dictado: %s", trozo.strip())
        self._escribir(trozo)
        self.escritos.append(trozo)
