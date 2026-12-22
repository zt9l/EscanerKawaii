"""Motor del escáner: habla con el teléfono (adb) y busca virus (ClamAV).

No tiene nada visual; la interfaz está en escaner_kawaii.py.
"""
import glob
import os
import queue
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_ARCHIVO = 2000 * 1024 * 1024      # límite real de ClamAV (~2 GB)
TAM_LOTE = 2 * 1024 * 1024 * 1024     # cuánto se copia a la PC antes de revisar

TIENDAS = {
    "com.android.vending",              # Play Store
    "com.sec.android.app.samsungapps",  # Galaxy Store
    "com.amazon.venezia",
    "com.huawei.appmarket",
    "com.xiaomi.mipicks",
    "com.xiaomi.market",
    "com.heytap.market",
    "com.oppo.market",
    "com.vivo.appstore",
    "org.fdroid.fdroid",
}


# Para el modo rápido
EXT_RIESGO = set(".apk .apks .apkm .xapk .dex .jar .zip .rar .7z .exe .msi .bat .cmd "
                 ".js .vbs .sh .scr .htm .html .pdf .doc .docx .docm .xls .xlsx .xlsm".split())
EXT_MEDIA = set(".jpg .jpeg .png .gif .webp .heic .mp4 .mkv .mov .3gp .webm .mp3 .m4a "
                ".opus .ogg .wav .aac .flac .amr".split())


class DispositivoPerdido(Exception):
    pass


class Cancelado(Exception):
    pass


class ErrorEscaneo(Exception):
    pass


@dataclass
class Hallazgo:
    tipo: str        # "app" o "archivo"
    ruta: str        # paquete de la app o ruta del archivo en el teléfono
    motivo: str
    es_virus: bool


@dataclass
class Resultado:
    virus: list = field(default_factory=list)
    avisos: list = field(default_factory=list)        # sospechosos, no confirmados
    no_revisados: list = field(default_factory=list)
    apps: int = 0
    archivos: int = 0
    notas: list = field(default_factory=list)
    rapido: bool = False


# ---------------------------------------------------------------- utilidades
def carpeta_datos() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    ruta = Path(base) / "EscanerKawaii"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def _buscar(nombre, rutas_extra):
    encontrado = shutil.which(nombre)
    if encontrado:
        return encontrado
    for patron in rutas_extra:
        for ruta in glob.glob(os.path.expandvars(patron), recursive=True):
            if os.path.isfile(ruta):
                return ruta
    return None


def buscar_adb():
    aqui = Path(__file__).resolve().parent
    return os.environ.get("ESCANER_ADB") or _buscar("adb", [
        str(aqui / "platform-tools" / "adb.exe"),
        r"%LOCALAPPDATA%\Microsoft\WinGet\Links\adb.exe",
        r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Google.PlatformTools*\**\adb.exe",
        r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe",
    ])


def buscar_clam(nombre):
    return _buscar(nombre, [
        rf"%ProgramFiles%\ClamAV\{nombre}.exe",
        rf"%ProgramFiles%\ClamAV*\{nombre}.exe",
    ])


def faltantes():
    """Lo que hay que instalar en la PC, con su nombre en winget."""
    lista = []
    if not buscar_adb():
        lista.append("Google.PlatformTools")
    if not (buscar_clam("clamscan") and buscar_clam("freshclam")):
        lista.append("Cisco.ClamAV")
    return lista


def instalar(ids):
    """Instala con winget en una ventana aparte, para que se vea qué pasa."""
    orden = " & ".join(f"winget install -e --id {i}" for i in ids)
    subprocess.Popen(
        f'cmd /c "{orden} & echo. & echo Cuando termine, cierra esta ventana. & pause"',
        creationflags=subprocess.CREATE_NEW_CONSOLE)


def correr(args, cancelar: threading.Event = None, limite=None):
    """Ejecuta un programa y permite cancelarlo mientras corre."""
    if cancelar is not None and cancelar.is_set():
        raise Cancelado()      # aunque las órdenes sean tan rápidas que no se note
    proc = subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL, creationflags=SIN_VENTANA)
    pasado = 0.0
    while True:
        try:
            out, err = proc.communicate(timeout=0.3)
            break
        except subprocess.TimeoutExpired:
            pasado += 0.3
            if cancelar is not None and cancelar.is_set():
                proc.kill()
                proc.communicate()
                raise Cancelado()
            if limite and pasado > limite:
                proc.kill()
                out, err = proc.communicate()
                return 124, out.decode("utf-8", "replace"), "tiempo agotado"
    return (proc.returncode,
            out.decode("utf-8", "replace"),
            err.decode("utf-8", "replace"))


