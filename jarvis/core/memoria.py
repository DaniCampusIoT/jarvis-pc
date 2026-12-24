"""
Memoria persistente de Jarvis (SQLite, un solo archivo local).

Tablas:
  historial      — cada orden: cuándo, por qué vía, qué comando y si fue bien.
  hechos         — cosas que el usuario pidió recordar ("recuerda que...").
  notas, tareas  — notas rápidas y lista de tareas.
  recordatorios  — avisos a una fecha/hora concreta (sobreviven reinicios).
  atajos         — frases aprendidas → comando (lo que la IA resolvió).
  recuerdos      — textos indexados para la memoria semántica (con su vector).
  ajustes_kv     — estado variado (p. ej. sugerencias ya mostradas).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS historial (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    origen TEXT NOT NULL,
    texto TEXT NOT NULL,
    comando TEXT,
    argumentos TEXT,
    via TEXT,
    ok INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_hist_ts ON historial(ts);
CREATE TABLE IF NOT EXISTS hechos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    texto TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    texto TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tareas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    texto TEXT NOT NULL,
    hecha INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS recordatorios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cuando TEXT NOT NULL,
    texto TEXT NOT NULL,
    disparado INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS atajos (
    frase TEXT PRIMARY KEY,
    comando TEXT NOT NULL,
    argumentos TEXT NOT NULL,
    usos INTEGER NOT NULL DEFAULT 0,
    ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recuerdos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    tipo TEXT NOT NULL,
    texto TEXT NOT NULL,
    motor TEXT,
    vector TEXT,
    UNIQUE(tipo, texto)
);
CREATE TABLE IF NOT EXISTS ajustes_kv (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
"""


