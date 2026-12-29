"""Interpretación de duraciones y horas en español natural."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

_UNIDADES = {
    "cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12,
    "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17,
    "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiuno": 21, "veintiun": 21,
    "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25,
    "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29,
    "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "noventa": 90,
    "cien": 100,
}


def palabras_a_numeros(texto: str) -> str:
    """'treinta y cinco minutos' → '35 minutos'; 'media hora' → '30 minutos'."""
    texto = re.sub(r"\bmedia hora\b", "30 minutos", texto)
    texto = re.sub(r"\bhora y media\b", "1 hora 30 minutos", texto)
    texto = re.sub(r"\bun cuarto de hora\b", "15 minutos", texto)

    def compuesto(m: re.Match) -> str:
        return str(_UNIDADES[m.group(1)] + _UNIDADES[m.group(2)])

    decenas = "treinta|cuarenta|cincuenta"
    unidades = "uno|una|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve"
    texto = re.sub(rf"\b({decenas}) y ({unidades})\b", compuesto, texto)
    return re.sub(r"\b(" + "|".join(sorted(_UNIDADES, key=len, reverse=True)) + r")\b",
                  lambda m: str(_UNIDADES[m.group(1)]), texto)


def parsear_duracion(texto: str) -> int | None:
    """Segundos totales de frases como '2 horas y 30 minutos' o '90 segundos'."""
    texto = palabras_a_numeros(texto.lower())
    total, encontrado = 0, False
    for patron, factor in ((r"(\d+(?:[.,]\d+)?)\s*h(?:ora)?s?\b", 3600), (r"(\d+(?:[.,]\d+)?)\s*min(?:uto)?s?\b", 60), (r"(\d+)\s*seg(?:undo)?s?\b", 1)):
        m = re.search(patron, texto)
        if m:
            total += int(float(m.group(1).replace(",", ".")) * factor)
            encontrado = True
    if not encontrado:
        m = re.fullmatch(r"\s*(\d+)\s*", texto)
        if m:  # número suelto → minutos
            total, encontrado = int(m.group(1)) * 60, True
    return total if encontrado and total > 0 else None


_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]


def parsear_dia_mes(texto: str) -> tuple[int, int] | None:
    """(día, mes) de '14 de marzo', 'uno de mayo de 1990' o '14/3'."""
    texto = palabras_a_numeros(re.sub(r"\bprimero\b", "1", texto.lower())).replace("setiembre", "septiembre")
    m = re.search(rf"\b(\d{{1,2}}) de ({'|'.join(_MESES)})\b", texto)
    if m:
        dia, mes = int(m.group(1)), _MESES.index(m.group(2)) + 1
    else:
        m = re.search(r"(?<![\d/-])(\d{1,2})[/-](\d{1,2})(?!\d)", texto)
        if not m:
            return None
        dia, mes = int(m.group(1)), int(m.group(2))
    try:
        date(2000, mes, dia)  # bisiesto: admite el 29 de febrero
    except ValueError:
        return None
    return dia, mes


def proximo_aniversario(dia: int, mes: int, hoy: date) -> date:
    """Próxima vez que cae ese día (hoy incluido). El 29 de febrero pasa al 28 si el año no es bisiesto."""
    def en(anio: int) -> date:
        try:
            return date(anio, mes, dia)
        except ValueError:
            return date(anio, 2, 28)

    este = en(hoy.year)
    return este if este >= hoy else en(hoy.year + 1)


def parsear_momento(texto: str, ahora: datetime | None = None) -> datetime | None:
    """
    Momento futuro a partir de:
      'en 10 minutos', 'a las 18:30', 'a las 7 de la tarde',
      'mañana a las 9', 'pasado mañana a las 10 y media', 'el lunes a las 8'.
    """
    ahora = ahora or datetime.now()
    texto = palabras_a_numeros(texto.lower().strip())

    m = re.match(r"^(?:en|dentro de)\s+(.+)$", texto)
    if m:
        segundos = parsear_duracion(m.group(1))
        return ahora + timedelta(seconds=segundos) if segundos else None

    dia = ahora.date()
    explicito = False
    if re.search(r"\bpasado manana\b", texto):
        dia, explicito = dia + timedelta(days=2), True
    elif re.search(r"\bmanana\b", texto) and not re.search(r"de la manana", texto):
        dia, explicito = dia + timedelta(days=1), True
    else:
        from .planificador import DIAS

        for nombre, num in DIAS.items():
            if re.search(rf"\b(?:el )?{nombre}\b", texto):
                delta = (num - ahora.weekday()) % 7 or 7
                dia, explicito = dia + timedelta(days=delta), True
                break

    m = re.search(r"\ba las? (\d{1,2})(?:[:.h ](\d{2}))?(?: y (media|cuarto))?(?: (?:de la|por la) (manana|tarde|noche))?", texto)
    if not m:
        m2 = re.search(r"\b(\d{1,2}):(\d{2})\b", texto)
        if not m2:
            return None
        hora, minuto, extra, franja = int(m2.group(1)), int(m2.group(2)), None, None
    else:
        hora, minuto = int(m.group(1)), int(m.group(2) or 0)
        extra, franja = m.group(3), m.group(4)
    if extra == "media":
        minuto = 30
    elif extra == "cuarto":
        minuto = 15
    if franja in {"tarde", "noche"} and hora < 12:
        hora += 12
    if hora > 23 or minuto > 59:
        return None

    momento = datetime.combine(dia, datetime.min.time()).replace(hour=hora, minute=minuto)
    if momento <= ahora and not explicito:
        # "a las 8" sin más: si ya pasó hoy, a las 20 si encaja, si no mañana.
        if hora < 12 and momento.replace(hour=hora + 12) > ahora and franja is None:
            momento = momento.replace(hour=hora + 12)
        else:
            momento += timedelta(days=1)
    return momento


def describir_duracion(segundos: int) -> str:
    h, resto = divmod(int(segundos), 3600)
    m, s = divmod(resto, 60)
    partes = []
    if h:
        partes.append(f"{h} hora{'s' if h != 1 else ''}")
    if m:
        partes.append(f"{m} minuto{'s' if m != 1 else ''}")
    if s or not partes:
        partes.append(f"{s} segundo{'s' if s != 1 else ''}")
    return " y ".join(partes) if len(partes) <= 2 else f"{partes[0]}, {partes[1]} y {partes[2]}"