def transmitir(args, cancelar, al_linea, al_latido=None):
    """Ejecuta un programa y entrega su salida línea por línea, en vivo."""
    proc = subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, creationflags=SIN_VENTANA)
    cola = queue.Queue()

    def leer():
        resto = b""
        while True:
            trozo = proc.stdout.read1(65536)
            if not trozo:
                break
            *lineas, resto = re.split(rb"[\r\n]", resto + trozo)
            for linea in lineas:
                cola.put(linea)
        cola.put(resto)
        cola.put(None)

    threading.Thread(target=leer, daemon=True).start()
    ultimas = deque(maxlen=30)
    while True:
        if cancelar.is_set():
            proc.kill()
            proc.wait()
            raise Cancelado()
        if al_latido:
            al_latido()
        try:
            cruda = cola.get(timeout=0.3)
        except queue.Empty:
            continue
        if cruda is None:
            break
        linea = cruda.decode("utf-8", "replace").strip()
        if linea:
            ultimas.append(linea)
            al_linea(linea)
    return proc.wait(), "\n".join(ultimas)


def nombre_bonito(ruta):
    nombre = " ".join(ruta.rsplit("/", 1)[-1].split()) or ruta
    return nombre if len(nombre) <= 60 else nombre[:40] + "…" + nombre[-15:]


def icono(ruta):
    ext = os.path.splitext(ruta)[1].lower()
    for emoji, grupo in (("🖼️", ".jpg .jpeg .png .gif .webp .heic"),
                         ("🎬", ".mp4 .mkv .mov .3gp .webm"),
                         ("🎵", ".mp3 .m4a .opus .ogg .wav .aac"),
                         ("📦", ".apk .zip .rar .7z .xapk")):
        if ext in grupo.split():
            return emoji
    return "📄"


def peso_bonito(bytes_):
    if bytes_ >= 1_000_000:
        return f"{bytes_ / 1_000_000:.1f} MB"
    return f"{max(bytes_ // 1000, 1)} KB"


_servidor_listo = set()


