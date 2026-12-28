"""
Avatar flotante de Jarvis: una burbuja de cristal con una mascota que muestra
qué está haciendo el asistente (en espera, escuchando, pensando, hablando o
en silencio). El halo cambia de color como el icono de la bandeja.

Va en un proceso aparte (PySide6) y lee el estado de la API local, así un
fallo gráfico nunca tumba a Jarvis. Clic: hablar · arrastrar: mover ·
doble clic: abrir el panel · botón derecho: menú.

    python -m jarvis.io.burbuja --datos data --puerto 8765
    python -m jarvis.io.burbuja --capturas carpeta   # PNG de cada estado (sin Jarvis)
"""

from __future__ import annotations

import argparse
import json
import math
import random
import threading
import time
import urllib.request
from pathlib import Path

COLORES = {  # los mismos que la bandeja
    "espera": (37, 99, 235),
    "escuchando": (22, 163, 74),
    "pensando": (234, 136, 12),
    "hablando": (139, 92, 246),
    "silencio": (120, 128, 140),
}
TEXTOS = {"escuchando": "Te escucho…", "pensando": "Pensando…", "silencio": "En silencio"}


class Enlace:
    """Lee el estado de Jarvis en segundo plano y manda acciones."""

    def __init__(self, puerto: int, datos: Path):
        self.base = f"http://127.0.0.1:{puerto}"
        self.datos = datos
        self.estado, self.respuesta, self.conectado = "espera", "", False
        self.avisos: list[str] = []
        self._token = ""

    def _token_actual(self) -> str:
        if not self._token:
            try:
                self._token = (self.datos / "api_token").read_text(encoding="utf-8").strip()
            except OSError:
                pass
        return self._token

    def _pedir(self, ruta: str, cuerpo: dict | None = None) -> dict:
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
        peticion = urllib.request.Request(self.base + ruta, data=datos, method="POST" if datos else "GET",
                                          headers={"X-Jarvis-Token": self._token_actual(), "Content-Type": "application/json"})
        with urllib.request.urlopen(peticion, timeout=2) as r:
            return json.loads(r.read() or b"{}")

    def bucle(self, parar: threading.Event) -> None:
        while not parar.wait(0.25):
            try:
                d = self._pedir("/api/burbuja")
                self.estado, self.respuesta, self.conectado = d.get("estado", "espera"), d.get("respuesta", ""), True
                self.avisos = d.get("avisos") or []
            except Exception:
                self.conectado, self._token = False, ""  # Jarvis cerrado o token nuevo: se reintenta

    def accion(self, nombre: str) -> None:
        threading.Thread(target=lambda: self._pedir_seguro("/api/burbuja/accion", {"accion": nombre}), daemon=True).start()

    def archivo(self, ruta: str, accion: str, pregunta: str = "") -> None:
        cuerpo = {"ruta": ruta, "accion": accion, "pregunta": pregunta}
        threading.Thread(target=lambda: self._pedir_seguro("/api/burbuja/archivo", cuerpo), daemon=True).start()

    def vistos(self) -> None:
        threading.Thread(target=lambda: self._pedir_seguro("/api/burbuja/vistos", {}), daemon=True).start()

    def _pedir_seguro(self, ruta: str, cuerpo: dict) -> None:
        try:
            self._pedir(ruta, cuerpo)
        except Exception:
            pass


