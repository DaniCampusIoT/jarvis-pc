"""
Entrada por teclado.

* Atajos globales (funcionan con cualquier ventana en primer plano):
    - escuchar  → push-to-talk sin palabra de activación
    - escribir  → abre una cajita para teclear una orden
    - silenciar → calla/activa la voz de Jarvis
* Consola interactiva cuando se ejecuta en una terminal.

En Linux, los atajos globales requieren X11 (en Wayland, configura un
atajo del escritorio que ejecute ``python -m jarvis --enviar "orden"``).
"""

from __future__ import annotations

import logging
import sys
import threading
from typing import Callable


def iniciar_atajos(ajustes, acciones: dict[str, Callable[[], None]]):
    if not ajustes.get("atajos.activados", True):
        return None
    try:
        from pynput import keyboard
    except Exception as error:  # ImportError o sin servidor gráfico
        logging.warning("Atajos globales no disponibles: %s", error)
        return None

    mapa = {}
    for nombre, fn in acciones.items():
        combinacion = ajustes.get(f"atajos.{nombre}")
        if combinacion:
            mapa[combinacion] = fn
    try:
        oyente = keyboard.GlobalHotKeys(mapa)
        oyente.daemon = True
        oyente.start()
        logging.info("Atajos activos: %s", ", ".join(mapa))
        return oyente
    except Exception as error:
        logging.warning("No se pudieron registrar los atajos: %s", error)
        return None


def pedir_texto(al_recibir: Callable[[str, str], None]) -> None:
    """Muestra una ventanita para escribir una orden (hilo propio)."""

    def _ventana():
        try:
            import tkinter as tk
        except ImportError:
            logging.warning("tkinter no disponible para la caja de texto.")
            return
        raiz = tk.Tk()
        raiz.title("Jarvis")
        raiz.attributes("-topmost", True)
        raiz.resizable(False, False)
        ancho, alto = 520, 56
        x = (raiz.winfo_screenwidth() - ancho) // 2
        y = raiz.winfo_screenheight() // 3
        raiz.geometry(f"{ancho}x{alto}+{x}+{y}")
        entrada = tk.Entry(raiz, font=("Segoe UI", 15))
        entrada.pack(fill="both", expand=True, padx=8, pady=8)
        entrada.focus_force()

        def enviar(_=None):
            texto = entrada.get().strip()
            raiz.destroy()
            if texto:
                al_recibir(texto, "teclado")

        entrada.bind("<Return>", enviar)
        entrada.bind("<Escape>", lambda _: raiz.destroy())
        raiz.after(60_000, raiz.destroy)
        raiz.mainloop()

    threading.Thread(target=_ventana, name="caja-texto", daemon=True).start()


def bucle_consola(al_recibir: Callable[[str, str], None], parar: threading.Event) -> None:
    """REPL bloqueante en el hilo principal."""
    print("Escribe una orden (o 'salir'). Ctrl+C para terminar.\n")
    while not parar.is_set():
        try:
            texto = input("tú › ").strip()
        except EOFError:
            parar.wait()
            return
        if texto:
            al_recibir(texto, "consola")


def hay_terminal() -> bool:
    return sys.stdin is not None and sys.stdin.isatty()
