"""
Aprendizaje de hábitos del usuario (100% local, sin enviar nada fuera).

A partir del historial de órdenes aprende tres cosas:

1. **Hábitos horarios**: acciones que el usuario repite en una franja
   horaria parecida en varios días distintos ("abres Spotify sobre las
   9 los días laborables"). Sirven para sugerir y para proponer
   automatizarlas.
2. **Secuencias**: qué acción suele venir después de otra (cadena de
   Markov de primer orden). Tras "abre vs code", si casi siempre pides
   "modo concentración", Jarvis te lo ofrece.
3. **Perfil**: resumen de las acciones más frecuentes para dar
   contexto a la IA y personalizar sus respuestas.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

# Comandos que no tiene sentido sugerir ni automatizar.
_IGNORAR = {
    "confirmar", "cancelar", "ayuda", "saludo", "salir", "hora", "fecha",
    "chat_ia", "repetir", "habitos", "sugerencias", "olvidar_atajo",
}

# Una secuencia solo cuenta si la siguiente orden llega en este margen.
_VENTANA_SECUENCIA = timedelta(minutes=10)
_FRANJA_MIN = 30  # tamaño de la franja horaria en minutos


@dataclass(frozen=True)
class Accion:
    comando: str
    argumentos: str  # JSON ordenado → hashable

    @property
    def args(self) -> dict:
        return json.loads(self.argumentos or "{}")

    def describir(self) -> str:
        args = self.args
        if not args:
            return self.comando.replace("_", " ")
        valores = ", ".join(str(v) for v in args.values())
        return f"{self.comando.replace('_', ' ')} ({valores})"


@dataclass
class Habito:
    accion: Accion
    franja: int  # minutos desde medianoche (inicio de franja)
    laborable: bool
    dias: int
    hora_media: str

    def describir(self) -> str:
        tipo = "los días laborables" if self.laborable else "los fines de semana"
        return f"{self.accion.describir()} sobre las {self.hora_media} {tipo} ({self.dias} días)"


@dataclass
class Evento:
    ts: datetime
    accion: Accion
    texto: str = ""


def _eventos(filas: Iterable) -> list[Evento]:
    eventos: list[Evento] = []
    for f in filas:
        comando = f["comando"]
        if not comando or comando in _IGNORAR or not f["ok"]:
            continue
        if f["origen"] in {"automatizacion", "rutina", "sugerencia"}:
            continue  # no aprender de lo que Jarvis hizo solo
        try:
            ts = datetime.fromisoformat(f["ts"])
        except ValueError:
            continue
        texto = f["texto"] if "texto" in f.keys() else ""
        eventos.append(Evento(ts, Accion(comando, f["argumentos"] or "{}"), "" if texto.startswith("[ia]") else texto))
    eventos.sort(key=lambda e: e.ts)
    return eventos


class Habitos:
    def __init__(self, min_dias: int = 3, min_conf: float = 0.6, min_apariciones: int = 3):
        self.min_dias = min_dias
        self.min_conf = min_conf
        self.min_apariciones = min_apariciones
        self.habitos: list[Habito] = []
        self.transiciones: dict[Accion, Counter] = {}
        self.frecuencias: Counter = Counter()
        # Última frase real con la que el usuario pidió cada acción.
        self.ejemplos: dict[Accion, str] = {}

    # ── entrenamiento ─────────────────────────────────────────────
    def entrenar(self, filas: Iterable) -> None:
        eventos = _eventos(filas)
        self.frecuencias = Counter(e.accion for e in eventos)
        self.ejemplos = {e.accion: e.texto for e in eventos if e.texto}
        self.habitos = self._detectar_habitos(eventos)
        self.transiciones = self._detectar_secuencias(eventos)

    def _detectar_habitos(self, eventos: list[Evento]) -> list[Habito]:
        # (accion, franja, laborable) -> {fecha: minuto del día}
        cubos: dict[tuple, dict] = defaultdict(dict)
        for e in eventos:
            minuto = e.ts.hour * 60 + e.ts.minute
            laborable = e.ts.weekday() < 5
            # Se cuenta en su franja y en la contigua para no partir hábitos
            # que caen justo en la frontera (8:58 y 9:03).
            base = (minuto // _FRANJA_MIN) * _FRANJA_MIN
            for franja in (base, base - _FRANJA_MIN if minuto - base < _FRANJA_MIN / 2 else base + _FRANJA_MIN):
                cubos[(e.accion, franja % 1440, laborable)].setdefault(e.ts.date(), minuto)

        candidatos: list[Habito] = []
        for (accion, franja, laborable), por_dia in cubos.items():
            if len(por_dia) < self.min_dias:
                continue
            media = sum(por_dia.values()) // len(por_dia)
            candidatos.append(
                Habito(accion, franja, laborable, len(por_dia), f"{media // 60:02d}:{media % 60:02d}")
            )

        # Quedarse con la mejor franja por (acción, tipo de día).
        mejores: dict[tuple, Habito] = {}
        for h in sorted(candidatos, key=lambda h: -h.dias):
            mejores.setdefault((h.accion, h.laborable), h)
        return sorted(mejores.values(), key=lambda h: -h.dias)

    def _detectar_secuencias(self, eventos: list[Evento]) -> dict[Accion, Counter]:
        trans: dict[Accion, Counter] = defaultdict(Counter)
        for previo, siguiente in zip(eventos, eventos[1:]):
            if siguiente.accion == previo.accion:
                continue
            if siguiente.ts - previo.ts <= _VENTANA_SECUENCIA:
                trans[previo.accion][siguiente.accion] += 1
        return dict(trans)

    # ── consultas ─────────────────────────────────────────────────
    def siguiente_probable(self, comando: str, argumentos: dict) -> tuple[Accion, float] | None:
        accion = Accion(comando, json.dumps(argumentos or {}, ensure_ascii=False, sort_keys=True))
        contador = self.transiciones.get(accion)
        if not contador:
            return None
        total_desde = self.frecuencias.get(accion, 0) or sum(contador.values())
        siguiente, veces = contador.most_common(1)[0]
        confianza = veces / max(total_desde, 1)
        if veces >= self.min_apariciones and confianza >= self.min_conf:
            return siguiente, confianza
        return None

    def habitos_para(self, momento: datetime, margen_min: int = 20) -> list[Habito]:
        """Hábitos cuya hora media cae cerca de ``momento``."""
        minuto = momento.hour * 60 + momento.minute
        laborable = momento.weekday() < 5
        salida = []
        for h in self.habitos:
            if h.laborable != laborable:
                continue
            hh, mm = map(int, h.hora_media.split(":"))
            if abs((hh * 60 + mm) - minuto) <= margen_min:
                salida.append(h)
        return salida

    def resumen(self, n: int = 5) -> str:
        if not self.frecuencias:
            return "Todavía no tengo suficientes datos sobre tus costumbres."
        partes = []
        top = ", ".join(a.describir() for a, _ in self.frecuencias.most_common(n))
        partes.append(f"Lo que más me pides: {top}.")
        if self.habitos:
            partes.append(
                "Costumbres detectadas: " + "; ".join(h.describir() for h in self.habitos[:n]) + "."
            )
        secuencias = []
        for previo, cont in self.transiciones.items():
            sig = self.siguiente_probable(previo.comando, previo.args)
            if sig:
                secuencias.append(f"después de {previo.describir()} sueles pedir {sig[0].describir()}")
        if secuencias:
            partes.append("Secuencias: " + "; ".join(secuencias[:n]) + ".")
        return " ".join(partes)
