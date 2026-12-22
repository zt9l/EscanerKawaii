"""Herramientas extra: espías, revisión, cuarentena, limpieza, salud y respaldo.

Aquí no hay nada visual; las pantallas están en pantallas.py.
"""
import datetime
import json
import os
import re
import shlex
import shutil
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import motor
from motor import Cancelado, DispositivoPerdido, ErrorEscaneo, nombre_bonito, peso_bonito


# ============================================================ detector de espías
PERMISOS = {
    "android.permission.CAMERA": "usar la cámara",
    "android.permission.RECORD_AUDIO": "usar el micrófono",
    "android.permission.ACCESS_FINE_LOCATION": "ver tu ubicación",
    "android.permission.ACCESS_COARSE_LOCATION": "ver tu ubicación",
    "android.permission.ACCESS_BACKGROUND_LOCATION": "seguir tu ubicación siempre",
    "android.permission.READ_SMS": "leer tus SMS",
    "android.permission.RECEIVE_SMS": "leer tus SMS",
    "android.permission.READ_CONTACTS": "ver tus contactos",
    "android.permission.READ_CALL_LOG": "ver tus llamadas",
}


@dataclass
class AppVigilada:
    paquete: str
    nivel: int        # 2 = revisa ya, 1 = ojo, 0 = normal
    poderes: list
    de_tienda: bool
    oculta: bool


def _componentes(m, ajuste):
    _, valor = m._shell(f"settings get secure {ajuste}")
    return [c for c in valor.split(":") if "/" in c]


def _permisos_de(m, paquete):
    _, info = m._shell(f"dumpsys package {shlex.quote(paquete)}")
    return [p for p in PERMISOS if f"{p}: granted=true" in info]


def _administradoras(m):
    _, politicas = m._shell("dumpsys device_policy")
    return set(re.findall(r"ComponentInfo\{([\w.]+)/", politicas))


def _apps_con_icono(m):
    codigo, salida = m._shell(
        "cmd package query-activities --brief -a android.intent.action.MAIN "
        "-c android.intent.category.LAUNCHER")
    paquetes = set(re.findall(r"^\s*([A-Za-z]\w*(?:\.\w+)+)/\S+\s*$", salida, re.M))
    return paquetes if codigo == 0 and paquetes else None    # None: no se sabe


def buscar_espias(m, progreso, diario):
    progreso(1, "Haciendo la lista de apps…")
    apps = m.listar_apps()
    pantalla = {c.split("/")[0] for c in _componentes(m, "enabled_accessibility_services")}
    oyentes = {c.split("/")[0] for c in _componentes(m, "enabled_notification_listeners")}
    admins = _administradoras(m)
    con_icono = _apps_con_icono(m)
    m.estado.update(revisados=0, total=len(apps))
    diario(f"🕵️ Voy a mirar los permisos de {len(apps)} apps")
    lista = []
    for i, (paquete, instalador) in enumerate(apps.items()):
        progreso(5 + int(95 * i / max(len(apps), 1)), f"Mirando {paquete}")
        tienda = instalador in motor.TIENDAS
        permisos = _permisos_de(m, paquete)
        poderes = []
        if paquete in pantalla:
            poderes.append("controlar la pantalla")
        if paquete in oyentes:
            poderes.append("leer tus notificaciones")
        if paquete in admins:
            poderes.append("administrar el teléfono")
        fuerte = bool(poderes)
        poderes += list(dict.fromkeys(PERMISOS[p] for p in permisos))
        oculta = con_icono is not None and paquete not in con_icono
        escucha_y_sigue = ("usar el micrófono" in poderes
                           and any("ubicación" in p for p in poderes))
        nivel = None
        if not tienda and (fuerte or oculta or escucha_y_sigue):
            nivel = 2
        elif oculta and fuerte:
            nivel = 2
        elif fuerte or (not tienda and permisos):
            nivel = 1
        elif permisos:
            nivel = 0
        if nivel is not None:
            lista.append(AppVigilada(paquete, nivel, poderes, tienda, oculta))
            if nivel == 2:
                diario(f"🚨 Ojo con {paquete}")
        m.estado["revisados"] += 1
    progreso(100, "¡Listo!")
    return sorted(lista, key=lambda a: (-a.nivel, a.paquete))