def ahora_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Memoria:
    def __init__(self, ruta: Path | str):
        if str(ruta) != ":memory:":
            Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(ruta), check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._con.executescript(_ESQUEMA)
            self._con.commit()

    # ── utilidades ────────────────────────────────────────────────
    def _ejecutar(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._con.execute(sql, args)
            self._con.commit()
            return cur

    def _consultar(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._con.execute(sql, args).fetchall())

    def cerrar(self) -> None:
        with self._lock:
            self._con.close()

    # ── historial ─────────────────────────────────────────────────
    def registrar_orden(
        self,
        origen: str,
        texto: str,
        comando: str | None,
        argumentos: dict | None,
        via: str,
        ok: bool,
        ts: str | None = None,
    ) -> None:
        self._ejecutar(
            "INSERT INTO historial (ts, origen, texto, comando, argumentos, via, ok)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                ts or ahora_iso(),
                origen,
                texto,
                comando,
                json.dumps(argumentos or {}, ensure_ascii=False, sort_keys=True),
                via,
                int(ok),
            ),
        )

    def historial(self, dias: int = 60) -> list[sqlite3.Row]:
        return self._consultar(
            "SELECT * FROM historial WHERE ts >= datetime('now', 'localtime', ?)"
            " ORDER BY ts",
            (f"-{int(dias)} days",),
        )

    def ultimas_ordenes(self, n: int = 10) -> list[sqlite3.Row]:
        return self._consultar("SELECT * FROM historial ORDER BY id DESC LIMIT ?", (n,))

    # ── hechos ────────────────────────────────────────────────────
    def recordar(self, texto: str) -> None:
        self._ejecutar("INSERT INTO hechos (ts, texto) VALUES (?, ?)", (ahora_iso(), texto))

    def hechos(self) -> list[str]:
        return [r["texto"] for r in self._consultar("SELECT texto FROM hechos ORDER BY id")]

    def olvidar(self, fragmento: str) -> int:
        cur = self._ejecutar("DELETE FROM hechos WHERE texto LIKE ?", (f"%{fragmento}%",))
        return cur.rowcount

    # ── notas y tareas ────────────────────────────────────────────
    def nueva_nota(self, texto: str) -> None:
        self._ejecutar("INSERT INTO notas (ts, texto) VALUES (?, ?)", (ahora_iso(), texto))

    def notas(self, n: int = 10) -> list[sqlite3.Row]:
        return self._consultar("SELECT * FROM notas ORDER BY id DESC LIMIT ?", (n,))

    def nueva_tarea(self, texto: str) -> None:
        self._ejecutar("INSERT INTO tareas (ts, texto) VALUES (?, ?)", (ahora_iso(), texto))

    def tareas_pendientes(self) -> list[sqlite3.Row]:
        return self._consultar("SELECT * FROM tareas WHERE hecha = 0 ORDER BY id")

    def completar_tarea(self, fragmento: str) -> str | None:
        filas = self._consultar(
            "SELECT id, texto FROM tareas WHERE hecha = 0 AND texto LIKE ? ORDER BY id LIMIT 1",
            (f"%{fragmento}%",),
        )
        if not filas:
            return None
        self._ejecutar("UPDATE tareas SET hecha = 1 WHERE id = ?", (filas[0]["id"],))
        return filas[0]["texto"]

    # ── recordatorios ─────────────────────────────────────────────
    def nuevo_recordatorio(self, cuando: datetime, texto: str) -> int:
        cur = self._ejecutar(
            "INSERT INTO recordatorios (cuando, texto) VALUES (?, ?)",
            (cuando.isoformat(timespec="seconds"), texto),
        )
        return int(cur.lastrowid)

    def recordatorios_vencidos(self, momento: datetime) -> list[sqlite3.Row]:
        return self._consultar(
            "SELECT * FROM recordatorios WHERE disparado = 0 AND cuando <= ? ORDER BY cuando",
            (momento.isoformat(timespec="seconds"),),
        )

    def recordatorios_pendientes(self) -> list[sqlite3.Row]:
        return self._consultar("SELECT * FROM recordatorios WHERE disparado = 0 ORDER BY cuando")

    def marcar_recordatorio(self, rid: int) -> None:
        self._ejecutar("UPDATE recordatorios SET disparado = 1 WHERE id = ?", (rid,))

    # ── atajos aprendidos ─────────────────────────────────────────
    def guardar_atajo(self, frase: str, comando: str, argumentos: dict) -> None:
        self._ejecutar(
            "INSERT INTO atajos (frase, comando, argumentos, usos, ts) VALUES (?, ?, ?, 0, ?)"
            " ON CONFLICT(frase) DO UPDATE SET comando = excluded.comando,"
            " argumentos = excluded.argumentos, ts = excluded.ts",
            (frase, comando, json.dumps(argumentos, ensure_ascii=False, sort_keys=True), ahora_iso()),
        )

    def buscar_atajo(self, frase: str) -> tuple[str, dict] | None:
        filas = self._consultar("SELECT comando, argumentos FROM atajos WHERE frase = ?", (frase,))
        if not filas:
            return None
        self._ejecutar("UPDATE atajos SET usos = usos + 1 WHERE frase = ?", (frase,))
        return filas[0]["comando"], json.loads(filas[0]["argumentos"])

    def atajos(self) -> list[sqlite3.Row]:
        return self._consultar("SELECT * FROM atajos ORDER BY usos DESC, ts DESC")

    def borrar_atajo(self, frase: str) -> int:
        return self._ejecutar("DELETE FROM atajos WHERE frase = ?", (frase,)).rowcount

    # ── memoria semántica ─────────────────────────────────────────
    def guardar_recuerdo(self, tipo: str, texto: str, motor: str, vector: list[float] | None) -> None:
        self._ejecutar(
            "INSERT INTO recuerdos (ts, tipo, texto, motor, vector) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(tipo, texto) DO UPDATE SET motor = excluded.motor, vector = excluded.vector",
            (ahora_iso(), tipo, texto, motor, json.dumps(vector) if vector is not None else None),
        )

    def recuerdos(self) -> list[sqlite3.Row]:
        return self._consultar("SELECT * FROM recuerdos ORDER BY id")

    def todas_las_notas(self) -> list[sqlite3.Row]:
        return self._consultar("SELECT * FROM notas ORDER BY id")

    # ── clave/valor ───────────────────────────────────────────────
    def kv_get(self, clave: str, defecto: Any = None) -> Any:
        filas = self._consultar("SELECT valor FROM ajustes_kv WHERE clave = ?", (clave,))
        return json.loads(filas[0]["valor"]) if filas else defecto

    def kv_set(self, clave: str, valor: Any) -> None:
        self._ejecutar(
            "INSERT INTO ajustes_kv (clave, valor) VALUES (?, ?)"
            " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
            (clave, json.dumps(valor, ensure_ascii=False)),
        )
