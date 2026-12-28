"""Implementación para Linux (GNOME, KDE, XFCE... con systemd)."""

from __future__ import annotations

import configparser
import logging
import os
import re
import shlex
from pathlib import Path

from .base import NoSoportado, Plataforma, ejecutar, existe, lanzar


# Códigos de tecla de Linux (input-event-codes.h) para ydotool.
_CODIGOS = {"esc": 1, "backspace": 14, "tab": 15, "enter": 28, "ctrl": 29, "shift": 42, "alt": 56, "space": 57,
            "alt_gr": 100, "home": 102, "up": 103, "page_up": 104, "left": 105, "right": 106, "end": 107, "down": 108,
            "page_down": 109, "delete": 111, "cmd": 125, "-": 12, "=": 13, "+": 13, ",": 51, ".": 52, "/": 53, ";": 39}
_CODIGOS.update({str(n): 2 + (n - 1) % 10 for n in range(10)})
_CODIGOS.update({c: 16 + i for i, c in enumerate("qwertyuiop")})
_CODIGOS.update({c: 30 + i for i, c in enumerate("asdfghjkl")})
_CODIGOS.update({c: 44 + i for i, c in enumerate("zxcvbnm")})
_CODIGOS.update({f"f{n}": 58 + n for n in range(1, 11)} | {"f11": 87, "f12": 88})


def codigo_linux(tecla: str) -> int:
    try:
        return _CODIGOS[tecla]
    except KeyError:
        raise NoSoportado(f"No sé pulsar «{tecla}» con ydotool.") from None


def es_wayland() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"


def imagen_negra(ruta: Path) -> bool:
    """¿Es la captura (casi) toda negra? Pasa en Wayland al capturar por X11."""
    try:
        from PIL import Image
    except ImportError:
        return False
    with Image.open(ruta) as img:
        img.thumbnail((64, 64))
        extremos = img.convert("L").getextrema()
    return extremos[1] < 8


def captura_portal(archivo: Path, espera: float = 60) -> Path:
    """Captura con org.freedesktop.portal.Screenshot (jeepney, D-Bus puro Python)."""
    import secrets
    import shutil
    from urllib.parse import unquote, urlparse

    from jeepney import DBusAddress, MatchRule, MessageType, message_bus, new_method_call
    from jeepney.io.blocking import open_dbus_connection

    with open_dbus_connection(bus="SESSION") as conexion:
        token = "jarvis_" + secrets.token_hex(6)
        emisor = conexion.unique_name.lstrip(":").replace(".", "_")
        peticion = f"/org/freedesktop/portal/desktop/request/{emisor}/{token}"
        regla = MatchRule(type="signal", interface="org.freedesktop.portal.Request", member="Response", path=peticion)
        conexion.send_and_get_reply(message_bus.AddMatch(regla))
        with conexion.filter(regla) as cola:
            portal = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop",
                                 interface="org.freedesktop.portal.Screenshot")
            opciones = {"handle_token": ("s", token), "interactive": ("b", False)}
            respuesta = conexion.send_and_get_reply(new_method_call(portal, "Screenshot", "sa{sv}", ("", opciones)))
            if respuesta.header.message_type == MessageType.error:
                raise RuntimeError(f"el portal rechazó la captura: {respuesta.body}")
            senal = conexion.recv_until_filtered(cola, timeout=espera)
    codigo, resultados = senal.body
    if codigo != 0:
        raise PermissionError("captura cancelada o sin permiso del sistema")
    origen = Path(unquote(urlparse(resultados["uri"][1]).path))
    shutil.move(str(origen), archivo)
    return archivo


