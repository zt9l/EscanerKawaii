"""Pantallas de las herramientas extra (espías, revisión, cuarentena, etc.)."""
import re
import threading
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
    QScrollArea, QVBoxLayout, QWidget)

import herramientas
import motor


def texto(contenido="", nombre=None):
    etiqueta = QLabel(contenido)
    if nombre:
        etiqueta.setObjectName(nombre)
    etiqueta.setTextFormat(Qt.PlainText)   # nombres del teléfono: nunca como HTML
    etiqueta.setAlignment(Qt.AlignCenter)
    etiqueta.setWordWrap(True)
    return etiqueta


def boton(contenido, accion, suave=False):
    b = QPushButton(contenido)
    if suave:
        b.setObjectName("suave")
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda _=False: accion())
    return b


def cortable(nombre):
    """Deja que los nombres largos pasen a otra línea."""
    return re.sub(r"([/._\-])", "\\1\u200b", nombre)


def tarjeta(emoji, titulo, detalle="", extra=None, barra=None):
    caja = QFrame()
    caja.setObjectName("tarjeta")
    fila = QHBoxLayout(caja)
    fila.addWidget(texto(emoji, "cara"))
    columna = QVBoxLayout()
    for contenido, nombre in ((titulo, "fuerte"), (detalle, None)):
        if contenido:
            etiqueta = texto(contenido, nombre)
            etiqueta.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            etiqueta.setMinimumWidth(1)
            columna.addWidget(etiqueta)
    if barra is not None:
        medidor = QProgressBar()
        medidor.setValue(barra)
        medidor.setTextVisible(False)
        medidor.setMaximumHeight(18)
        columna.addWidget(medidor)
    fila.addLayout(columna, 1)
    if extra is not None:
        fila.addWidget(extra)
    return caja