def quitar_permisos(m, paquetes, progreso, diario):
    """Devuelve [(paquete, lo_que_todavía_puede_hacer)]."""
    informe = []
    m.estado.update(revisados=0, total=len(paquetes))
    for i, paquete in enumerate(paquetes):
        progreso(int(100 * i / len(paquetes)), f"Quitando permisos a {paquete}")
        p = shlex.quote(paquete)
        for permiso in _permisos_de(m, paquete):
            m._shell(f"pm revoke {p} {permiso}")
        m._quitar_accesibilidad(paquete)
        for comp in _componentes(m, "enabled_notification_listeners"):
            if comp.startswith(paquete + "/"):
                m._shell(f"cmd notification disallow_listener {shlex.quote(comp)}")
        quedan = [PERMISOS[x] for x in _permisos_de(m, paquete)]
        for ajuste, nombre in (("enabled_accessibility_services", "controlar la pantalla"),
                               ("enabled_notification_listeners", "leer tus notificaciones")):
            if any(c.startswith(paquete + "/") for c in _componentes(m, ajuste)):
                quedan.append(nombre)
        if paquete in _administradoras(m):
            quedan.append("administrar el teléfono")
        m.verificar_conexion()
        quedan = list(dict.fromkeys(quedan))
        informe.append((paquete, quedan))
        diario(f"{'✗' if quedan else '✅'} {paquete}")
        m.estado["revisados"] += 1
    progreso(100, "¡Listo!")
    return informe


# ========================================================= revisión de seguridad
def _prop(m, nombre):
    return m._shell(f"getprop {nombre}")[1].strip()


def _ajuste(m, espacio, nombre):
    valor = m._shell(f"settings get {espacio} {nombre}")[1].strip()
    return "" if valor == "null" else valor


def revisar_telefono(m, progreso, diario):
    """[(estado, título, explicación)] con estado "bien", "ojo" o "mal"."""
    lista = []
    progreso(10, "Mirando la versión de Android…")
    version = _prop(m, "ro.build.version.release")
    parche = _prop(m, "ro.build.version.security_patch")
    try:
        dias = (datetime.date.today() - datetime.date.fromisoformat(parche)).days
    except ValueError:
        dias = None
    if dias is not None:
        titulo = f"Android {version}, parche de seguridad del {parche}"
        if dias > 365:
            lista.append(("mal", titulo, "Lleva más de un año sin parches. Busca "
                          "actualizaciones; si no hay, ese modelo ya no las recibe."))
        elif dias > 180:
            lista.append(("ojo", titulo, "Tiene más de 6 meses. Busca actualizaciones."))
        else:
            lista.append(("bien", titulo, "Está bastante al día."))

    progreso(30, "¿Se pueden instalar apps de fuera?")
    codigo, salida = m._shell("appops query-op REQUEST_INSTALL_PACKAGES allow")
    if codigo == 0:
        permitidas = [x.strip() for x in salida.splitlines()
                      if re.fullmatch(r"\s*\w+(\.\w+)+\s*", x)]
        if permitidas:
            lista.append(("ojo", "Hay apps que pueden instalar otras apps",
                          ", ".join(permitidas[:6]) + ". Quita el permiso a las que "
                          "no lo necesiten (Ajustes > Instalar apps desconocidas)."))
        else:
            lista.append(("bien", "Instalación desde fuera de la tienda",
                          "Ninguna app tiene ese permiso activado."))

    progreso(50, "Mirando Play Protect…")
    play = _ajuste(m, "global", "package_verifier_user_consent")
    if play == "1":
        lista.append(("bien", "Play Protect", "Está activado."))
    elif play == "-1":
        lista.append(("ojo", "Play Protect está apagado",
                      "Actívalo en Play Store > tu foto > Play Protect."))

    progreso(70, "Mirando el cifrado y el sistema…")
    cifrado = _prop(m, "ro.crypto.state")
    if cifrado == "encrypted":
        lista.append(("bien", "Teléfono cifrado", "Tus datos están protegidos."))
    elif cifrado == "unencrypted":
        lista.append(("mal", "Teléfono sin cifrar", "Actívalo en los ajustes de seguridad."))
    if m._shell("command -v su")[1].strip().startswith("/"):
        lista.append(("mal", "El teléfono parece tener root",
                      "Una app con root puede ver y cambiar todo."))
    if _prop(m, "ro.boot.verifiedbootstate") == "orange":
        lista.append(("ojo", "El arranque está desbloqueado",
                      "Se le puede instalar un sistema modificado."))
    lista.append(("ojo", "Depuración USB encendida",
                  "La necesito para revisar. Apágala cuando termines."))
    m.verificar_conexion()
    progreso(100, "¡Listo!")
    return lista


