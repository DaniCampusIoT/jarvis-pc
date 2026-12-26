"""
GitHub: notificaciones, pull requests, issues y abrir repositorios.

Usa la sesión del comando ``gh`` si lo tienes (``gh auth login``) o, si no,
un token en ``.env``: ``GITHUB_TOKEN=...`` (token fine-grained con permiso de
lectura de notificaciones/issues/PRs y, para crear issues, escritura de issues).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.request

from ..core.comandos import Resultado, comando

API = "https://api.github.com"


class SinGitHub(RuntimeError):
    pass


def api(ruta: str, metodo: str = "GET", cuerpo: dict | None = None):
    """Llama a la API REST de GitHub con gh (si está logueado) o con GITHUB_TOKEN."""
    token = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
    if token:
        req = urllib.request.Request(API + ruta, method=metodo, data=json.dumps(cuerpo).encode() if cuerpo else None,
                                     headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                              "User-Agent": "JarvisPC", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            datos = r.read()
        return json.loads(datos) if datos else {}
    if shutil.which("gh"):
        args = ["gh", "api", "-X", metodo, ruta]
        r = subprocess.run(args + (["--input", "-"] if cuerpo else []), input=json.dumps(cuerpo) if cuerpo else None,
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            if "auth login" in r.stderr or "not logged" in r.stderr.lower():
                raise SinGitHub()
            raise RuntimeError(r.stderr.strip()[:200])
        return json.loads(r.stdout) if r.stdout.strip() else {}
    raise SinGitHub()


_SIN = "GitHub no está conectado: ejecuta «gh auth login» o pon GITHUB_TOKEN en .env."


def _seguro(funcion):
    def envoltura(ctx, *a, **kw):
        try:
            return funcion(ctx, *a, **kw)
        except SinGitHub:
            return Resultado(_SIN, ok=False)
    envoltura.__wrapped__ = funcion
    envoltura.__signature__ = __import__("inspect").signature(funcion)
    envoltura.__name__ = funcion.__name__
    return envoltura


@comando(
    "github_notificaciones", "Resume las notificaciones sin leer de GitHub.",
    patrones=[r"(notificaciones|avisos|novedades)( de| en)? github", r"(que hay|algo nuevo) en github"],
    categoria="integraciones", ejemplos=["notificaciones de GitHub"], prioridad=78,
)
@_seguro
def github_notificaciones(ctx):
    avisos = api("/notifications?per_page=20")
    if not avisos:
        return "No tienes notificaciones de GitHub."
    motivos = {"review_requested": "te piden revisión", "mention": "te mencionan", "assign": "asignado",
               "author": "tuyo", "comment": "comentario", "ci_activity": "CI", "subscribed": "seguido"}
    partes = [f"{a['repository']['name']}: {a['subject']['title']} ({motivos.get(a['reason'], a['reason'])})" for a in avisos[:6]]
    return f"Tienes {len(avisos)} notificaciones. " + "; ".join(partes) + "."


@comando(
    "github_prs", "Lista mis pull requests abiertas y las que esperan mi revisión en GitHub.",
    patrones=[r"(mis )?(pull requests|prs|pr)( abiert[oa]s| pendientes)?( de| en)? github",
              r"(que )?(prs|pull requests) (tengo|me toca revisar|pendientes)"],
    categoria="integraciones", ejemplos=["mis pull requests de GitHub"], prioridad=78,
)
@_seguro
def github_prs(ctx):
    mias = api("/search/issues?q=is:open+is:pr+author:@me&per_page=10").get("items", [])
    revisar = api("/search/issues?q=is:open+is:pr+review-requested:@me&per_page=10").get("items", [])
    repo = lambda i: i["repository_url"].rsplit("/", 1)[-1]  # noqa: E731
    texto = []
    if revisar:
        texto.append("Te piden revisar: " + "; ".join(f"{repo(i)} #{i['number']} {i['title']}" for i in revisar[:5]))
    if mias:
        texto.append("Tus PR abiertas: " + "; ".join(f"{repo(i)} #{i['number']} {i['title']}" for i in mias[:5]))
    return ". ".join(texto) + "." if texto else "No tienes pull requests pendientes."


@comando(
    "github_issues", "Lista las issues abiertas que tengo asignadas en GitHub, o las de un repositorio.",
    parametros={"repo": "Opcional: repositorio propietario/nombre"},
    patrones=[r"(mis )?issues( abiertas)?( de| en)? github", r"issues (de|del repo) (?P<repo>[\w.-]+/[\w.-]+)"],
    categoria="integraciones", ejemplos=["mis issues de GitHub"], prioridad=78,
)
@_seguro
def github_issues(ctx, repo: str = ""):
    if repo:
        items = [i for i in api(f"/repos/{repo}/issues?state=open&per_page=10") if "pull_request" not in i]
    else:
        items = api("/search/issues?q=is:open+is:issue+assignee:@me&per_page=10").get("items", [])
    if not items:
        return "No hay issues abiertas."
    return "Issues abiertas: " + "; ".join(f"#{i['number']} {i['title']}" for i in items[:8]) + "."


@comando(
    "crear_issue", "Crea una issue en un repositorio de GitHub.",
    parametros={"repo": "Repositorio propietario/nombre", "titulo": "Título", "cuerpo": "Descripción (opcional)"},
    patrones=[r"(crea|abre) (una )?issue en (?P<repo>[\w.-]+/[\w.-]+) (que diga |titulada |sobre )?(?P<titulo>.+)"],
    categoria="integraciones", peligroso=True, prioridad=78,
)
@_seguro
def crear_issue(ctx, repo: str, titulo: str, cuerpo: str = ""):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return Resultado("Dime el repositorio como propietario/nombre.", ok=False)
    issue = api(f"/repos/{repo}/issues", "POST", {"title": titulo, "body": cuerpo})
    return f"Issue #{issue.get('number')} creada en {repo}."


@comando(
    "abrir_github", "Abre GitHub, un repositorio (propietario/nombre) o sus PR/issues en el navegador.",
    parametros={"repo": "Opcional: propietario/nombre", "seccion": {"type": "string", "enum": ["", "pulls", "issues", "actions"]}},
    patrones=[r"abre (el repo(sitorio)? )?(?P<repo>[\w.-]+/[\w.-]+)( en github)?( (?P<seccion>pulls|issues|actions))?",
              r"abre (mi )?github"],
    categoria="integraciones", prioridad=70,
)
def abrir_github(ctx, repo: str = "", seccion: str = ""):
    url = "https://github.com/" + (repo + ("/" + seccion if seccion else "") if repo else "notifications")
    ctx.plataforma.abrir_url(url)
    return f"Abriendo {repo or 'GitHub'}."