def crear_ventana(enlace: Enlace | None, escala: float = 1.0, ruta_posicion: Path | None = None):
    from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
    from PySide6.QtGui import (QAction, QBrush, QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen,
                               QRadialGradient)
    from PySide6.QtWidgets import QMenu, QWidget

    def color(rgb, a=255, mas=0):
        r, g, b = (max(0, min(255, c + mas)) for c in rgb)
        return QColor(r, g, b, a)

    class Burbuja(QWidget):
        DIAM = 118

        def __init__(self):
            super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
            self.setAttribute(Qt.WA_TranslucentBackground)
            self.setAcceptDrops(True)
            self.avisos: list[str] = []
            self.setWindowTitle("Jarvis")
            self.escala = escala
            self.resize(int(330 * escala), int(170 * escala))
            self.estado = "espera"
            self.mezcla = {k: (1.0 if k == "espera" else 0.0) for k in COLORES}  # transición suave de color
            self.t0 = time.monotonic()
            self.parpadeo_en = self.t0 + 2.5
            self.globo, self.globo_hasta, self.ultima_respuesta = "", 0.0, None
            self._arrastre = None
            self._movido = False
            self._restaurar_posicion()
            self.reloj = QTimer(self)
            self.reloj.timeout.connect(self._tic)
            self.reloj.start(33)

        # ── estado ────────────────────────────────────────────────
        def fijar(self, estado: str, respuesta: str = "") -> None:
            if estado not in COLORES:
                estado = "espera"
            if estado != self.estado:
                self.estado = estado
                if estado in TEXTOS:
                    self.mostrar_globo(TEXTOS[estado], 2.5 if estado != "silencio" else 2.0)
            if respuesta and respuesta != self.ultima_respuesta:
                primera = self.ultima_respuesta is None
                self.ultima_respuesta = respuesta
                if not primera:  # no se repite al arrancar lo último que dijo
                    self.mostrar_globo(respuesta, min(12.0, 4 + len(respuesta) / 25))

        def mostrar_globo(self, texto: str, segundos: float) -> None:
            texto = "\n".join(" ".join(linea.split()) for linea in texto.splitlines() if linea.strip())
            if "\n" not in texto:
                texto = texto if len(texto) <= 140 else texto[:137].rsplit(" ", 1)[0] + "…"
            self.globo = texto
            self.globo_hasta = time.monotonic() + segundos

        def _tic(self) -> None:
            if enlace is not None:
                self.fijar(enlace.estado if enlace.conectado else "silencio", enlace.respuesta if enlace.conectado else "")
                self.avisos = enlace.avisos if enlace.conectado else []
            for k in self.mezcla:
                destino = 1.0 if k == self.estado else 0.0
                self.mezcla[k] += (destino - self.mezcla[k]) * 0.15
            self.update()

        def color_estado(self):
            r = g = b = 0.0
            for k, peso in self.mezcla.items():
                c = COLORES[k]
                r, g, b = r + c[0] * peso, g + c[1] * peso, b + c[2] * peso
            total = sum(self.mezcla.values()) or 1
            return (int(r / total), int(g / total), int(b / total))

        # ── dibujo ────────────────────────────────────────────────
        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.scale(self.escala, self.escala)
            t = time.monotonic() - self.t0
            c = self.color_estado()
            cx, cy, r = 330 - 12 - self.DIAM / 2, 170 - 10 - self.DIAM / 2, self.DIAM / 2
            self._halo(p, cx, cy, r, c, t)
            self._cristal_fondo(p, cx, cy, r, c)
            p.save()
            recorte = QPainterPath()
            recorte.addEllipse(QPointF(cx, cy), r - 2, r - 2)
            p.setClipPath(recorte)
            self._mascota(p, cx, cy + 6, c, t)
            p.restore()
            self._cristal_brillo(p, cx, cy, r)
            if self.avisos:
                self._insignia(p, cx + r * 0.72, cy - r * 0.72, len(self.avisos))
            if self.globo and time.monotonic() < self.globo_hasta:
                self._dibujar_globo(p, cx - r - 6, cy - r + 6)
            p.end()

        def _halo(self, p, cx, cy, r, c, t):
            fuerza = {"escuchando": 0.9, "hablando": 0.6, "pensando": 0.5}.get(self.estado, 0.3)
            pulso = (math.sin(t * (5 if self.estado == "escuchando" else 2.2)) + 1) / 2
            radio = r + 7 + pulso * 4 * fuerza
            g = QRadialGradient(QPointF(cx, cy), radio + 6)
            g.setColorAt(0.78, color(c, int(110 * fuerza + 40 * pulso)))
            g.setColorAt(1.0, color(c, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(cx, cy), radio + 6, radio + 6)
            if self.estado == "pensando":  # arco que gira alrededor
                p.setPen(QPen(color(c, 230), 3, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                p.drawArc(QRectF(cx - r - 4, cy - r - 4, 2 * r + 8, 2 * r + 8), int(-t * 300 * 16) % (360 * 16), 70 * 16)

        def _cristal_fondo(self, p, cx, cy, r, c):
            g = QRadialGradient(QPointF(cx - r * 0.3, cy - r * 0.4), r * 1.5)
            g.setColorAt(0.0, QColor(255, 255, 255, 70))
            g.setColorAt(0.55, color(c, 55, 40))
            g.setColorAt(1.0, color(c, 120, -30))
            p.setBrush(QBrush(g))
            p.setPen(QPen(QColor(255, 255, 255, 110), 1.5))
            p.drawEllipse(QPointF(cx, cy), r, r)

        def _cristal_brillo(self, p, cx, cy, r):
            g = QLinearGradient(QPointF(cx, cy - r), QPointF(cx, cy - r * 0.2))
            g.setColorAt(0.0, QColor(255, 255, 255, 150))
            g.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(g))
            p.drawEllipse(QRectF(cx - r * 0.62, cy - r * 0.93, r * 1.1, r * 0.62))
            p.setBrush(QColor(255, 255, 255, 200))
            p.drawEllipse(QRectF(cx + r * 0.6, cy + r * 0.52, r * 0.1, r * 0.07))  # destello abajo, en el cristal

        def _mascota(self, p, cx, cy, c, t):
            e = self.estado
            bote = math.sin(t * (3.2 if e == "escuchando" else 1.8)) * (1.0 if e == "silencio" else 2.2)
            cy += bote
            # Sombra en el suelo de la burbuja
            p.setPen(Qt.NoPen)
            sombra = QRadialGradient(QPointF(cx, cy + 37), 30)
            sombra.setColorAt(0, QColor(0, 0, 0, 90))
            sombra.setColorAt(1, QColor(0, 0, 0, 0))
            p.setBrush(QBrush(sombra))
            p.drawEllipse(QRectF(cx - 30, cy + 31 - bote, 60, 12))
            # Antena con bola luminosa del color del estado
            p.setPen(QPen(QColor(200, 208, 222), 3, Qt.SolidLine, Qt.RoundCap))
            balanceo = math.sin(t * 2.4) * (6 if e in {"escuchando", "hablando"} else 3)
            p.drawLine(QPointF(cx, cy - 30), QPointF(cx + balanceo * 0.6, cy - 43))
            bola = QRadialGradient(QPointF(cx + balanceo * 0.6 - 1.5, cy - 47), 7)
            brillo = 60 if e in {"escuchando", "hablando"} and math.sin(t * 6) > 0 else 20
            bola.setColorAt(0, color(c, 255, 120))
            bola.setColorAt(0.5, color(c, 255, brillo))
            bola.setColorAt(1, color(c, 255, -40))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(bola))
            p.drawEllipse(QPointF(cx + balanceo * 0.6, cy - 46), 5.5, 5.5)
            # Orejitas
            for lado in (-1, 1):
                g = QRadialGradient(QPointF(cx + lado * 38, cy - 4), 9)
                g.setColorAt(0, QColor(250, 252, 255))
                g.setColorAt(1, QColor(170, 182, 204))
                p.setBrush(QBrush(g))
                p.drawEllipse(QPointF(cx + lado * 37, cy - 2), 6.5, 9)
            # Cuerpo: esfera blanca brillante (sombreado para dar volumen)
            cuerpo = QRadialGradient(QPointF(cx - 12, cy - 16), 52)
            cuerpo.setColorAt(0.0, QColor(255, 255, 255))
            cuerpo.setColorAt(0.55, QColor(232, 238, 248))
            cuerpo.setColorAt(1.0, QColor(160, 174, 200))
            p.setBrush(QBrush(cuerpo))
            p.drawEllipse(QRectF(cx - 35, cy - 33, 70, 66))
            luz = QRadialGradient(QPointF(cx, cy + 30), 30)  # reflejo del color del estado abajo
            luz.setColorAt(0, color(c, 70))
            luz.setColorAt(1, color(c, 0))
            p.setBrush(QBrush(luz))
            p.drawEllipse(QRectF(cx - 35, cy - 33, 70, 66))
            # Cara: visor oscuro
            visor = QLinearGradient(QPointF(cx, cy - 18), QPointF(cx, cy + 14))
            visor.setColorAt(0, QColor(42, 50, 72))
            visor.setColorAt(1, QColor(18, 22, 36))
            p.setBrush(QBrush(visor))
            p.drawRoundedRect(QRectF(cx - 25, cy - 17, 50, 32), 15, 15)
            self._ojos(p, cx, cy, c, t)
            self._boca(p, cx, cy, c, t)
            # Mofletes
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 140, 170, 120))
            p.drawEllipse(QRectF(cx - 30, cy + 9, 9, 5))
            p.drawEllipse(QRectF(cx + 21, cy + 9, 9, 5))
            # Brillo del cuerpo
            p.setBrush(QColor(255, 255, 255, 170))
            p.drawEllipse(QRectF(cx - 24, cy - 29, 16, 8))
            self._extras(p, cx, cy, c, t)

        def _ojos(self, p, cx, cy, c, t):
            e = self.estado
            ahora = time.monotonic()
            if ahora > self.parpadeo_en + 0.14:
                self.parpadeo_en = ahora + random.uniform(2.5, 5.5)
            cerrado = self.parpadeo_en <= ahora <= self.parpadeo_en + 0.14 and e != "silencio"
            mirar = QPointF(3, -3) if e == "pensando" else QPointF(math.sin(t * 0.7) * 1.5, 0)
            tam = 1.18 if e == "escuchando" else 1.0
            for lado in (-1, 1):
                ox, oy = cx + lado * 11 + mirar.x(), cy - 2 + mirar.y()
                if e == "silencio" or cerrado:  # dormido o parpadeando: rayita curva
                    p.setPen(QPen(color(c, 255, 90), 2.4, Qt.SolidLine, Qt.RoundCap))
                    p.setBrush(Qt.NoBrush)
                    p.drawArc(QRectF(ox - 5, oy - 3, 10, 7), 200 * 16, 140 * 16)
                    p.setPen(Qt.NoPen)
                    continue
                g = QRadialGradient(QPointF(ox, oy), 7 * tam)
                g.setColorAt(0, color(c, 255, 140))
                g.setColorAt(0.6, color(c, 255, 60))
                g.setColorAt(1, color(c, 220, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(g))
                p.drawEllipse(QPointF(ox, oy), 5.2 * tam, 6.4 * tam)
                p.setBrush(QColor(255, 255, 255, 235))
                p.drawEllipse(QPointF(ox - 1.6, oy - 2.4), 1.8, 1.8)
                p.drawEllipse(QPointF(ox + 1.8, oy + 1.8), 0.9, 0.9)

        def _boca(self, p, cx, cy, c, t):
            e = self.estado
            if e == "hablando":
                abre = 1.5 + abs(math.sin(t * 11)) * 3.5 + abs(math.sin(t * 7.3)) * 1.5
                p.setPen(Qt.NoPen)
                p.setBrush(color(c, 255, 70))
                p.drawRoundedRect(QRectF(cx - 4.5, cy + 6.5 - abre / 2, 9, abre + 1), 3, 3)
                return
            p.setPen(QPen(color(c, 255, 80), 2, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            if e == "pensando":
                p.drawLine(QPointF(cx - 3, cy + 8), QPointF(cx + 3, cy + 7))
            elif e == "silencio":
                p.drawArc(QRectF(cx - 2.5, cy + 5, 5, 4), 0, 360 * 16)
            else:
                p.drawArc(QRectF(cx - 5, cy + 3, 10, 6), 200 * 16, 140 * 16)  # sonrisa

        def _extras(self, p, cx, cy, c, t):
            e = self.estado
            p.setPen(Qt.NoPen)
            if e == "escuchando":  # ondas que entran por las orejas
                for lado in (-1, 1):
                    for i in range(2):
                        fase = (t * 1.6 + i * 0.5) % 1
                        p.setPen(QPen(color(c, int(220 * (1 - fase)), 60), 2, Qt.SolidLine, Qt.RoundCap))
                        rr = 5 + fase * 9
                        p.setPen(QPen(color(c, int(230 * (1 - fase)), 70), 2.4, Qt.SolidLine, Qt.RoundCap))
                        rect = QRectF(cx + lado * 40 - rr, cy - 2 - rr, 2 * rr, 2 * rr)
                        p.drawArc(rect, (140 if lado < 0 else -40) * 16, 80 * 16)
            elif e == "pensando":  # tres puntitos encima
                for i in range(3):
                    s = (math.sin(t * 5 - i * 0.8) + 1) / 2
                    p.setBrush(color(c, int(120 + 135 * s), 50))
                    p.drawEllipse(QPointF(cx + 18 + i * 8, cy - 40 - s * 3), 2.6, 2.6)
            elif e == "silencio":  # zzz
                p.setPen(color(c, 220, 60))
                f = QFont()
                f.setBold(True)
                for i in range(2):
                    fase = (t * 0.5 + i * 0.5) % 1
                    f.setPixelSize(int(8 + 5 * fase))
                    p.setFont(f)
                    p.setPen(color(c, int(230 * (1 - fase)), 60))
                    p.drawText(QPointF(cx + 22 + fase * 10, cy - 30 - fase * 14), "z")

        def _insignia(self, p, x, y, n):
            """Circulito con el número de avisos pendientes."""
            p.setPen(QPen(QColor(255, 255, 255, 230), 2))
            p.setBrush(QColor(220, 38, 38))
            p.drawEllipse(QPointF(x, y), 11, 11)
            f = QFont()
            f.setPixelSize(12)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255))
            p.drawText(QRectF(x - 11, y - 11, 22, 22), int(Qt.AlignCenter.value), str(n) if n < 10 else "9+")

        def _dibujar_globo(self, p, derecha, arriba):
            f = QFont()
            f.setPixelSize(13)
            p.setFont(f)
            ancho_max = 175
            caja = QFontMetricsF(f).boundingRect(QRectF(0, 0, ancho_max, 400), int(Qt.TextWordWrap.value), self.globo)
            w, h = caja.width() + 22, min(caja.height(), 150) + 16
            rect = QRectF(derecha - w, max(4, arriba), w, h)
            falta = max(0.0, min(1.0, (self.globo_hasta - time.monotonic()) / 0.4))  # se desvanece al final
            camino = QPainterPath()
            camino.addRoundedRect(rect, 12, 12)
            pico = QPainterPath()
            pico.moveTo(rect.right() - 2, rect.top() + 18)
            pico.lineTo(rect.right() + 8, rect.top() + 24)
            pico.lineTo(rect.right() - 2, rect.top() + 30)
            camino = camino.united(pico)
            p.setPen(QPen(QColor(255, 255, 255, int(40 * falta)), 1))
            p.setBrush(QColor(20, 24, 33, int(232 * falta)))
            p.drawPath(camino)
            p.setPen(QColor(239, 239, 239, int(255 * falta)))
            p.drawText(rect.adjusted(11, 8, -11, -8), Qt.TextWordWrap, self.globo)

        # ── ratón ─────────────────────────────────────────────────
        def _en_burbuja(self, pos) -> bool:
            cx = (330 - 12 - self.DIAM / 2) * self.escala
            cy = (170 - 10 - self.DIAM / 2) * self.escala
            return math.hypot(pos.x() - cx, pos.y() - cy) <= (self.DIAM / 2 + 8) * self.escala

        def mousePressEvent(self, ev):
            if ev.button() == Qt.LeftButton and self._en_burbuja(ev.position()):
                self._arrastre = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()
                self._movido = False

        def mouseMoveEvent(self, ev):
            if self._arrastre is not None:
                destino = ev.globalPosition().toPoint() - self._arrastre
                if (destino - self.pos()).manhattanLength() > 3:
                    self._movido = True
                self.move(destino)

        def mouseReleaseEvent(self, ev):
            if self._arrastre is None:
                return
            self._arrastre = None
            if self._movido:
                self._guardar_posicion()
            elif enlace is not None:
                QTimer.singleShot(260, lambda: None if getattr(self, "_doble", False) else enlace.accion("escuchar"))

        def mouseDoubleClickEvent(self, ev):
            if self._en_burbuja(ev.position()) and enlace is not None:
                self._doble = True
                QTimer.singleShot(400, lambda: setattr(self, "_doble", False))
                enlace.accion("panel")

        def contextMenuEvent(self, ev):
            if not self._en_burbuja(ev.pos()):
                return
            menu = QMenu(self)
            for texto, accion in (("Hablar", "escuchar"), ("Escribir una orden", "escribir"), ("Dictar", "dictar"),
                                  ("Silenciar voz", "silenciar"), ("Abrir panel", "panel"),
                                  ("Buscar actualizaciones", "actualizar")):
                a = QAction(texto, menu)
                a.triggered.connect(lambda _=False, n=accion: enlace and enlace.accion(n))
                menu.addAction(a)
            menu.addSeparator()
            ocultar = QAction("Ocultar avatar", menu)
            ocultar.triggered.connect(self.close)
            menu.addAction(ocultar)
            menu.exec(ev.globalPos())

        def mostrar_globo_por_raton(self):
            self.mostrar_globo(f"Jarvis · {self.estado}", 2.0)

        def enterEvent(self, ev):
            if self.avisos:  # al pasar el ratón: lo pendiente; las notificaciones se dan por vistas
                self.mostrar_globo("\n".join(self.avisos), 6.0)
                if enlace is not None:
                    enlace.vistos()
            elif not (self.globo and time.monotonic() < self.globo_hasta):
                self.mostrar_globo_por_raton()

        # ── soltar archivos ───────────────────────────────────────
        def dragEnterEvent(self, ev):
            if ev.mimeData().hasUrls() and any(u.isLocalFile() for u in ev.mimeData().urls()):
                ev.acceptProposedAction()
                self.mostrar_globo("Suéltalo y te digo qué puedo hacer", 3.0)

        def dropEvent(self, ev):
            rutas = [u.toLocalFile() for u in ev.mimeData().urls() if u.isLocalFile()]
            if not rutas or enlace is None:
                return
            ev.acceptProposedAction()
            ruta = rutas[0]
            imagen = Path(ruta).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
            opciones = ([("Describir", "describir"), ("Copiar el texto de la imagen", "texto"), ("Preguntar algo…", "preguntar")]
                        if imagen else [("Resumir", "resumir"), ("Traducir (y copiar)", "traducir"), ("Preguntar algo…", "preguntar")])
            menu = QMenu(self)
            for texto, accion in opciones + [("Mandar al móvil", "movil"), ("Abrir", "abrir")]:
                a = QAction(texto, menu)
                a.triggered.connect(lambda _=False, n=accion: self._usar_archivo(ruta, n))
                menu.addAction(a)
            menu.exec(self.mapToGlobal(ev.position().toPoint()))

        def _usar_archivo(self, ruta, accion):
            pregunta = ""
            if accion == "preguntar":
                from PySide6.QtWidgets import QInputDialog

                pregunta, ok = QInputDialog.getText(self, "Jarvis", f"¿Qué quieres saber de {Path(ruta).name}?")
                if not ok or not pregunta.strip():
                    return
            enlace.archivo(ruta, accion, pregunta)
            self.mostrar_globo(f"{Path(ruta).name}: un momento…", 3.0)

        # ── posición ──────────────────────────────────────────────
        def _restaurar_posicion(self):
            try:
                x, y = json.loads(ruta_posicion.read_text(encoding="utf-8"))["pos"]
                self.move(int(x), int(y))
                return
            except Exception:
                pass
            from PySide6.QtGui import QGuiApplication

            pantalla = QGuiApplication.primaryScreen()
            if pantalla is not None:
                g = pantalla.availableGeometry()
                self.move(g.right() - self.width() - 24, g.bottom() - self.height() - 24)

        def _guardar_posicion(self):
            if ruta_posicion is None:
                return
            try:
                ruta_posicion.write_text(json.dumps({"pos": [self.x(), self.y()]}), encoding="utf-8")
            except OSError:
                pass

    return Burbuja()


def main(argv: list[str] | None = None) -> int:
    import os
    import sys

    ap = argparse.ArgumentParser(description="Avatar flotante de Jarvis")
    ap.add_argument("--datos", default="data")
    ap.add_argument("--puerto", type=int, default=8765)
    ap.add_argument("--escala", type=float, default=1.0)
    ap.add_argument("--capturas", help="guarda un PNG de cada estado en esta carpeta y sale")
    args = ap.parse_args(argv)

    # En Wayland no se puede poner una ventana encima de todo ni elegir su sitio: se usa XWayland.
    if os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY") and "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(True)

    if args.capturas:
        carpeta = Path(args.capturas)
        carpeta.mkdir(parents=True, exist_ok=True)
        v = crear_ventana(None, args.escala)
        v.resize(int(330 * args.escala), int(170 * args.escala))
        for estado in COLORES:
            v.fijar(estado)
            for k in v.mezcla:
                v.mezcla[k] = 1.0 if k == estado else 0.0
            v.globo, v.globo_hasta = (TEXTOS.get(estado, "Las 10:15. ¿Algo más?" if estado == "hablando" else ""), time.monotonic() + 60)
            v.t0 = time.monotonic() - 0.4
            v.grab().save(str(carpeta / f"{estado}.png"))
        return 0

    datos = Path(args.datos)
    enlace = Enlace(args.puerto, datos)
    parar = threading.Event()
    threading.Thread(target=enlace.bucle, args=(parar,), name="burbuja-estado", daemon=True).start()
    ventana = crear_ventana(enlace, args.escala, datos / "burbuja.json")
    ventana.show()
    codigo = app.exec()
    parar.set()
    return codigo


if __name__ == "__main__":
    raise SystemExit(main())