def abrir_en_telefono(m, cual):
    accion = {"seguridad": "android.settings.SECURITY_SETTINGS",
              "actualizar": "android.settings.SYSTEM_UPDATE_SETTINGS"}[cual]
    m._shell(f"am start -a {accion}")


# ============================================================ salud del teléfono
def salud(m, progreso, diario):
    """[(estado, emoji, título, detalle, porcentaje o None)]."""
    lista = []
    progreso(20, "Preguntando por la batería…")
    _, texto = m._shell("dumpsys battery")
    datos = dict(re.findall(r"^\s*([\w ]+?):\s*(\S+)", texto, re.M))
    if datos.get("level", "").isdigit():
        nivel = int(datos["level"])
        estados = {"2": "cargando", "5": "llena"}
        lista.append(("bien" if nivel > 20 else "ojo", "🔋", f"Batería: {nivel}%",
                      estados.get(datos.get("status"), "sin cargar"), nivel))
    if datos.get("temperature", "").lstrip("-").isdigit():
        grados = int(datos["temperature"]) / 10
        estado = "mal" if grados >= 45 else "ojo" if grados >= 40 else "bien"
        nota = {"bien": "Temperatura normal.", "ojo": "Está tibio: déjalo descansar.",
                "mal": "Está muy caliente: desconéctalo un rato."}[estado]
        lista.append((estado, "🌡️", f"Temperatura: {grados:.0f} °C", nota, None))
    salud_bat = {"2": ("bien", "Android dice que está buena."),
                 "3": ("mal", "Sobrecalentada."), "4": ("mal", "Muerta: cámbiala."),
                 "5": ("mal", "Con exceso de voltaje."), "6": ("mal", "Con fallas."),
                 "7": ("ojo", "Muy fría.")}.get(datos.get("health"))
    if salud_bat:
        lista.append((salud_bat[0], "💗", "Estado de la batería", salud_bat[1], None))

    progreso(50, "Midiendo el espacio…")
    _, texto = m._shell("df -k /data")
    hallado = re.search(r"(\d+)\s+(\d+)\s+(\d+)\s+\d+%", texto)
    if hallado:
        total, usado, libre = (int(x) * 1024 for x in hallado.groups())
        pct = round(100 * usado / max(total, 1))
        estado = "mal" if pct >= 92 else "ojo" if pct >= 80 else "bien"
        detalle = f"Libres {libre / 1e9:.1f} GB de {total / 1e9:.1f} GB."
        if estado != "bien":
            detalle += " Prueba 🧹 Limpieza."
        lista.append((estado, "💾", f"Almacenamiento: {pct}% lleno", detalle, pct))

    progreso(75, "Mirando la memoria…")
    _, texto = m._shell("cat /proc/meminfo")
    mem = dict(re.findall(r"^(\w+):\s+(\d+)", texto, re.M))
    if "MemTotal" in mem and "MemAvailable" in mem:
        total, libre = int(mem["MemTotal"]), int(mem["MemAvailable"])
        pct = round(100 * (total - libre) / max(total, 1))
        lista.append(("ojo" if pct >= 90 else "bien", "🧠", f"Memoria RAM: {pct}% en uso",
                      f"Disponibles {libre / 1e6:.1f} GB de {total / 1e6:.1f} GB.", pct))
    _, texto = m._shell("cat /proc/uptime")
    try:
        dias = float(texto.split()[0]) / 86400
        lista.append(("ojo" if dias > 7 else "bien", "⏰",
                      f"Encendido hace {dias:.0f} días" if dias >= 1
                      else "Encendido hace menos de un día",
                      "Reiniciarlo le puede caer bien." if dias > 7 else "Todo normal.",
                      None))
    except (ValueError, IndexError):
        pass
    if not lista:
        raise ErrorEscaneo("El teléfono no me dio datos de salud. Desbloquéalo e "
                           "inténtalo otra vez.")
    m.verificar_conexion()
    progreso(100, "¡Listo!")
    return lista