def apps_de_source_outputs(texto: str, pid_propio: int) -> list[str]:
    """Extrae los programas que graban audio de la salida de ``pactl list source-outputs``."""
    apps: list[str] = []
    for bloque in texto.split("Source Output #")[1:]:
        props: dict[str, str] = {}
        for linea in bloque.splitlines():
            clave, sep, valor = linea.strip().partition(" = ")
            if sep:
                props[clave] = valor.strip().strip('"')
        if props.get("application.process.id") == str(pid_propio):
            continue
        nombre = props.get("application.process.binary") or props.get("application.name") or ""
        if nombre:
            apps.append(nombre.lower())
    return apps


class PlataformaLinux(Plataforma):
    nombre = "linux"

    def abrir(self, objetivo) -> None:
        lanzar(["xdg-open", str(objetivo)])

    @staticmethod
    def _wayland() -> bool:
        return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))

    @staticmethod
    def _gdbus(destino: str, objeto: str, metodo: str, *args: str) -> str | None:
        """Llama a un método D-Bus de la sesión; devuelve la salida en texto (GVariant) o None."""
        if not existe("gdbus"):
            return None
        r = ejecutar(["gdbus", "call", "--session", "--dest", destino, "--object-path", objeto, "--method", metodo, *args],
                     comprobar=False, timeout=3)
        return r.stdout.strip() if r.returncode == 0 else None

    def _window_calls(self, metodo: str, *args: str):
        """Extensión de GNOME «Window Calls»: única forma de ver y mover ventanas Wayland en GNOME."""
        import ast
        import json as _json

        salida = self._gdbus("org.gnome.Shell", "/org/gnome/Shell/Extensions/Windows",
                             f"org.gnome.Shell.Extensions.Windows.{metodo}", *args)
        if salida is None:
            return None
        try:
            valor = ast.literal_eval(salida)
            valor = valor[0] if isinstance(valor, tuple) and valor else valor
            return _json.loads(valor) if isinstance(valor, str) and valor[:1] in "[{" else valor
        except (ValueError, SyntaxError):
            return None

    def listar_ventanas(self) -> list[dict] | None:
        if self._wayland():
            lista = self._window_calls("List")
            if isinstance(lista, list):
                ventanas = []
                for v in lista:
                    if v.get("in_current_workspace") is False:
                        continue
                    d = self._window_calls("Details", str(v["id"])) or {}
                    ventanas.append({"id": f"wc:{v['id']}", "clase": str(v.get("wm_class") or "").lower(),
                                     "titulo": str(d.get("title") or v.get("title") or ""),
                                     "x": int(d.get("x", 0)), "y": int(d.get("y", 0)),
                                     "w": int(d.get("width", 0)), "h": int(d.get("height", 0))})
                return ventanas
        if not existe("wmctrl"):
            return None
        ventanas = []
        for linea in ejecutar(["wmctrl", "-lGx"], comprobar=False, timeout=3).stdout.splitlines():
            partes = linea.split(None, 8)
            if len(partes) < 8 or partes[1] == "-1":  # -1: paneles y escritorio
                continue
            ident, _, x, y, w, h, clase = partes[:7]
            ventanas.append({"id": ident, "clase": clase.split(".")[-1].lower(), "titulo": partes[8] if len(partes) > 8 else "",
                             "x": int(x), "y": int(y), "w": int(w), "h": int(h)})
        return ventanas

    def mover_ventana(self, ident, x: int, y: int, w: int, h: int) -> None:
        if str(ident).startswith("wc:"):
            n = str(ident)[3:]
            self._window_calls("Unmaximize", n)
            self._window_calls("MoveResize", n, str(x), str(y), str(w), str(h))
            self._window_calls("Activate", n)
            return
        if not existe("wmctrl"):
            raise NoSoportado("Para colocar ventanas instala wmctrl: sudo apt install wmctrl")
        ejecutar(["wmctrl", "-ir", str(ident), "-b", "remove,maximized_vert,maximized_horz,fullscreen"], comprobar=False)
        ejecutar(["wmctrl", "-ir", str(ident), "-e", f"0,{x},{y},{w},{h}"], comprobar=False)
        ejecutar(["wmctrl", "-ia", str(ident)], comprobar=False)

    def area_trabajo(self) -> tuple[int, int, int, int] | None:
        if not existe("xprop"):
            return None
        salida = ejecutar(["xprop", "-root", "_NET_WORKAREA"], comprobar=False, timeout=2).stdout
        numeros = [int(n) for n in re.findall(r"\d+", salida.split("=", 1)[-1])[:4]] if "=" in salida else []
        return tuple(numeros) if len(numeros) == 4 else None

    def segundos_inactivo(self) -> float | None:
        if self._wayland():
            # En Wayland, X11 no se entera de tu ratón: se pregunta al escritorio (GNOME o KDE).
            for destino, objeto, metodo in (
                    ("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core", "org.gnome.Mutter.IdleMonitor.GetIdletime"),
                    ("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver.GetSessionIdleTime")):
                salida = self._gdbus(destino, objeto, metodo)
                numeros = re.findall(r"\d+", re.sub(r"uint\d+", "", salida or ""))
                if numeros:
                    return int(numeros[-1]) / 1000
            return None
        # Extensión XScreenSaver de X11 (libXss), sin programas extra; si no, xprintidle.
        try:
            import ctypes
            import ctypes.util

            if not hasattr(self, "_xss"):
                x11 = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11") or "libX11.so.6")
                xss = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Xss") or "libXss.so.1")

                class Info(ctypes.Structure):
                    _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                                ("til_or_since", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("event_mask", ctypes.c_ulong)]

                x11.XOpenDisplay.restype = ctypes.c_void_p
                x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
                xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(Info)
                xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(Info)]
                pantalla = x11.XOpenDisplay(None)
                self._xss = (x11, xss, pantalla, xss.XScreenSaverAllocInfo()) if pantalla else None
            if self._xss:
                x11, xss, pantalla, info = self._xss
                if xss.XScreenSaverQueryInfo(pantalla, x11.XDefaultRootWindow(pantalla), info):
                    return info.contents.idle / 1000
        except Exception:
            self._xss = None
        if existe("xprintidle"):
            try:
                return int(ejecutar(["xprintidle"], comprobar=False, timeout=2).stdout.strip()) / 1000
            except ValueError:
                pass
        return None

    def pantalla_bloqueada(self) -> bool:
        if "true" in (self._gdbus("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver.GetActive") or ""):
            return True
        sesion = os.environ.get("XDG_SESSION_ID")
        if not sesion or not existe("loginctl"):
            return False
        r = ejecutar(["loginctl", "show-session", sesion, "-p", "LockedHint", "--value"], comprobar=False, timeout=3)
        return r.stdout.strip() == "yes"

    def titulo_ventana_activa(self) -> str:
        # X11 (o XWayland). En Wayland puro no hay forma estándar de saberlo.
        try:
            if existe("xdotool"):
                return ejecutar(["xdotool", "getactivewindow", "getwindowname"], comprobar=False, timeout=2).stdout.strip()
            if existe("xprop"):
                ventana = ejecutar(["xprop", "-root", "_NET_ACTIVE_WINDOW"], comprobar=False, timeout=2).stdout.split()[-1]
                salida = ejecutar(["xprop", "-id", ventana, "_NET_WM_NAME"], comprobar=False, timeout=2).stdout
                return salida.split("=", 1)[1].strip().strip('"') if "=" in salida else ""
        except Exception:
            pass
        return ""

    def abrir_url(self, url: str) -> None:
        # Con xdg-open y la salida silenciada, los avisos del navegador (snap, Gtk...) no ensucian la consola.
        if existe("xdg-open"):
            lanzar(["xdg-open", url])
        else:
            super().abrir_url(url)

    def descubrir_apps(self) -> dict[str, str]:
        """Lee los lanzadores .desktop (incluye Flatpak y Snap)."""
        apps: dict[str, str] = {}
        datos = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
        raices = [Path.home() / ".local/share/applications"] + [Path(d) / "applications" for d in datos]
        raices += [Path("/var/lib/flatpak/exports/share/applications"), Path("/var/lib/snapd/desktop/applications")]
        for raiz in raices:
            if not raiz.is_dir():
                continue
            for archivo in raiz.glob("*.desktop"):
                cp = configparser.ConfigParser(interpolation=None, strict=False)
                try:
                    cp.read(archivo, encoding="utf-8")
                    entrada = cp["Desktop Entry"]
                except Exception:
                    continue
                if entrada.get("NoDisplay", "false").lower() == "true" or entrada.get("Type") != "Application":
                    continue
                for clave in ("Name[es]", "Name", "GenericName[es]"):
                    if entrada.get(clave):
                        apps.setdefault(entrada[clave].lower(), str(archivo))
                apps.setdefault(archivo.stem.lower(), str(archivo))
        return apps

    def lanzar_app(self, destino: str) -> None:
        if destino.endswith(".desktop"):
            if existe("gtk-launch"):
                lanzar(["gtk-launch", Path(destino).stem])
                return
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            cp.read(destino, encoding="utf-8")
            exec_ = cp["Desktop Entry"].get("Exec", "")
            args = [a for a in shlex.split(exec_) if not a.startswith("%")]
            lanzar(args)
            return
        lanzar(shlex.split(destino))

    def bloquear(self) -> None:
        for cmd in (
            ["loginctl", "lock-session"],
            ["xdg-screensaver", "lock"],
            ["gnome-screensaver-command", "-l"],
            ["dm-tool", "lock"],
        ):
            if existe(cmd[0]) and ejecutar(cmd, comprobar=False).returncode == 0:
                return
        raise NoSoportado("No encuentro cómo bloquear la sesión en este escritorio.")

    def suspender(self) -> None:
        ejecutar(["systemctl", "suspend"])

    def apagar(self, retraso_s: int) -> None:
        minutos = max(1, round(retraso_s / 60))
        ejecutar(["shutdown", "-h", f"+{minutos}"])

    def reiniciar(self, retraso_s: int) -> None:
        minutos = max(1, round(retraso_s / 60))
        ejecutar(["shutdown", "-r", f"+{minutos}"])

    def cancelar_apagado(self) -> bool:
        return existe("shutdown") and ejecutar(["shutdown", "-c"], comprobar=False).returncode == 0

    def volumen(self, nivel: int) -> None:
        nivel = max(0, min(100, nivel))
        if existe("wpctl"):
            ejecutar(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{nivel / 100:.2f}"])
        elif existe("pactl"):
            ejecutar(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{nivel}%"])
        elif existe("amixer"):
            ejecutar(["amixer", "-q", "sset", "Master", f"{nivel}%"])
        else:
            raise NoSoportado("Instala wpctl, pactl o amixer para controlar el volumen.")

    def subir_volumen(self, pasos: int = 5) -> None:
        if existe("pactl"):
            ejecutar(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"+{pasos * 2}%"])
        else:
            super().subir_volumen(pasos)

    def bajar_volumen(self, pasos: int = 5) -> None:
        if existe("pactl"):
            ejecutar(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"-{pasos * 2}%"])
        else:
            super().bajar_volumen(pasos)

    def silenciar(self) -> None:
        if existe("pactl"):
            ejecutar(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"])
        else:
            super().silenciar()

    def dispositivos_audio(self) -> list[str] | None:
        if not existe("pactl"):
            return None
        res = ejecutar(["pactl", "list", "sinks"], comprobar=False, timeout=5)
        return [linea.split(":", 1)[1].strip() for linea in res.stdout.splitlines() if linea.strip().startswith("Description:")]

    def apps_usando_microfono(self) -> list[str] | None:
        if not existe("pactl"):
            return None
        res = ejecutar(["pactl", "list", "source-outputs"], comprobar=False, timeout=5)
        if res.returncode != 0:
            return None
        return apps_de_source_outputs(res.stdout, os.getpid())

    def multimedia(self, accion: str) -> None:
        if existe("playerctl"):
            ejecutar(["playerctl", {"play_pause": "play-pause", "siguiente": "next", "anterior": "previous"}[accion]])
        else:
            super().multimedia(accion)

    def pulsar_teclas(self, teclas: list[str]) -> None:
        # En Wayland las apps nativas no aceptan teclas simuladas por X11: se usa ydotool.
        if es_wayland() and existe("ydotool"):
            codigos = [codigo_linux(t) for t in teclas]
            ejecutar(["ydotool", "key"] + [f"{c}:1" for c in codigos] + [f"{c}:0" for c in reversed(codigos)])
            return
        super().pulsar_teclas(teclas)

    def enfocar_app(self, nombre: str) -> bool:
        nombre = nombre.lower()
        if existe("xdotool") and not es_wayland():
            for criterio in ("--class", "--name"):
                r = ejecutar(["xdotool", "search", "--onlyvisible", criterio, nombre, "windowactivate"], comprobar=False)
                if r.returncode == 0:
                    return True
        if existe("wmctrl"):
            # wmctrl también llega a las ventanas XWayland (Teams, Chrome, Spotify suelen serlo)
            r = ejecutar(["wmctrl", "-a", nombre], comprobar=False)
            if r.returncode == 0:
                return True
        return False

    def que_suena(self) -> str | None:
        if not existe("playerctl"):
            return None
        estado = ejecutar(["playerctl", "status"], comprobar=False).stdout.strip()
        if estado != "Playing":
            return ""
        return ejecutar(["playerctl", "metadata", "--format", "{{artist}} - {{title}}"], comprobar=False).stdout.strip(" -\n")

    def notificar(self, titulo: str, mensaje: str) -> None:
        if existe("notify-send"):
            ejecutar(["notify-send", "-a", "Jarvis", titulo, mensaje], comprobar=False)
        else:
            super().notificar(titulo, mensaje)

    def captura(self, destino: Path) -> Path:
        """Captura la pantalla completa.

        En Wayland las herramientas de X11 (mss, PIL) devuelven una imagen
        negra, así que se usa el portal de escritorio (xdg-desktop-portal),
        que funciona en GNOME, KDE y wlroots; la primera vez el sistema
        puede pedir permiso. Si una captura sale negra se prueba la siguiente.
        """
        from datetime import datetime

        destino.mkdir(parents=True, exist_ok=True)
        archivo = destino / f"captura_{datetime.now():%Y%m%d_%H%M%S}.png"
        metodos = [("portal", lambda: captura_portal(archivo))]
        if existe("grim"):
            metodos.append(("grim", lambda: ejecutar(["grim", str(archivo)])))
        if existe("gnome-screenshot"):
            metodos.append(("gnome-screenshot", lambda: ejecutar(["gnome-screenshot", "-f", str(archivo)])))
        if existe("spectacle"):
            metodos.append(("spectacle", lambda: ejecutar(["spectacle", "-b", "-n", "-o", str(archivo)])))
        x11 = [("mss", lambda: Plataforma.captura(self, destino))]
        if existe("scrot"):
            x11.append(("scrot", lambda: ejecutar(["scrot", "-o", str(archivo)])))
        metodos = metodos + x11 if es_wayland() else x11 + metodos

        errores = []
        for nombre, metodo in metodos:
            try:
                resultado = metodo()
                ruta = resultado if isinstance(resultado, Path) else archivo
                if not ruta.exists():
                    raise FileNotFoundError("no se generó la imagen")
                if imagen_negra(ruta):
                    ruta.unlink(missing_ok=True)
                    raise ValueError("la imagen sale en negro")
                return ruta
            except Exception as error:
                logging.debug("Captura con %s fallida: %s", nombre, error)
                errores.append(f"{nombre}: {error}")
        raise NoSoportado("No he podido capturar la pantalla (" + "; ".join(errores) + ")")