def detectar_telefono(adb):
    """Devuelve (estado, serial, modelo). estado: ok | no_autorizado | ninguno."""
    if not adb:
        return "sin_adb", None, None
    try:
        if adb not in _servidor_listo:
            # Arrancar el servidor sin capturar su salida evita que se "cuelgue"
            subprocess.run([adb, "start-server"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=SIN_VENTANA,
                           timeout=30, check=False)
            _servidor_listo.add(adb)
        _, out, _ = correr([adb, "devices", "-l"], limite=15)
    except (OSError, subprocess.TimeoutExpired):
        return "sin_adb", None, None
    sin_permiso = False
    for linea in out.splitlines()[1:]:
        partes = linea.split()
        if len(partes) < 2:
            continue
        serial, estado = partes[0], partes[1]
        if estado == "device":
            m = re.search(r"model:(\S+)", linea)
            return "ok", serial, (m.group(1).replace("_", " ") if m else serial)
        if estado == "unauthorized":
            sin_permiso = True
    return ("no_autorizado" if sin_permiso else "ninguno"), None, None


# ---------------------------------------------------------------- base de virus
def carpeta_base() -> Path:
    ruta = carpeta_datos() / "base_virus"
    ruta.mkdir(exist_ok=True)
    return ruta


def base_lista() -> bool:
    base = carpeta_base()
    return all(any((base / f"{n}.{ext}").exists() for ext in ("cvd", "cld"))
               for n in ("main", "daily"))


def base_reciente(dias=2) -> bool:
    if not base_lista():
        return False
    fechas = [f.stat().st_mtime for f in carpeta_base().glob("daily.c?d")]
    return bool(fechas) and time.time() - max(fechas) < dias * 86400


def es_riesgoso(ruta) -> bool:
    """Lo que mira el modo rápido: tipos peligrosos y lo descargado."""
    ext = os.path.splitext(ruta)[1].lower()
    return ext in EXT_RIESGO or ("/Download/" in ruta and ext not in EXT_MEDIA)


def actualizar_base(cancelar, progreso, diario):
    """Descarga/actualiza las firmas de ClamAV. Devuelve True si salió bien."""
    freshclam = buscar_clam("freshclam")
    if not freshclam:
        return False
    conf = carpeta_datos() / "freshclam.conf"
    conf.write_text("DatabaseMirror database.clamav.net\n", encoding="utf-8")
    ultimo = [0.0]
    dichas = set()

    def linea(texto):
        m = re.match(r"(daily|main|bytecode)\b.*?(up-to-date|up to date|updated|available)",
                     texto)
        if not m:
            return
        base, estado = m.groups()
        frase = (f"⬇️ Descargando la base «{base}»…" if estado == "available"
                 else f"📗 Base «{base}» al día")
        if frase not in dichas:
            dichas.add(frase)
            diario(frase)

    def latido():
        if time.monotonic() - ultimo[0] < 1:
            return
        ultimo[0] = time.monotonic()
        try:
            total = sum(f.stat().st_size for f in carpeta_base().rglob("*")
                        if f.is_file())
        except OSError:       # freshclam mueve archivos mientras trabaja
            return
        progreso(2, f"📚 Base de virus en la PC: {total / 1_000_000:.0f} MB")

    codigo, _ = transmitir(
        [freshclam, f"--config-file={conf}", f"--datadir={carpeta_base()}"],
        cancelar, linea, latido)
    return codigo == 0


# ---------------------------------------------------------------- el motor
class Motor:
    def __init__(self, adb, serial):
        self.adb = adb
        self.serial = serial      # todo se hace SIEMPRE sobre este mismo teléfono
        self.cancelar = threading.Event()
        # contadores que la ventana lee mientras se trabaja
        self.estado = dict(apps=0, archivos=0, total=0, revisados=0, virus=0)

    # --- adb
    def _adb(self, *args, limite=None):
        return correr([self.adb, "-s", self.serial, *args], self.cancelar, limite)

    def _shell(self, comando, limite=120):
        codigo, out, err = self._adb("shell", comando, limite=limite)
        if codigo != 0:
            self.verificar_conexion()
        return codigo, (out + err).strip()

    def conectado(self) -> bool:
        codigo, out, _ = correr([self.adb, "-s", self.serial, "get-state"], limite=15)
        return codigo == 0 and out.strip() == "device"

    def verificar_conexion(self):
        if not self.conectado():
            raise DispositivoPerdido()

    # --- inventario
    def listar_apps(self):
        """Apps instaladas por la persona: {paquete: instalador}."""
        codigo, out = self._shell("pm list packages -3 -i")
        if codigo != 0:
            raise ErrorEscaneo("No pude leer la lista de apps del teléfono.")
        apps = {}
        for linea in out.splitlines():
            m = re.match(r"package:(\S+)(?:\s+installer=(\S+))?", linea.strip())
            if m:
                apps[m.group(1)] = m.group(2)
        return apps

    def rutas_apk(self, paquete):
        _, out = self._shell(f"pm path {shlex.quote(paquete)}")
        return [l[8:].strip() for l in out.splitlines() if l.startswith("package:")]

    def listar_archivos(self):
        """[(tamaño, ruta)] de todo el almacenamiento compartido."""
        _, out, _ = self._adb(
            "exec-out",
            "find /sdcard/ -type f -exec stat -c '%s|%n' {} + 2>/dev/null",
            limite=900)
        self.verificar_conexion()
        archivos = []
        # Una ruta puede traer saltos de línea: solo se corta antes de "número|/sdcard/"
        for trozo in re.split(r"\n(?=\d+\|/sdcard/)", out.replace("\r\n", "\n")):
            trozo = trozo.rstrip("\n")
            tam, sep, ruta = trozo.partition("|")
            if sep and tam.isdigit():
                archivos.append((int(tam), ruta))
        return archivos

    def revisar_comportamiento(self, apps):
        """Señales sospechosas. NO prueban que una app sea un virus."""
        _, accesibilidad = self._shell(
            "settings get secure enabled_accessibility_services")
        _, notificaciones = self._shell(
            "settings get secure enabled_notification_listeners")
        _, politicas = self._shell("dumpsys device_policy")
        avisos = []
        for paquete, instalador in apps.items():
            razones = []
            if instalador not in TIENDAS:
                razones.append("instalada fuera de una tienda oficial")
            marca = re.escape(paquete) + "/"
            if re.search(rf"(^|:){marca}", accesibilidad):
                razones.append("puede controlar la pantalla (accesibilidad)")
            if re.search(rf"(^|:){marca}", notificaciones):
                razones.append("puede leer tus notificaciones")
            if re.search(rf"ComponentInfo\{{{marca}", politicas):
                razones.append("es administradora del dispositivo")
            # En apps de tienda esos permisos suelen ser normales: no se avisa
            if instalador not in TIENDAS:
                avisos.append(Hallazgo("app", paquete, ", ".join(razones), False))
        return avisos

    # --- escaneo profundo
    def _clamscan(self, carpeta: Path, al_resultado):
        """Revisa una carpeta. Devuelve ({local: firma}, {locales con error})."""
        hallados, con_error = {}, set()

        def linea(texto):
            m = re.search(r"[\\/](f\d{7}[A-Za-z0-9.]*): (.+)$", texto)
            if not m:
                return
            local, respuesta = m.groups()
            if respuesta.endswith(" FOUND"):
                hallados[local] = respuesta[:-6]
                al_resultado(local, hallados[local])
            elif "ERROR" in respuesta or "Can't" in respuesta:
                con_error.add(local)
            else:
                al_resultado(local, None)

        codigo, ultimas = transmitir([
            buscar_clam("clamscan"), f"--database={carpeta_base()}", "--recursive",
            "--no-summary", "--alert-exceeds-max=yes",
            "--max-filesize=2000M", "--max-scansize=2000M",
            "--max-files=100000", "--max-recursion=30", str(carpeta)],
            self.cancelar, linea)
        if codigo not in (0, 1) and not hallados and not con_error:
            raise ErrorEscaneo("ClamAV falló al revisar:\n" + ultimas[-600:])
        return hallados, con_error

    def escanear(self, progreso, diario, rapido=False):
        if not buscar_clam("clamscan"):
            raise ErrorEscaneo("Falta ClamAV (el antivirus). Vuelve al inicio y toca “Instalar lo que falta”.")
        res = Resultado(rapido=rapido)

        if rapido and base_reciente():
            actualizada = True
            diario("⚡ Modo rápido: la base de virus es reciente, no la vuelvo a bajar")
        else:
            progreso(1, "Actualizando la base de virus (la primera vez tarda)…")
            diario("📚 Actualizando la base de virus de ClamAV")
            actualizada = actualizar_base(self.cancelar, progreso, diario)
        if not base_lista():
            raise ErrorEscaneo("No se pudo descargar la base de virus. "
                               "Revisa el internet de la PC e inténtalo otra vez.")
        if not actualizada:
            res.notas.append("No se pudo actualizar la base de virus; "
                             "se usó la que ya estaba en la PC.")
            diario("⚠️ No pude actualizar la base; uso la que ya había")

        progreso(5, "Haciendo inventario del teléfono…")
        diario("🔎 Contando lo que hay en tu teléfono")
        self.verificar_conexion()
        apps = self.listar_apps()
        # el modo rápido solo revisa las apps que no vienen de una tienda
        revisar = [p for p, tienda in apps.items() if not rapido or tienda not in TIENDAS]
        res.apps = self.estado["apps"] = len(revisar)
        diario(f"📱 Encontré {len(apps)} apps que instalaste")
        if rapido:
            diario(f"⚡ Reviso {len(revisar)} que no vienen de una tienda oficial")

        # cola: (tipo, ruta_del_hallazgo, ruta_en_el_teléfono, tamaño)
        cola = []
        for i, paquete in enumerate(revisar):
            progreso(5 + int(4 * i / max(len(revisar), 1)), f"Localizando {paquete}")
            rutas = self.rutas_apk(paquete)
            if not rutas:
                res.no_revisados.append(paquete)
            for apk in rutas:
                _, tam = self._shell(f"stat -c %s {shlex.quote(apk)}")
                cola.append(("app", paquete, apk, int(tam) if tam.isdigit() else 0))
        progreso(9, "Buscando en todas tus carpetas…")
        todos = self.listar_archivos()
        diario(f"🗂️ Encontré {len(todos)} archivos en tu almacenamiento")
        archivos = [a for a in todos if es_riesgoso(a[1])] if rapido else todos
        if rapido:
            diario(f"⚡ Reviso {len(archivos)}: descargas y archivos de riesgo")
        res.archivos = self.estado["archivos"] = len(archivos)
        for tam, ruta in archivos:
            if tam > MAX_ARCHIVO:
                res.no_revisados.append(ruta)
                diario(f"🐘 {nombre_bonito(ruta)} es demasiado grande para revisarlo")
            else:
                cola.append(("archivo", ruta, ruta, tam))

        if not apps and not todos:
            raise ErrorEscaneo("No pude leer nada del teléfono. Desbloquéalo "
                               "e inténtalo otra vez.")
        if not todos:
            res.notas.append("No encontré archivos en el almacenamiento; "
                             "revisa que el teléfono esté desbloqueado.")

        self.estado["total"] = len(cola)
        total = max(sum(t for *_, t in cola), 1)
        copiado = revisado = 0
        encontrados = {}     # (tipo, ruta) -> firma
        analizados = 0
        ultimo_sano = 0.0

        def porcentaje():     # copiar es media barra y analizar la otra media
            return 10 + int(88 * (copiado + revisado) / (2 * total))

        with tempfile.TemporaryDirectory(prefix="kawaii_", dir=carpeta_datos()) as tmp:
            tmp = Path(tmp)
            tope = min(TAM_LOTE, max(shutil.disk_usage(tmp).free // 2, 50_000_000))
            i = 0
            while i < len(cola):
                lote = tmp / f"lote{i}"
                lote.mkdir()
                locales, peso = {}, 0
                while i < len(cola) and (not locales or peso + cola[i][3] <= tope):
                    tipo, clave, remota, tam = cola[i]
                    nombre = clave if tipo == "app" else nombre_bonito(remota)
                    # Nombre local propio: nunca se usa el nombre que trae el teléfono
                    ext = re.sub(r"[^A-Za-z0-9.]", "", Path(remota).suffix)[:8]
                    local = f"f{i:07d}{ext}"
                    progreso(porcentaje(), f"Copiando {nombre} ({peso_bonito(tam)})")
                    diario(f"{icono(remota)} Copiando {nombre} ({peso_bonito(tam)})")
                    codigo, _, _ = self._adb("pull", remota, str(lote / local))
                    if codigo == 0 and (lote / local).exists():
                        locales[local] = ((tipo, clave), nombre, tam)
                    else:
                        self.verificar_conexion()
                        res.no_revisados.append(remota)
                        diario(f"🙈 No me dejaron abrir {nombre}")
                    peso += tam
                    copiado += tam
                    i += 1
                if locales:
                    progreso(porcentaje(), f"Analizando {len(locales)} archivos a fondo…")
                    diario(f"🔬 ClamAV va a examinar {len(locales)} archivos (paciencia)")

                    def al_resultado(local, firma):
                        nonlocal revisado, ultimo_sano
                        if local not in locales:
                            return
                        _, nombre, tam = locales[local]
                        revisado += tam
                        self.estado["revisados"] += 1
                        if firma and not firma.startswith("Heuristics.Limits"):
                            self.estado["virus"] += 1
                            diario(f"👾 ¡BICHITO en {nombre}! ({firma})")
                        elif not firma and time.monotonic() - ultimo_sano > 0.12:
                            ultimo_sano = time.monotonic()
                            diario(f"✅ {nombre} está sanito")
                        progreso(porcentaje(), f"Revisado: {nombre}")

                    hallados, con_error = self._clamscan(lote, al_resultado)
                    for local, (clave, nombre, _) in locales.items():
                        firma = hallados.get(local, "")
                        if firma.startswith("Heuristics.Limits.Exceeded"):
                            res.no_revisados.append(clave[1])
                        elif firma:
                            encontrados[clave] = firma
                        elif not (lote / local).exists():
                            # p. ej. Windows Defender lo borró antes de revisarlo
                            encontrados[clave] = "lo bloqueó el antivirus de tu PC"
                            self.estado["virus"] += 1
                            diario(f"👾 El antivirus de tu PC bloqueó {nombre}")
                        elif local in con_error:
                            res.no_revisados.append(clave[1])
                        else:
                            analizados += 1
                shutil.rmtree(lote, ignore_errors=True)
                diario("🧹 Borré las copias temporales de la PC")

        self.verificar_conexion()
        if cola and not analizados and not encontrados:
            raise ErrorEscaneo("No se pudo revisar ningún archivo, así que no puedo "
                               "decir que esté limpio. Inténtalo otra vez.")
        progreso(99, "Revisando permisos sospechosos…")
        diario("🕵️ Mirando qué apps tienen permisos raros")
        res.virus = [Hallazgo(t, r, f, True) for (t, r), f in encontrados.items()]
        self.estado["virus"] = len(res.virus)
        malas = {h.ruta for h in res.virus}
        res.avisos = [a for a in self.revisar_comportamiento(apps) if a.ruta not in malas]
        res.no_revisados = sorted(set(res.no_revisados))
        progreso(100, "¡Listo!")
        diario("🎀 ¡Terminé de revisar!")
        return res

    # --- eliminación
    def _app_instalada(self, paquete):
        return bool(self.rutas_apk(paquete))

    def _quitar_accesibilidad(self, paquete):
        clave = "enabled_accessibility_services"
        _, actual = self._shell(f"settings get secure {clave}")
        partes = [p for p in actual.split(":") if p and p != "null"]
        quedan = [p for p in partes if not p.startswith(paquete + "/")]
        if quedan != partes:
            if quedan:
                self._shell(f"settings put secure {clave} {shlex.quote(':'.join(quedan))}")
            else:
                self._shell(f"settings delete secure {clave}")

    def _eliminar_app(self, paquete, diario):
        p = shlex.quote(paquete)
        diario(f"✋ Cerrando a la fuerza {paquete}")
        self._shell(f"am force-stop {p}")
        self._quitar_accesibilidad(paquete)
        for comando in (f"pm uninstall {p}", f"pm uninstall --user 0 {p}"):
            diario(f"🗑️ Desinstalando {paquete}")
            self._shell(comando)
            if not self._app_instalada(paquete):
                return True, "desinstalada"
        _, salida = self._shell(f"pm disable-user --user 0 {p}")
        self._shell("am start -a android.settings.SECURITY_SETTINGS")
        pista = ("En el teléfono: Ajustes > Seguridad > Administradores del "
                 "dispositivo, desactívala y vuelve a escanear.")
        if "disabled" in salida:
            return False, "solo se pudo DESACTIVAR, sigue instalada. " + pista
        return False, "se resiste a ser borrada. " + pista

    def _eliminar_archivo(self, ruta, diario):
        r = shlex.quote(ruta)
        diario(f"🗑️ Borrando {nombre_bonito(ruta)}")
        self._shell(f"rm -f -- {r}")
        _, out = self._shell(f"if [ -e {r} ]; then echo SIGUE; else echo FUERA; fi")
        if out.endswith("FUERA"):
            return True, "borrado"
        return False, "Android no permitió borrarlo"

    def eliminar(self, hallazgos, progreso, diario, cuarentena=None):
        """Borra cada hallazgo; con cuarentena, antes guarda una copia en la PC."""
        informe = []
        self.estado.update(revisados=0, total=len(hallazgos))
        for n, h in enumerate(hallazgos):
            progreso(int(100 * n / max(len(hallazgos), 1)), f"Eliminando {h.ruta}")
            self.verificar_conexion()
            copia = None
            if cuarentena:
                diario(f"💾 Guardando copia de {nombre_bonito(h.ruta)}")
                copia = cuarentena.guardar(self, h)
                if not copia and not h.es_virus:
                    # no es un virus confirmado: sin copia no se arriesga
                    informe.append((h, False, "no pude guardar la copia, no lo borré"))
                    diario(f"✗ {nombre_bonito(h.ruta)}: sin copia, no lo borro")
                    self.estado["revisados"] += 1
                    continue
            accion = self._eliminar_app if h.tipo == "app" else self._eliminar_archivo
            ok, mensaje = accion(h.ruta, diario)
            self.verificar_conexion()
            if cuarentena:
                if not ok and copia:
                    cuarentena.borrar_copia(copia)      # sigue en el teléfono
                elif ok:
                    mensaje += " (copia en Cuarentena)" if copia else " (sin copia)"
            diario(f"{'✅' if ok else '✗'} {nombre_bonito(h.ruta)}: "
                   f"{mensaje.split('.')[0]}")
            self.estado["revisados"] += 1
            informe.append((h, ok, mensaje))
        progreso(100, "¡Listo!")
        return informe