# =================================================================== cuarentena
_TABLA = bytes(b ^ 0xA5 for b in range(256))


def carpeta_cuarentena() -> Path:
    ruta = motor.carpeta_datos() / "cuarentena"
    ruta.mkdir(exist_ok=True)
    return ruta


def _revolver(origen, destino):
    """Las copias se guardan revueltas para que no se puedan abrir por accidente."""
    with open(origen, "rb") as entrada, open(destino, "wb") as salida:
        while trozo := entrada.read(1 << 20):
            salida.write(trozo.translate(_TABLA))


def guardar(m, h):
    """Copia a la PC lo que se va a borrar. Devuelve su id, o None si no pudo."""
    remotas = m.rutas_apk(h.ruta) if h.tipo == "app" else [h.ruta]
    if not remotas:
        return None
    ident = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    carpeta = carpeta_cuarentena() / ident
    carpeta.mkdir()
    try:
        peso = 0
        for i, remota in enumerate(remotas):
            crudo = carpeta / f"{i}.tmp"
            codigo, _, _ = m._adb("pull", remota, str(crudo))
            if codigo != 0 or not crudo.is_file():
                raise OSError("no se pudo copiar")
            peso += crudo.stat().st_size
            _revolver(crudo, carpeta / f"{i}.kwc")
            crudo.unlink()
        datos = dict(id=ident, tipo=h.tipo, ruta=h.ruta, motivo=h.motivo,
                     es_virus=h.es_virus, partes=len(remotas), peso=peso,
                     fecha=time.strftime("%d/%m/%Y %H:%M"))
        (carpeta / "datos.json").write_text(json.dumps(datos), encoding="utf-8")
        return ident
    except OSError:
        shutil.rmtree(carpeta, ignore_errors=True)
        m.verificar_conexion()
        return None
    except (Cancelado, DispositivoPerdido):
        shutil.rmtree(carpeta, ignore_errors=True)
        raise


