"""Implementación para Windows 10/11."""

from __future__ import annotations

import os
from pathlib import Path

from .base import Plataforma, ejecutar, lanzar


class PlataformaWindows(Plataforma):
    nombre = "windows"

    def abrir(self, objetivo) -> None:
        os.startfile(str(objetivo))  # type: ignore[attr-defined]

    def descubrir_apps(self) -> dict[str, str]:
        """Accesos directos del menú Inicio (usuario y todos los usuarios)."""
        apps: dict[str, str] = {}
        raices = [
            Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
        ]
        for raiz in raices:
            if not raiz.exists():
                continue
            for acceso in raiz.rglob("*.lnk"):
                nombre = acceso.stem.lower()
                if "uninstall" in nombre or "desinstalar" in nombre:
                    continue
                apps.setdefault(nombre, str(acceso))
        return apps

    def lanzar_app(self, destino: str) -> None:
        if destino.lower().endswith((".lnk", ".url")) or not destino.lower().endswith(".exe"):
            os.startfile(destino)  # type: ignore[attr-defined]
        else:
            lanzar([destino])

    def bloquear(self) -> None:
        import ctypes

        ctypes.windll.user32.LockWorkStation()  # type: ignore[attr-defined]

    def suspender(self) -> None:
        ejecutar(["rundll32.exe", "powrprof.dll,SetSuspendState", "0", "1", "0"])

    def apagar(self, retraso_s: int) -> None:
        ejecutar(["shutdown", "/s", "/t", str(retraso_s)])

    def reiniciar(self, retraso_s: int) -> None:
        ejecutar(["shutdown", "/r", "/t", str(retraso_s)])

    def cancelar_apagado(self) -> bool:
        return ejecutar(["shutdown", "/a"], comprobar=False).returncode == 0

    def volumen(self, nivel: int) -> None:
        try:
            from ctypes import POINTER, cast

            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            dispositivo = AudioUtilities.GetSpeakers()
            interfaz = dispositivo.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            control = cast(interfaz, POINTER(IAudioEndpointVolume))
            control.SetMasterVolumeLevelScalar(max(0, min(100, nivel)) / 100, None)
        except ImportError:
            # Sin pycaw: baja a 0 y sube en pasos de 2 %.
            self.bajar_volumen(50)
            self.subir_volumen(round(nivel / 2))

    def dispositivos_audio(self) -> list[str] | None:
        try:
            from pycaw.pycaw import AudioUtilities

            return [d.FriendlyName for d in AudioUtilities.GetAllDevices() if d.FriendlyName and str(d.state).endswith("Active")]
        except Exception:
            return None

    def apps_usando_microfono(self) -> list[str] | None:
        # Windows anota en el registro qué programas usan el micrófono:
        # LastUsedTimeStop == 0 significa que lo están usando ahora mismo.
        try:
            import winreg
        except ImportError:
            return None
        raiz = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
        propio = os.path.basename(os.sys.executable).lower()
        apps: list[str] = []

        def revisar(ruta: str) -> None:
            try:
                clave = winreg.OpenKey(winreg.HKEY_CURRENT_USER, ruta)
            except OSError:
                return
            with clave:
                i = 0
                while True:
                    try:
                        nombre = winreg.EnumKey(clave, i)
                    except OSError:
                        break
                    i += 1
                    if nombre == "NonPackaged":
                        revisar(ruta + "\\NonPackaged")
                        continue
                    try:
                        with winreg.OpenKey(clave, nombre) as sub:
                            parada, _ = winreg.QueryValueEx(sub, "LastUsedTimeStop")
                    except OSError:
                        continue
                    if parada == 0:
                        app = nombre.split("#")[-1].lower().removesuffix(".exe")
                        if app and app != propio.removesuffix(".exe"):
                            apps.append(app)

        revisar(raiz)
        return apps

    # ── ventanas ──────────────────────────────────────────────────
    def _ventanas(self) -> list[tuple[int, str, str]]:
        """(hwnd, título, proceso) de las ventanas visibles."""
        import ctypes
        from ctypes import wintypes

        import psutil

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        ventanas: list[tuple[int, str, str]] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visitar(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                largo = user32.GetWindowTextLengthW(hwnd)
                if largo:
                    buf = ctypes.create_unicode_buffer(largo + 1)
                    user32.GetWindowTextW(hwnd, buf, largo + 1)
                    pid = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    try:
                        proceso = psutil.Process(pid.value).name().lower().removesuffix(".exe")
                    except psutil.Error:
                        proceso = ""
                    ventanas.append((hwnd, buf.value, proceso))
            return True

        user32.EnumWindows(visitar, 0)
        return ventanas

    def titulo_ventana_activa(self) -> str:
        try:
            import ctypes

            u = ctypes.windll.user32
            h = u.GetForegroundWindow()
            buf = ctypes.create_unicode_buffer(u.GetWindowTextLengthW(h) + 1)
            u.GetWindowTextW(h, buf, len(buf))
            return buf.value
        except Exception:
            return ""

    def enfocar_app(self, nombre: str) -> bool:
        import ctypes

        nombre = nombre.lower()
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        candidatas = [v for v in self._ventanas() if nombre in v[2] or nombre in v[1].lower()]
        if not candidatas:
            return False
        hwnd = candidatas[0][0]
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        # Windows solo deja robar el foco tras una pulsación: un Alt «fantasma» lo desbloquea.
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        return bool(user32.SetForegroundWindow(hwnd))

    def que_suena(self) -> str | None:
        # Spotify muestra «Artista - Canción» como título mientras suena.
        for _, titulo, proceso in self._ventanas():
            if proceso == "spotify":
                return titulo if " - " in titulo else ""
        return None
