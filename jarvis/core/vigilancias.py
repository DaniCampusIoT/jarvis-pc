"""
Vigilancias: avisar cuando baja un precio o cambia una página.

«Avísame si esto baja de 80 euros» (con el enlace copiado) o «avísame
cuando cambie <url>». Cada ``vigilancias.intervalo_minutos`` se descarga la
página; el precio se saca de los datos estructurados de la tienda
(JSON-LD, metaetiquetas), si no, con la IA, y si no, del texto. Se guarda en
``data/vigilancias.json`` con su historial.
"""

from __future__ import annotations

import hashlib
import html as _html
import json
import logging
import re
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

_UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
       "Accept-Language": "es-ES,es;q=0.9"}


@dataclass
class Vigilancia:
    id: str
    url: str
    tipo: str                    # precio | cambio
    descripcion: str = ""
    umbral: float | None = None  # avisar si el precio baja de aquí (sin umbral: cualquier bajada)
    valor: float | None = None
    huella: str = ""
    historial: list = field(default_factory=list)  # [[fecha, precio]]
    creada: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    revisada: str = ""
    avisado: bool = False
    errores: int = 0


# ─────────────────────────────────────────────────────────────────
#  Páginas y precios
# ─────────────────────────────────────────────────────────────────

def descargar(url: str, timeout: float = 20) -> str:
    import urllib.request

    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")