class PantallasExtra:
    """Se mezcla con la ventana principal."""

    def _botones_inicio(self, dentro):
        self.b_telefono = []      # solo sirven con el teléfono conectado
        grupos = (
            ("Seguridad", (("🕵️ Espías", self.ver_espias, True),
                           ("🛡️ Revisión", self.ver_revision, True),
                           ("📦 Cuarentena", self.ver_cuarentena, False))),
            ("Útiles", (("🧹 Limpieza", self.ver_limpieza, True),
                        ("🔋 Salud", self.ver_salud, True),
                        ("📸 Respaldo", self.ver_respaldo, True))))
        for nombre, botones in grupos:
            dentro.addWidget(texto(nombre, "chico"))
            fila = QHBoxLayout()
            for rotulo, accion, con_telefono in botones:
                b = boton(rotulo, accion)
                b.setObjectName("herr")
                if con_telefono:
                    b.setEnabled(False)
                    self.b_telefono.append(b)
                fila.addWidget(b)
            dentro.addLayout(fila)

    def _pagina_herramienta(self):
        self.p_herr, c = self._pagina()
        self.titulo_herr = texto("", "pastilla")
        self.titulo_herr.setWordWrap(False)
        self.sub_herr = texto("", "pastillita")
        self.sub_herr.setMinimumWidth(460)
        self.area_herr = QScrollArea()
        self.area_herr.setWidgetResizable(True)
        self.fila_herr = QHBoxLayout()
        c.addWidget(self.titulo_herr, alignment=Qt.AlignCenter)
        c.addWidget(self.sub_herr, alignment=Qt.AlignCenter)
        c.addWidget(self.area_herr, 1)
        c.addLayout(self.fila_herr)
        self.elecciones = []          # [(casilla, lo que representa)]
        self.necesitan_eleccion = []  # botones que se activan al marcar algo

    def mostrar_herramienta(self, titulo, sub, widgets, botones=()):
        self.titulo_herr.setText(titulo)
        self.sub_herr.setText(sub)
        contenido = QWidget()
        caja = QVBoxLayout(contenido)
        for w in widgets:
            caja.addWidget(w)
        caja.addStretch()
        self.area_herr.setWidget(contenido)
        contenido.setAutoFillBackground(False)
        self.area_herr.viewport().setAutoFillBackground(False)
        while self.fila_herr.count():
            viejo = self.fila_herr.takeAt(0).widget()
            if viejo:
                viejo.hide()
                viejo.deleteLater()
        self.fila_herr.addStretch()
        for b in (boton("♡ Inicio", self.ir_inicio, suave=True), *botones):
            self.fila_herr.addWidget(b)
        self.fila_herr.addStretch()
        self.paginas.setCurrentWidget(self.p_herr)

    def _casilla(self, rotulo, dato):
        casilla = QCheckBox(rotulo)
        casilla.toggled.connect(self._contar_elecciones)
        self.elecciones.append((casilla, dato))
        return casilla

    def _marcados(self):
        return [dato for casilla, dato in self.elecciones if casilla.isChecked()]

    def _contar_elecciones(self, *_):
        hay = bool(self._marcados())
        for b in self.necesitan_eleccion:
            b.setEnabled(hay)

    def confirmar(self, mensaje, si="Sí ♡"):
        caja = QMessageBox(self)
        caja.setWindowTitle("¿Segurito? (・_・;)")
        caja.setTextFormat(Qt.PlainText)
        caja.setText(mensaje)
        aceptar = caja.addButton(si, QMessageBox.AcceptRole)
        caja.addButton("No, esperar", QMessageBox.RejectRole)
        caja.exec()
        return caja.clickedButton() is aceptar

    # ------------------------------------------------------------ trabajo
    def lanzar(self, titulo, funcion, al_terminar, video=True, cancelable=True):
        """Corre funcion(motor, progreso, diario) sin congelar la ventana."""
        if self.ocupado or not self.serial:
            return
        self.motor = motor.Motor(self.adb, self.serial)
        m = self.motor
        self.tarea_actual = "herramienta"
        self._mostrar_progreso(titulo)
        self.b_cancelar.setVisible(cancelable)
        if video:
            self.video_escaneo.reproducir(*self.videos())
        avanzar, anotar = self.puente.progreso.emit, self.puente.diario.emit
        self._en_hilo(lambda: (al_terminar, funcion(m, avanzar, anotar)),
                      self.puente.hecho)

    def al_hecho(self, par):
        self.ocupado = False
        self.video_escaneo.detener()
        al_terminar, resultado = par
        al_terminar(resultado)

    def _borrar(self, hallazgos, con_copia):
        copias = herramientas if con_copia else None
        self.lanzar("Eliminando 💥 (ง'̀-'́)ง",
                    lambda m, p, d: m.eliminar(hallazgos, p, d, cuarentena=copias),
                    self.mostrar_informe, cancelable=False)

    def mostrar_informe(self, informe):
        tarjetas = [tarjeta("✅" if ok else "✗", cortable(h.ruta), mensaje)
                    for h, ok, mensaje in informe]
        bien = sum(ok for _, ok, _ in informe)
        sin_copia = [h for h, ok, mensaje in informe
                     if not ok and mensaje.startswith("no pude guardar")]
        botones = []
        if sin_copia:
            def forzar():
                if self.confirmar(f"Se van a borrar {len(sin_copia)} SIN copia. "
                                  "No se podrán recuperar.", "Borrar sin copia"):
                    self._borrar(sin_copia, False)
            botones.append(boton("🗑️ Borrar sin copia", forzar))
        self.necesitan_eleccion = []
        self.mostrar_herramienta("¡Listo! ♡", f"Eliminados: {bien} de {len(informe)}",
                                 tarjetas, botones)

    # ------------------------------------------------------------ espías
    def ver_espias(self):
        self.lanzar("🕵️ Buscando apps espía…", herramientas.buscar_espias,
                    self.mostrar_espias)

    def mostrar_espias(self, apps):
        self.elecciones = []
        tarjetas = []
        urgentes = sum(a.nivel == 2 for a in apps)
        if urgentes:
            tarjetas.append(tarjeta(
                "💗", "Antes de borrar",
                "Si crees que alguien te vigila, piensa primero en tu seguridad: quien "
                "puso la app puede darse cuenta."))
        for a in apps:
            partes = []
            if a.poderes:
                partes.append("Puede: " + ", ".join(a.poderes) + ".")
            partes.append("Viene de una tienda oficial." if a.de_tienda
                          else "No viene de una tienda oficial.")
            if a.oculta:
                partes.append("No aparece en tu menú de apps.")
            tarjetas.append(tarjeta(("🟢", "👀", "🚨")[a.nivel], cortable(a.paquete),
                                    " ".join(partes), self._casilla("Elegir", a.paquete)))
        if not apps:
            tarjetas.append(tarjeta("🌷", "No vi apps con esos permisos", ""))
        botones = [boton("✋ Quitar permisos", self.quitar_permisos),
                   boton("🗑️ Desinstalar", self.desinstalar_elegidas)]
        self.necesitan_eleccion = botones
        self._contar_elecciones()
        sub = (f"🚨 {urgentes} para revisar ya · 👀 {sum(a.nivel == 1 for a in apps)} con "
               "ojo.\nTener permisos no prueba que espíen: fíjate en las que no reconozcas.")
        self.mostrar_herramienta("🕵️ Detector de espías", sub, tarjetas, botones)

    def quitar_permisos(self):
        elegidas = self._marcados()
        if not elegidas or not self.confirmar(
                f"Voy a quitarles los permisos a {len(elegidas)} apps. Algunas funciones "
                "de esas apps pueden dejar de andar.", "Sí, quitar ✋"):
            return
        self.lanzar("✋ Quitando permisos…",
                    lambda m, p, d: herramientas.quitar_permisos(m, elegidas, p, d),
                    self.mostrar_permisos, video=False, cancelable=False)

    def mostrar_permisos(self, informe):
        tarjetas = [tarjeta("⚠️" if quedan else "✅", cortable(paquete),
                            "Todavía puede: " + ", ".join(quedan) + ". Quítaselo en los "
                            "ajustes del teléfono." if quedan else "Sin esos permisos.")
                    for paquete, quedan in informe]
        self.necesitan_eleccion = []
        self.mostrar_herramienta("✋ Permisos", "Así quedaron:", tarjetas,
                                 [boton("🕵️ Revisar otra vez", self.ver_espias)])

    def desinstalar_elegidas(self):
        elegidas = self._marcados()
        if not elegidas or not self.confirmar(
                f"Se van a desinstalar {len(elegidas)} apps. Antes guardo una copia en la "
                "Cuarentena (las apps vuelven sin sus datos).", "Sí, desinstalar 🗑️"):
            return
        self._borrar([motor.Hallazgo("app", p, "elegida en el detector de espías", False)
                      for p in elegidas], True)

    # ------------------------------------------------------------ revisión
    def ver_revision(self):
        self.lanzar("🛡️ Revisando tu teléfono…", herramientas.revisar_telefono,
                    self.mostrar_revision, video=False)

    def mostrar_revision(self, lista):
        emojis = {"bien": "✅", "ojo": "⚠️", "mal": "❌"}
        tarjetas = [tarjeta(emojis[e], titulo, cortable(detalle))
                    for e, titulo, detalle in lista]
        pendientes = sum(e != "bien" for e, _, _ in lista)
        self.necesitan_eleccion = []
        self.mostrar_herramienta(
            "🛡️ Revisión del teléfono", f"{pendientes} cosas para mirar", tarjetas,
            [boton("📲 Actualizaciones", lambda: self.abrir("actualizar")),
             boton("🔒 Seguridad", lambda: self.abrir("seguridad"))])

    def abrir(self, cual):
        if not self.serial:
            return
        m = motor.Motor(self.adb, self.serial)

        def tarea():
            try:
                herramientas.abrir_en_telefono(m, cual)
            except Exception:       # si se desconectó, la pantalla de inicio lo dirá
                pass
        threading.Thread(target=tarea, daemon=True).start()
        self.sub_herr.setText("Mira tu teléfono 📲")

    # ------------------------------------------------------------ salud
    def ver_salud(self):
        self.lanzar("🔋 Revisando la salud…", herramientas.salud, self.mostrar_salud,
                    video=False)

    def mostrar_salud(self, lista):
        tarjetas = [tarjeta(emoji, titulo, detalle, barra=pct)
                    for _, emoji, titulo, detalle, pct in lista]
        malas = sum(e != "bien" for e, *_ in lista)
        self.necesitan_eleccion = []
        self.mostrar_herramienta(
            "🔋 Salud del teléfono",
            f"{malas} cosas piden cariño (｡•́︿•̀｡)" if malas else "¡Se ve muy bien! ♡",
            tarjetas, [boton("🔄 Actualizar", self.ver_salud)])

    # ------------------------------------------------------------ cuarentena
    def ver_cuarentena(self):
        self.elecciones = []
        tarjetas = []
        for d in herramientas.listar_cuarentena():
            tipo = "App" if d["tipo"] == "app" else "Archivo"
            tarjetas.append(tarjeta(
                "👾" if d["es_virus"] else "📦", cortable(d["ruta"]),
                f"{tipo} · {d['fecha']} · {motor.peso_bonito(d['peso'])}\n{d['motivo']}",
                self._casilla("Elegir", d)))
        if not tarjetas:
            tarjetas = [tarjeta("📦", "Está vacía",
                                "Aquí llegan las copias de lo que borres.")]
        botones = [boton("↩️ Restaurar", self.restaurar),
                   boton("🔥 Borrar copias", self.borrar_copias)]
        self.necesitan_eleccion = botones
        self._contar_elecciones()
        self.mostrar_herramienta("📦 Cuarentena", "Copias guardadas en esta PC", tarjetas,
                                 botones)

    def restaurar(self):
        elegidos = self._marcados()
        if not elegidos:
            return
        if not self.serial:
            QMessageBox.information(self, "Sin teléfono", "Conecta el teléfono primero.")
            return
        virus = sum(d["es_virus"] for d in elegidos)
        aviso = (f"\n\n⚠ {virus} son VIRUS. Devolverlos puede dañar el teléfono."
                 if virus else "")
        if not self.confirmar(f"Voy a devolver {len(elegidos)} al teléfono.{aviso}",
                              "Sí, devolver ↩️"):
            return
        self.lanzar("↩️ Devolviendo al teléfono…",
                    lambda m, p, d: herramientas.restaurar(m, elegidos, p, d),
                    self.mostrar_restaurado, video=False, cancelable=False)

    def mostrar_restaurado(self, informe):
        tarjetas = [tarjeta("✅" if ok else "✗", cortable(d["ruta"]), mensaje)
                    for d, ok, mensaje in informe]
        self.necesitan_eleccion = []
        self.mostrar_herramienta("↩️ Restaurar", "Así quedó:", tarjetas,
                                 [boton("📦 Cuarentena", self.ver_cuarentena)])

    def borrar_copias(self):
        elegidos = self._marcados()
        if not elegidos or not self.confirmar(
                f"Se van a borrar {len(elegidos)} copias para siempre.", "Sí, borrar 🔥"):
            return
        for d in elegidos:
            herramientas.borrar_copia(d["id"])
        self.ver_cuarentena()

    # ------------------------------------------------------------ limpieza
    def ver_limpieza(self):
        self.lanzar("🧹 Buscando qué limpiar…", herramientas.buscar_sobrantes,
                    self.mostrar_limpieza)

    def mostrar_limpieza(self, lista):
        self.elecciones = []
        self.copiar_antes = QCheckBox("💾 Guardar copia en la PC antes de borrar")
        self.copiar_antes.setChecked(True)
        secciones = {"copia": "👯 Repetidos", "instalador": "📦 Instaladores",
                     "grande": "🐘 Muy grandes"}
        widgets, anterior = [], None
        if lista:
            widgets.append(tarjeta("🧺", "Marca lo que quieras borrar", "",
                                   self.copiar_antes))
        for s in lista:
            if s.categoria != anterior:
                anterior = s.categoria
                widgets.append(texto(secciones[anterior], "grande"))
            widgets.append(tarjeta(
                motor.icono(s.ruta), cortable(s.ruta[len("/sdcard/"):]),
                f"{motor.peso_bonito(s.peso)} · {s.detalle}",
                self._casilla("Borrar", s)))
        if not lista:
            widgets.append(tarjeta("✨", "No encontré nada que limpiar", ""))
        repetidos = boton("☑️ Marcar repetidos", self.marcar_repetidos, suave=True)
        repetidos.setEnabled(any(s.categoria == "copia" for s in lista))
        borrar = boton("🗑️ Borrar", self.borrar_sobrantes)
        self.necesitan_eleccion = [borrar]
        self._contar_elecciones()
        total = sum(s.peso for s in lista)
        self.mostrar_herramienta(
            "🧹 Limpieza", f"{len(lista)} archivos para revisar · "
            f"{motor.peso_bonito(total) if lista else '0 KB'}", widgets,
            [repetidos, borrar])

    def marcar_repetidos(self):
        for casilla, s in self.elecciones:
            if s.categoria == "copia":
                casilla.setChecked(True)

    def borrar_sobrantes(self):
        elegidos = self._marcados()
        if not elegidos:
            return
        con_copia = self.copiar_antes.isChecked()
        peso = motor.peso_bonito(sum(s.peso for s in elegidos))
        aviso = ("Antes guardo una copia en la Cuarentena." if con_copia
                 else "SIN copia: no se podrán recuperar.")
        if not self.confirmar(f"Se van a borrar {len(elegidos)} archivos ({peso}).\n{aviso}",
                              "Sí, borrar 🗑️"):
            return
        self._borrar([motor.Hallazgo("archivo", s.ruta, "limpieza", False)
                      for s in elegidos], con_copia)

    # ------------------------------------------------------------ respaldo
    def carpeta_respaldo(self):
        base = (QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)
                or str(Path.home() / "Pictures"))
        return Path(base) / "Respaldo Kawaii" / herramientas.nombre_seguro(self.modelo)

    def ver_respaldo(self):
        destino = self.carpeta_respaldo()
        if not self.confirmar(
                f"Voy a copiar las fotos y videos del teléfono a:\n{destino}\n\n"
                "No borro nada del teléfono.", "Sí, respaldar 📸"):
            return
        self.lanzar("📸 Respaldando tus fotos…",
                    lambda m, p, d: herramientas.respaldar(m, destino, p, d),
                    self.mostrar_respaldo)

    def mostrar_respaldo(self, r):
        tarjetas = [tarjeta("💾", f"{r['copiadas']} copiadas ahora",
                            motor.peso_bonito(r["peso"]) if r["copiadas"] else ""),
                    tarjeta("🌷", f"{r['ya']} ya estaban guardadas", "")]
        if r["fallidas"]:
            tarjetas.append(tarjeta("⚠️", f"{r['fallidas']} no se pudieron copiar",
                                    "Vuelve a tocar Respaldo para reintentar."))
        tarjetas.append(tarjeta("📁", "Están en", cortable(r["carpeta"])))
        self.necesitan_eleccion = []
        self.mostrar_herramienta(
            "📸 Respaldo", "¡Listo! ♡", tarjetas,
            [boton("📂 Abrir carpeta", lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(r["carpeta"])))])