def listar_cuarentena():
    lista = []
    for archivo in carpeta_cuarentena().glob("*/datos.json"):
        try:
            lista.append(json.loads(archivo.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(lista, key=lambda d: d["id"], reverse=True)


def borrar_copia(ident):
    shutil.rmtree(carpeta_cuarentena() / ident, ignore_errors=True)


def _restaurar_uno(m, datos, tmp):
    carpeta = carpeta_cuarentena() / datos["id"]
    ext = ".apk" if datos["tipo"] == "app" else ".bin"
    locales = []
    for i in range(datos["partes"]):
        local = Path(tmp) / f"{datos['id']}_{i}{ext}"
        _revolver(carpeta / f"{i}.kwc", local)
        locales.append(str(local))
    if datos["tipo"] == "app":
        orden = "install" if len(locales) == 1 else "install-multiple"
        codigo, out, err = m._adb(orden, "-r", *locales)
        if codigo == 0 and "Success" in out + err:
            return True, "reinstalada (sin sus datos de antes)"
        return False, "Android no dejó reinstalarla"
    r = shlex.quote(datos["ruta"])
    _, hay = m._shell(f"if [ -e {r} ]; then echo SIGUE; else echo FUERA; fi")
    if hay.endswith("SIGUE"):
        return False, "ya hay un archivo con ese nombre, no lo piso"
    codigo, _, _ = m._adb("push", locales[0], datos["ruta"])
    if codigo == 0:
        m._shell("am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE "
                 f"-d {shlex.quote('file://' + datos['ruta'])}")
        return True, "devuelto a su lugar"
    return False, "Android no dejó devolverlo"


def restaurar(m, elegidos, progreso, diario):
    """elegidos: los datos de la cuarentena. Devuelve [(datos, ok, mensaje)]."""
    informe = []
    m.estado.update(revisados=0, total=len(elegidos))
    with tempfile.TemporaryDirectory(prefix="kawaii_", dir=motor.carpeta_datos()) as tmp:
        for i, datos in enumerate(elegidos):
            progreso(int(100 * i / len(elegidos)), f"Devolviendo {datos['ruta']}")
            try:
                ok, mensaje = _restaurar_uno(m, datos, tmp)
            except OSError:
                ok, mensaje = False, "no pude leer la copia (¿la borró el antivirus de la PC?)"
            m.verificar_conexion()
            if ok:
                borrar_copia(datos["id"])
            diario(f"{'✅' if ok else '✗'} {nombre_bonito(datos['ruta'])}: {mensaje}")
            informe.append((datos, ok, mensaje))
            m.estado["revisados"] += 1
    progreso(100, "¡Listo!")
    return informe


# ===================================================================== limpieza
GRANDE = 100_000_000
EXT_INSTALADOR = {".apk", ".apks", ".apkm", ".xapk"}


@dataclass
class Sobrante:
    categoria: str     # "copia", "instalador" o "grande"
    ruta: str
    peso: int
    detalle: str


def buscar_sobrantes(m, progreso, diario):
    progreso(5, "Mirando tus archivos…")
    # La carpeta Android es de las apps: borrar ahí las puede romper
    todos = [(t, r) for t, r in m.listar_archivos()
             if not r.startswith("/sdcard/Android/") and "/." not in r and "\n" not in r]
    diario(f"🗂️ Encontré {len(todos)} archivos")
    por_tam = {}
    for t, r in todos:
        if t >= 100_000:
            por_tam.setdefault(t, []).append(r)
    candidatos = [(t, r) for t, rutas in por_tam.items() if len(rutas) > 1 for r in rutas]
    total = sum(t for t, _ in candidatos) or 1
    m.estado.update(revisados=0, total=len(candidatos))
    huellas, hecho, i = {}, 0, 0
    diario(f"🔎 Comparando {len(candidatos)} posibles repetidos")
    while i < len(candidatos):
        lote, largo = [], 0
        while i < len(candidatos) and len(lote) < 20 and largo < 3000:
            lote.append(candidatos[i])
            largo += len(candidatos[i][1])
            i += 1
        progreso(10 + int(88 * hecho / total), f"Comparando {nombre_bonito(lote[0][1])}")
        _, salida = m._shell("md5sum " + " ".join(shlex.quote(r) for _, r in lote),
                             limite=900)
        tam_de = {r: t for t, r in lote}
        for linea in salida.splitlines():
            h = re.match(r"([0-9a-f]{32})\s+(.+)$", linea)
            if h and h.group(2) in tam_de:
                huellas.setdefault((tam_de[h.group(2)], h.group(1)), []).append(h.group(2))
        hecho += sum(t for t, _ in lote)
        m.estado["revisados"] += len(lote)

    copias, originales = [], set()
    for (t, _), rutas in huellas.items():
        if len(rutas) < 2:
            continue
        # se queda una: de preferencia la de la cámara, si no la de ruta más corta
        rutas.sort(key=lambda r: (not r.startswith("/sdcard/DCIM/"), len(r), r))
        originales.add(rutas[0])
        copias += [Sobrante("copia", r, t, f"igual a {rutas[0][8:]} (esa se queda)")
                   for r in rutas[1:]]
    listados = originales | {c.ruta for c in copias}
    instaladores = [Sobrante("instalador", r, t, "instalador que quizá ya usaste")
                    for t, r in todos
                    if os.path.splitext(r)[1].lower() in EXT_INSTALADOR and r not in listados]
    listados |= {s.ruta for s in instaladores}
    grandes = [Sobrante("grande", r, t, "ocupa mucho espacio")
               for t, r in todos if t >= GRANDE and r not in listados]
    for grupo in (copias, instaladores, grandes):
        grupo.sort(key=lambda s: -s.peso)
    m.verificar_conexion()
    progreso(100, "¡Listo!")
    return copias[:100] + instaladores[:40] + grandes[:40]


# ============================================================== respaldo de fotos
CARPETAS_FOTOS = ("/sdcard/DCIM/", "/sdcard/Pictures/", "/sdcard/Movies/",
                  "/sdcard/Android/media/com.whatsapp/WhatsApp/Media/")
EXT_FOTOS = set(".jpg .jpeg .png .gif .webp .heic .dng .mp4 .mkv .mov .3gp .webm".split())
RESERVADOS = {"CON", "PRN", "AUX", "NUL",
              *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def nombre_seguro(nombre):
    """Un nombre que Windows acepte y que no pueda salirse de la carpeta."""
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nombre).rstrip(" .")
    if len(nombre) > 100:
        base, ext = os.path.splitext(nombre)
        ext = ext[:12]
        nombre = base[:100 - len(ext)] + ext
    if not nombre:
        return "_"
    if nombre.split(".")[0].upper() in RESERVADOS:
        nombre = "_" + nombre
    return nombre


def _destino_local(destino, remota, tam, usados):
    """(dónde guardarlo, si ya estaba copiado)."""
    local = destino.joinpath(*[nombre_seguro(p) for p in remota[len("/sdcard/"):].split("/")])
    base, ext, n = local.stem, local.suffix, 1
    while True:
        clave = str(local).lower()      # Windows no distingue mayúsculas
        if clave not in usados:
            if not local.exists():
                ya = False
                break
            if local.is_file() and local.stat().st_size == tam:
                ya = True
                break
        n += 1
        local = local.with_name(f"{base} ({n}){ext}")
    usados.add(str(local).lower())
    return local, ya


def respaldar(m, destino, progreso, diario):
    progreso(1, "Buscando tus fotos y videos…")
    fotos = sorted(((t, r) for t, r in m.listar_archivos()
                    if r.startswith(CARPETAS_FOTOS) and "/." not in r
                    and os.path.splitext(r)[1].lower() in EXT_FOTOS),
                   key=lambda x: x[1])
    if not fotos:
        raise ErrorEscaneo("No encontré fotos ni videos. Desbloquea el teléfono e "
                           "inténtalo otra vez.")
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    plan, ya, usados = [], 0, set()
    for tam, remota in fotos:
        local, estaba = _destino_local(destino, remota, tam, usados)
        if estaba:
            ya += 1
        else:
            plan.append((tam, remota, local))
    falta = sum(t for t, _, _ in plan)
    libre = shutil.disk_usage(destino).free
    if plan and falta > libre - 200_000_000:
        raise ErrorEscaneo(f"No hay espacio en la PC: hacen falta {falta / 1e9:.1f} GB "
                           f"y quedan {libre / 1e9:.1f} GB.")
    diario(f"📸 {len(fotos)} en el teléfono; {len(plan)} nuevas para copiar")
    m.estado.update(revisados=0, total=len(plan))
    copiadas = fallidas = hecho = 0
    parcial = destino / "_copiando.tmp"
    try:
        for tam, remota, local in plan:
            progreso(int(100 * hecho / max(falta, 1)),
                     f"Copiando {nombre_bonito(remota)} ({peso_bonito(tam)})")
            codigo, _, _ = m._adb("pull", "-a", remota, str(parcial))
            try:
                if codigo != 0 or parcial.stat().st_size != tam:
                    raise OSError
                local.parent.mkdir(parents=True, exist_ok=True)
                os.replace(parcial, local)
                copiadas += 1
                diario(f"💾 {nombre_bonito(remota)}")
            except OSError:
                m.verificar_conexion()
                fallidas += 1
                diario(f"🙈 No pude copiar {nombre_bonito(remota)}")
            hecho += tam
            m.estado["revisados"] += 1
    finally:
        parcial.unlink(missing_ok=True)
    progreso(100, "¡Listo!")
    return dict(copiadas=copiadas, ya=ya, fallidas=fallidas, carpeta=str(destino),
                peso=falta)