def texto_visible(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", html)
    texto = _html.unescape(re.sub(r"<[^>]+>", " ", html))
    return re.sub(r"\s+", " ", texto).strip()


def numero(texto) -> float | None:
    """'1.299,95 €' / '1,299.95' / 79.9 → float."""
    if isinstance(texto, (int, float)):
        return float(texto)
    m = re.search(r"\d[\d.,\s]*", str(texto))
    if not m:
        return None
    t = m.group(0).replace(" ", "").replace("\u00a0", "").rstrip(".,")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(".", "").replace(",", ".") if len(t.rsplit(",", 1)[1]) <= 2 else t.replace(",", "")
    elif t.count(".") > 1 or (t.count(".") == 1 and len(t.rsplit(".", 1)[1]) == 3):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def _precios_jsonld(dato) -> list[float]:
    salida = []
    if isinstance(dato, list):
        for d in dato:
            salida += _precios_jsonld(d)
    elif isinstance(dato, dict):
        for clave in ("price", "lowPrice"):
            if clave in dato and numero(dato[clave]) is not None:
                salida.append(numero(dato[clave]))
        for clave in ("offers", "@graph", "mainEntity", "itemOffered"):
            if clave in dato:
                salida += _precios_jsonld(dato[clave])
    return salida


def precio_estructurado(html: str) -> float | None:
    for bloque in re.findall(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html):
        try:
            precios = [p for p in _precios_jsonld(json.loads(bloque.strip())) if p > 0]
        except ValueError:
            continue
        if precios:
            return min(precios)
    for patron in (r'<meta[^>]+(?:property|name|itemprop)=["\'](?:product:price:amount|og:price:amount|price)["\'][^>]+content=["\']([^"\']+)',
                   r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name|itemprop)=["\'](?:product:price:amount|og:price:amount|price)["\']',
                   r'itemprop=["\']price["\'][^>]+content=["\']([^"\']+)'):
        m = re.search(patron, html, re.IGNORECASE)
        if m and numero(m.group(1)):
            return numero(m.group(1))
    return None


def precio_en_texto(texto: str) -> float | None:
    m = re.search(r"(\d{1,3}(?:[.\s]\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s?(?:€|eur\b|euros)", texto, re.IGNORECASE)
    if not m:
        m = re.search(r"(?:€|\$|£)\s?(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?)", texto)
    return numero(m.group(1)) if m else None


def precio_de(html: str, agente=None, descripcion: str = "") -> float | None:
    valor = precio_estructurado(html)
    if valor is not None:
        return valor
    texto = texto_visible(html)
    if agente is not None and getattr(agente, "disponible", False):
        respuesta = agente.resumir(texto[:15000], "Devuelve SOLO el precio actual (con descuentos aplicados) de " +
                                   (f"«{descripcion}»" if descripcion else "el producto o servicio principal de la página") +
                                   ", como número con punto decimal (por ejemplo 79.95). Si no hay precio, responde NADA.")
        if respuesta and "NADA" not in respuesta.upper():
            valor = numero(respuesta)
            if valor is not None:
                return valor
    return precio_en_texto(texto)


# ─────────────────────────────────────────────────────────────────
#  Servicio
# ─────────────────────────────────────────────────────────────────

class Vigilante:
    def __init__(self, asistente):
        self.asistente = asistente
        self.aj = asistente.aj
        self.ruta = Path(self.aj.ruta("datos")) / "vigilancias.json"
        self._lock = threading.Lock()
        self._parar = threading.Event()
        try:
            self.lista = [Vigilancia(**d) for d in json.loads(self.ruta.read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            self.lista = []

    def _guardar(self) -> None:
        with self._lock:
            datos = [asdict(v) for v in self.lista]
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")

    def _pagina(self, url: str) -> str:
        try:
            return descargar(url)
        except Exception as error:
            # Algunas tiendas bloquean peticiones sin navegador: se intenta con Chromium si está.
            logging.info("Vigilancia %s: %s; pruebo con el navegador.", url, error)
            from .navegador import Navegador

            return Navegador.del_hilo(self.aj).html(url)

    def anadir(self, url: str, tipo: str, umbral: float | None = None, descripcion: str = "") -> Vigilancia:
        v = Vigilancia(id=uuid.uuid4().hex[:6], url=url, tipo=tipo, umbral=umbral, descripcion=descripcion)
        self.revisar(v, avisar=False)
        if tipo == "precio" and v.valor is None:
            raise ValueError("No encuentro el precio en esa página.")
        with self._lock:
            self.lista.append(v)
        self._guardar()
        return v

    def quitar(self, fragmento: str = "") -> list[Vigilancia]:
        f = fragmento.lower().strip()
        with self._lock:
            fuera = [v for v in self.lista if not f or f in (v.descripcion + " " + v.url).lower() or f == v.id]
            if not f:
                fuera = self.lista[-1:]
            self.lista = [v for v in self.lista if v not in fuera]
        self._guardar()
        return fuera

    def revisar(self, v: Vigilancia, avisar: bool = True) -> None:
        try:
            html = self._pagina(v.url)
        except Exception as error:
            v.errores += 1
            logging.warning("Vigilancia %s: %s", v.url, error)
            if avisar and v.errores == 5:
                self.asistente.notificar(f"No consigo abrir {v.descripcion or v.url} desde hace un rato.", titulo="Vigilancia")
            return
        v.errores = 0
        v.revisada = datetime.now().isoformat(timespec="seconds")
        nombre = v.descripcion or re.sub(r"^https?://(www\.)?", "", v.url)[:50]
        if v.tipo == "precio":
            valor = precio_de(html, getattr(self.asistente, "agente", None), v.descripcion)
            if valor is None:
                return
            anterior = v.valor
            v.valor = valor
            if not v.historial or v.historial[-1][1] != valor:
                v.historial = (v.historial + [[v.revisada, valor]])[-60:]
            if not avisar or anterior is None:
                return
            if v.umbral is not None:
                if valor <= v.umbral and not v.avisado:
                    v.avisado = True
                    self.asistente.notificar(f"¡{nombre} ha bajado a {valor:g} €! (avisabas por debajo de {v.umbral:g}). {v.url}",
                                             titulo="Precio")
                elif valor > v.umbral:
                    v.avisado = False
            elif valor < anterior:
                self.asistente.notificar(f"{nombre} ha bajado de {anterior:g} a {valor:g} €. {v.url}", titulo="Precio")
        else:
            huella = hashlib.sha256(texto_visible(html).encode()).hexdigest()
            if avisar and v.huella and huella != v.huella:
                self.asistente.notificar(f"Ha cambiado {nombre}. {v.url}", titulo="Página vigilada")
            v.huella = huella

    def revisar_todas(self) -> None:
        for v in list(self.lista):
            if self._parar.is_set():
                break
            self.revisar(v)
        self._guardar()

    def iniciar(self) -> None:
        def bucle():
            if self._parar.wait(120):
                return
            while not self._parar.is_set():
                if self.lista:
                    try:
                        self.revisar_todas()
                    except Exception:
                        logging.exception("Vigilancias")
                self._parar.wait(max(15, int(self.aj.get("vigilancias.intervalo_minutos", 60))) * 60)

        threading.Thread(target=bucle, name="vigilancias", daemon=True).start()

    def detener(self) -> None:
        self._parar.set()
