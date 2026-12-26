"""Implementación para Linux (GNOME, KDE, XFCE... con systemd)."""

from __future__ import annotations

import configparser
import logging
import os
import shlex
from pathlib import Path

from .base import NoSoportado, Plataforma, ejecutar, existe, lanzar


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
