"""Calculadora por voz: «raíz cuadrada de 56», «15 por ciento de 80», «3 más 4 por 2», «2 elevado a 10»."""

from __future__ import annotations

import ast
import math
import operator
import re
import unicodedata

from ..core.comandos import Resultado, comando

_NUMEROS = {
    "cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
    "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
    "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "treinta": 30,
    "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100,
    "ciento": 100, "mil": 1000,
}
_FRASES = [  # de español a expresión; el orden importa
    (r"(\d+(?:\.\d+)?) ?(?:%|por ?ciento) (?:de|del) ", r"\1/100*"),
    (r"(?:la )?raiz cuadrada (?:de )?", "sqrt "),
    (r"(?:la )?raiz cubica (?:de )?", "cbrt "),
    (r"(\S+) al cuadrado", r"(\1)**2"),
    (r"(\S+) al cubo", r"(\1)**3"),
    (r"elevado a(?: la)?", "**"),
    (r"(?:el )?seno (?:de )?", "sin "), (r"(?:el )?coseno (?:de )?", "cos "), (r"(?:la )?tangente (?:de )?", "tan "),
    (r"(?:el )?logaritmo neperiano (?:de )?", "ln "), (r"(?:el )?logaritmo (?:de )?", "log "),
    (r"(?:el )?factorial (?:de )?", "factorial "),
    (r"\bmas\b", "+"), (r"\bmenos\b", "-"), (r"\b(?:por|multiplicado por|x)\b", "*"),
    (r"\b(?:entre|dividido (?:por|entre)|partido por)\b", "/"),
    (r"\bpi\b", "pi"),
]
_FUNCIONES = {"sqrt": math.sqrt, "cbrt": lambda x: math.copysign(abs(x) ** (1 / 3), x), "sin": lambda x: math.sin(math.radians(x)),
              "cos": lambda x: math.cos(math.radians(x)), "tan": lambda x: math.tan(math.radians(x)), "log": math.log10,
              "ln": math.log, "factorial": lambda x: math.factorial(int(x)) if x == int(x) and 0 <= x <= 170 else math.nan}
_OPERADORES = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
               ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos}


def a_expresion(texto: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    t = re.sub(r"(\d),(\d)", r"\1.\2", t).replace("¿", "").replace("?", "")
    t = re.sub(r"^(?:cuanto (?:es|son|da)|calcula(?:me)?|calcular|dime|resuelve|y)\s+", "", t).strip(" ?¿.")
    t = re.sub(r"^(?:el|la|los|las)\s+", "", t)
    t = re.sub(r"\b(" + "|".join(sorted(_NUMEROS, key=len, reverse=True)) + r")\b", lambda m: str(_NUMEROS[m.group(1)]), t)
    for patron, cambio in _FRASES:
        t = re.sub(patron, cambio, t)
    # Funciones sin paréntesis: «sqrt 56» → «sqrt(56)»
    t = re.sub(r"\b(sqrt|cbrt|sin|cos|tan|log|ln|factorial) ?(\(?[\d.]+\)?|pi)", r"\1(\2)", t)
    t = t.replace("^", "**").replace("×", "*").replace("÷", "/").strip()
    falta = t.count(")") - t.count("(")  # el texto llega a veces sin el paréntesis del principio
    return "(" * max(0, falta) + t + ")" * max(0, -falta)


def evaluar(expresion: str) -> float:
    def ev(nodo):
        if isinstance(nodo, ast.Expression):
            return ev(nodo.body)
        if isinstance(nodo, ast.Constant) and isinstance(nodo.value, (int, float)):
            return nodo.value
        if isinstance(nodo, ast.Name) and nodo.id == "pi":
            return math.pi
        if isinstance(nodo, ast.BinOp) and type(nodo.op) in _OPERADORES:
            izq, der = ev(nodo.left), ev(nodo.right)
            if isinstance(nodo.op, ast.Pow) and abs(der) > 1000:
                raise ValueError("exponente demasiado grande")
            return _OPERADORES[type(nodo.op)](izq, der)
        if isinstance(nodo, ast.UnaryOp) and type(nodo.op) in _OPERADORES:
            return _OPERADORES[type(nodo.op)](ev(nodo.operand))
        if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name) and nodo.func.id in _FUNCIONES and len(nodo.args) == 1:
            return _FUNCIONES[nodo.func.id](ev(nodo.args[0]))
        raise ValueError("expresión no válida")

    return float(ev(ast.parse(expresion, mode="eval")))


def bonito(valor: float) -> str:
    if math.isnan(valor) or math.isinf(valor):
        raise ValueError("sin resultado")
    if abs(valor) >= 1e15 or (valor and abs(valor) < 1e-6):
        return f"{valor:.6g}".replace(".", ",")
    redondeado = round(valor, max(0, 6 - len(str(int(abs(valor))))))
    entero, _, decimales = f"{redondeado:,.6f}".rstrip("0").rstrip(".").partition(".")
    entero = entero.replace(",", ".")
    return f"{entero},{decimales}" if decimales else entero


@comando(
    "calcular", "Calcula una operación matemática: sumas, porcentajes, potencias, raíces, trigonometría (grados), logaritmos. "
    "Pásale la expresión tal cual (p. ej. 'raiz cuadrada de 56', '15% de 80', '(3+4)*2', '2^10').",
    parametros={"expresion": {"type": "string", "description": "la operación, en palabras o con símbolos"}},
    patrones=[r"(?:cuanto (?:es|son|da)|calcula(?:me)?|calcular|resuelve) (?P<expresion>.*(?:\d|raiz|seno|coseno|tangente|logaritmo|factorial|pi\b).*)",
              r"(?P<expresion>(?:la )?raiz (?:cuadrada|cubica) de .+)"],
    categoria="utilidades", ejemplos=["calcula la raíz cuadrada de 56", "cuánto es el 15% de 80", "cuánto son 3 más 4 por 2"],
    prioridad=60,
)
def calcular(ctx, expresion: str):
    expr = a_expresion(expresion)
    try:
        valor = evaluar(expr)
        resultado = bonito(valor)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, TypeError):
        return Resultado(f"No sé calcular «{expresion}».", ok=False)
    return Resultado(f"{resultado}.", datos={"expresion": expr, "valor": valor})
