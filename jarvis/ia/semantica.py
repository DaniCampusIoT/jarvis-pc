"""
Memoria semántica: buscar por significado en notas, datos recordados y
conversaciones pasadas ("¿qué te dije sobre el viaje?").

Motores de embeddings (se usa el primero disponible, todo local):
  1. ``fastembed``  — modelo multilingüe ONNX, sin PyTorch (pip install fastembed).
  2. ``ollama``     — endpoint /api/embed de Ollama (p. ej. nomic-embed-text).
  3. ``lexico``     — sin dependencias: TF-IDF sobre palabras y trigramas.
                     No entiende sinónimos, pero siempre funciona.

Los vectores se guardan en la tabla ``recuerdos`` de SQLite.
"""

from __future__ import annotations

import json
import logging
import math
import re
import threading
import urllib.request
from collections import Counter
from dataclasses import dataclass

from ..core.comandos import normalizar

_VACIAS = set(
    "el la los las un una unos unas de del al a en y o u que por para con sin sobre mi mis tu tus su sus me te se "
    "lo le les es son era fue ser estar esta este esto eso ese esa hay muy mas ya no si como cuando donde".split()
)


@dataclass
class Recuerdo:
    tipo: str
    texto: str
    puntuacion: float
    ts: str = ""


def _tokens(texto: str) -> list[str]:
    palabras = [p for p in re.findall(r"\w+", normalizar(texto)) if p not in _VACIAS and len(p) > 1]
    trigramas = [p[i:i + 4] for p in palabras if len(p) > 5 for i in range(len(p) - 3)]  # raíces aproximadas
    return palabras + trigramas


def _coseno(a, b) -> float:
    num = sum(x * y for x, y in zip(a, b))
    den = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return num / den if den else 0.0


class MemoriaSemantica:
    def __init__(self, ajustes, memoria):
        self.aj = ajustes
        self.memoria = memoria
        self.motor = "lexico"
        self._modelo = None
        self._lock = threading.Lock()
        preferido = ajustes.get("memoria_semantica.motor", "auto")
        if preferido in {"auto", "fastembed"} and self._probar_fastembed():
            self.motor = "fastembed"
        elif preferido in {"auto", "ollama"} and self._probar_ollama():
            self.motor = "ollama"
        logging.info("Memoria semántica: %s", self.motor)

    # ── motores ───────────────────────────────────────────────────
    def _probar_fastembed(self) -> bool:
        try:
            from fastembed import TextEmbedding
        except ImportError:
            return False
        try:
            self._modelo = TextEmbedding(
                self.aj.get("memoria_semantica.modelo", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
            )
            return True
        except Exception as error:
            logging.warning("fastembed no se pudo cargar: %s", error)
            return False

    def _probar_ollama(self) -> bool:
        if (self.aj.get("ia.proveedor") or "").lower() != "ollama" and self.aj.get("memoria_semantica.motor") != "ollama":
            return False
        try:
            self._ollama([" prueba"])
            return True
        except Exception:
            return False

    def _ollama(self, textos: list[str]) -> list[list[float]]:
        url = self.aj.get("ia.ollama_url", "http://127.0.0.1:11434").rstrip("/") + "/api/embed"
        cuerpo = {"model": self.aj.get("memoria_semantica.ollama_modelo", "nomic-embed-text"), "input": textos}
        req = urllib.request.Request(url, data=json.dumps(cuerpo).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())["embeddings"]

    def _vectores(self, textos: list[str]) -> list[list[float]] | None:
        if self.motor == "fastembed":
            return [list(map(float, v)) for v in self._modelo.embed(textos)]
        if self.motor == "ollama":
            return self._ollama(textos)
        return None  # léxico: se calcula al buscar

    # ── API ───────────────────────────────────────────────────────
    def indexar(self, tipo: str, texto: str) -> None:
        texto = (texto or "").strip()
        if not texto:
            return
        with self._lock:
            try:
                vector = self._vectores([texto])
            except Exception:
                logging.exception("No se pudo calcular el vector")
                vector = None
            self.memoria.guardar_recuerdo(tipo, texto, self.motor, vector[0] if vector else None)

    def indexar_async(self, tipo: str, texto: str) -> None:
        threading.Thread(target=self.indexar, args=(tipo, texto), name="indexar", daemon=True).start()

    def sincronizar(self) -> int:
        """Indexa notas y datos que aún no estén (o lo estén con otro motor)."""
        existentes = {(r["tipo"], r["texto"]): r["motor"] for r in self.memoria.recuerdos()}
        pendientes = [("nota", n["texto"]) for n in self.memoria.todas_las_notas()]
        pendientes += [("dato", h) for h in self.memoria.hechos()]
        pendientes += [(r["tipo"], r["texto"]) for r in self.memoria.recuerdos() if r["motor"] != self.motor]
        nuevos = [(t, x) for t, x in pendientes if existentes.get((t, x)) != self.motor]
        for tipo, texto in nuevos:
            self.indexar(tipo, texto)
        return len(nuevos)

    def buscar(self, consulta: str, k: int = 5, minimo: float = 0.2, tipos: set[str] | None = None) -> list[Recuerdo]:
        filas = [r for r in self.memoria.recuerdos() if not tipos or r["tipo"] in tipos]
        if not filas or not consulta.strip():
            return []
        resultados: list[Recuerdo] = []
        if self.motor == "lexico":
            docs = [Counter(_tokens(r["texto"])) for r in filas]
            df = Counter(t for d in docs for t in d)
            n = len(docs)

            def vec(c: Counter) -> dict[str, float]:
                return {t: f * math.log(1 + n / df.get(t, 1)) for t, f in c.items()}

            q = vec(Counter(_tokens(consulta)))
            for fila, doc in zip(filas, docs):
                d = vec(doc)
                comunes = set(q) & set(d)
                num = sum(q[t] * d[t] for t in comunes)
                den = math.sqrt(sum(v * v for v in q.values())) * math.sqrt(sum(v * v for v in d.values()))
                resultados.append(Recuerdo(fila["tipo"], fila["texto"], num / den if den else 0.0, fila["ts"]))
        else:
            vq = self._vectores([consulta])[0]
            for fila in filas:
                if fila["motor"] != self.motor or not fila["vector"]:
                    continue
                resultados.append(Recuerdo(fila["tipo"], fila["texto"], _coseno(vq, json.loads(fila["vector"])), fila["ts"]))
        resultados.sort(key=lambda r: -r.puntuacion)
        return [r for r in resultados[:k] if r.puntuacion >= minimo]
