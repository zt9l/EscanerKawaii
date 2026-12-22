"""Escáner Kawaii ♡ — antivirus para un teléfono Android conectado por USB."""
import os
import random
import re
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPixmap, QTransform)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QStackedWidget,
    QVBoxLayout, QWidget)

import herramientas
import motor
from pantallas import PantallasExtra, boton, texto

AQUI = Path(__file__).resolve().parent


def carpeta(nombre, patron):
    """Una carpeta junto al .exe, si tiene lo suyo, manda sobre la de adentro."""
    if getattr(sys, "frozen", False):
        fuera = Path(sys.executable).parent / nombre
        if any(fuera.glob(patron)):
            return fuera
    return AQUI / nombre


VIDEOS = carpeta("videos", "*.mp4")
FONDO = carpeta("imagenes", "fondo.jpg") / "fondo.jpg"
NO_ENCONTRADO = "Grande Ups Dispositivo No Encontrado!"
OWNER = "recaiste"
ENLACE_OWNER = "https://scry.fly/recaiste"

ESTILO = """
QLabel { color: #6b3f69; font-family: 'Comic Sans MS','Comic Neue','Segoe UI';
    font-size: 15px; background: transparent; }
QLabel#titulo { font-size: 27px; font-weight: bold; color: #d6478c; }
QLabel#grande { font-size: 19px; font-weight: bold; }
QLabel#cara { font-size: 36px; color: #d6478c; }
QLabel#chico { font-size: 12px; color: #9a7398; }
QLabel#pastilla { background: rgba(255,255,255,230); border: 2px solid #ffc4de;
    border-radius: 14px; padding: 3px 14px; font-weight: bold; }
QLabel#pastillita { background: rgba(255,255,255,230); border-radius: 11px;
    padding: 2px 12px; font-size: 13px; }
QFrame#panel { background: rgba(255,255,255,225); border: 3px solid #ffc4de;
    border-radius: 24px; }
QPushButton { background: #ff8fc1; color: white; border: 3px solid white;
    border-radius: 17px; padding: 6px 24px; min-height: 22px; font-size: 16px; font-weight: bold;
    font-family: 'Comic Sans MS','Comic Neue','Segoe UI'; }
QPushButton:hover { background: #ff6fae; }
QPushButton:disabled { background: #d9cbd9; }
QPushButton#suave { background: #b9a5f0; }
QPushButton#suave:hover { background: #a58de9; }
QPushButton#suave:disabled { background: #d9cbd9; }
QPushButton#mini { background: #b9a5f0; font-size: 12px; padding: 3px 12px;
    border-radius: 12px; min-height: 18px; }
QPushButton#herr { background: #b9a5f0; font-size: 13px; padding: 3px 8px;
    border-radius: 13px; min-height: 20px; }
QPushButton#herr:hover { background: #a58de9; }
QPushButton#herr:disabled { background: #d9cbd9; }
QLabel#fuerte { font-weight: bold; color: #d6478c; }
QPlainTextEdit { background: rgba(255,255,255,235); border: 3px solid #ffc4de;
    border-radius: 14px; color: #6b3f69; padding: 3px 8px; font-size: 13px;
    font-family: 'Comic Sans MS','Comic Neue','Segoe UI'; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 4px 0; }
QScrollBar::handle:vertical { background: #ffb3d4; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
    height: 0; width: 0; background: none; }
QScrollBar:horizontal { height: 0; }
QScrollArea { background: transparent; border: none; }
QFrame#tarjeta { background: white; border: 3px solid #ffc4de; border-radius: 18px; }
QCheckBox { color: #d6478c; font-weight: bold; font-size: 14px; spacing: 6px; }
QProgressBar { background: white; border: 3px solid #ffc4de; border-radius: 12px;
    min-height: 18px; text-align: center; color: #6b3f69; font-weight: bold; }
QProgressBar::chunk { background: #ff8fc1; border-radius: 8px; }
QMessageBox, QDialog { background: #fff0f7; }
"""

ANIMOS = [
    "(｡•̀ᴗ-)✧ Sigo trabajando, no desconectes el cable",
    "(=^･ω･^=) Es normal que tarde: estoy revisando a fondo",
    "♡ Ve por un juguito, yo me encargo",
    "(ﾉ◕ヮ◕)ﾉ El antivirus está concentradísimo",
]


def videos_de_escaneo():
    """Todos los videos scan*.mp4, en orden (puedes agregar scan7.mp4, etc.)."""
    def numero(ruta):
        m = re.search(r"\d+", ruta.stem)
        return int(m.group()) if m else 0
    return [r.name for r in sorted(VIDEOS.glob("scan*.mp4"), key=numero)]


class Fondo(QWidget):
    """Pinta el fondo de rayitas, olitas y puntitos en cualquier forma de ventana."""
    ESCALA = 0.55

    def __init__(self):
        super().__init__()
        self._cache = None
        self._piezas = None
        imagen = QPixmap(str(FONDO))
        if not imagen.isNull():
            # recortes de la imagen original (736 x 1308)
            fx, fy = imagen.width() / 736, imagen.height() / 1308

            def pieza(x, y, w, h):
                trozo = imagen.copy(QRect(round(x * fx), round(y * fy),
                                          round(w * fx), round(h * fy)))
                return trozo.scaled(round(w * self.ESCALA), round(h * self.ESCALA),
                                    Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self._piezas = (pieza(77, 0, 575, 156),        # borde de arriba
                            pieza(77, 1161, 575, 147),     # borde de abajo
                            pieza(32, 212, 318, 318))      # puntitos

    def _dibujar(self):
        lienzo = QPixmap(self.size())
        p = QPainter(lienzo)
        if self._piezas is None:
            degradado = QLinearGradient(0, 0, self.width(), self.height())
            degradado.setColorAt(0, QColor("#ffe3f1"))
            degradado.setColorAt(1, QColor("#f3e6ff"))
            p.fillRect(lienzo.rect(), degradado)
        else:
            arriba, abajo, puntos = self._piezas
            p.fillRect(lienzo.rect(), QColor("white"))
            p.drawTiledPixmap(QRect(0, arriba.height(), self.width(),
                                    max(self.height() - arriba.height() - abajo.height(), 0)),
                              puntos)
            for borde, y in ((arriba, 0), (abajo, self.height() - abajo.height())):
                espejo = borde.transformed(QTransform().scale(-1, 1))
                ancho = borde.width()
                inicio = (self.width() - ancho) // 2
                for k in range(-(inicio // ancho) - 2, self.width() // ancho + 2):
                    # alternar normal y espejo hace que no se note la unión
                    p.drawPixmap(inicio + k * ancho, y, espejo if k % 2 else borde)
        p.end()
        return lienzo

    def paintEvent(self, _):
        if self._cache is None or self._cache.size() != self.size():
            self._cache = self._dibujar()
        QPainter(self).drawPixmap(0, 0, self._cache)


class VistaVideo(QWidget):
    """Reproduce videos (con audio) en un marco redondeado, en bucle."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(200, 140)
        self.cuadro = None
        self.lista = []      # videos que se pueden reproducir ahora
        self.bolsa = []      # los que faltan por salir en esta vuelta
        self.guardada = []   # videos a los que corresponde la bolsa
        self.actual = None
        self.sink = QVideoSink(self)
        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setVideoOutput(self.sink)
        self.player.setAudioOutput(self.audio)
        self.sink.videoFrameChanged.connect(self._nuevo_cuadro)
        self.player.mediaStatusChanged.connect(self._estado)

    def reproducir(self, *nombres):
        self.lista = [VIDEOS / n for n in nombres if (VIDEOS / n).exists()]
        if self.lista != self.guardada:
            self.guardada, self.bolsa = list(self.lista), []
        self._siguiente()

    def detener(self):
        self.lista = []
        self.player.stop()
        self.player.setSource(QUrl())
        self.cuadro = None

    def _sacar(self):
        """Al azar y sin repetir ninguno hasta que hayan salido todos."""
        if not self.bolsa:
            self.bolsa = random.sample(self.lista, len(self.lista))
            if len(self.bolsa) > 1 and self.bolsa[-1] == self.actual:
                self.bolsa.insert(0, self.bolsa.pop())   # que no salga dos veces seguidas
        self.actual = self.bolsa.pop()
        return self.actual

    def _estado(self, estado):
        if estado == QMediaPlayer.EndOfMedia and self.lista:
            QTimer.singleShot(0, self._siguiente)

    def _siguiente(self):
        if self.lista:
            self.player.setSource(QUrl())
            self.player.setSource(QUrl.fromLocalFile(str(self._sacar())))
            self.player.play()

    def _nuevo_cuadro(self, cuadro):
        imagen = cuadro.toImage()
        if not imagen.isNull():
            self.cuadro = imagen
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if self.cuadro is None:
            if not self.lista:
                p.setPen(QColor("#d6478c"))
                p.setFont(QFont("Segoe UI", 24))
                p.drawText(self.rect(), Qt.AlignCenter, "(づ｡◕‿‿◕｡)づ ♪")
            return
        escala = min((self.width() - 8) / self.cuadro.width(),     # deja sitio
                     (self.height() - 8) / self.cuadro.height())   # para el marco
        w, h = self.cuadro.width() * escala, self.cuadro.height() * escala
        zona = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        borde = QPainterPath()
        borde.addRoundedRect(zona, 24, 24)
        p.setClipPath(borde)
        p.drawImage(zona, self.cuadro)
        p.setClipping(False)
        lapiz = p.pen()
        lapiz.setColor(QColor("#ff8fc1"))
        lapiz.setWidth(5)
        p.setPen(lapiz)
        p.drawPath(borde)


class Puente(QObject):
    """Lleva los avisos de los hilos de trabajo a la ventana."""
    telefono = Signal(str, str, str)
    faltan = Signal(list)
    progreso = Signal(int, str)
    diario = Signal(str)
    escaneado = Signal(object)
    eliminado = Signal(object)
    fallo = Signal(str, str)
    hecho = Signal(object)


class Ventana(PantallasExtra, Fondo):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Escáner Kawaii ♡ versión 6")
        self.setStyleSheet(ESTILO)
        self.setWindowIcon(QIcon(str(AQUI / "imagenes" / "icono.ico")))
        self.vertical = False
        self.rapido = False
        self.inicio_trabajo = self.ultimo_cambio = 0.0
        self.ultima_accion = ""
        self.tarea_actual = ""

        self.adb = motor.buscar_adb()
        self.motor = None
        self.serial = None
        self.modelo = ""
        self.resultado = None
        self.ocupado = False
        self.consultando = False
        self.casillas = []
        self.por_instalar = []

        self.puente = Puente()
        self.puente.telefono.connect(self.al_detectar)
        self.puente.faltan.connect(self.al_faltar)
        self.puente.progreso.connect(self.al_avanzar)
        self.puente.diario.connect(self.al_anotar)
        self.puente.escaneado.connect(self.al_escanear)
        self.puente.eliminado.connect(self.al_eliminar)
        self.puente.fallo.connect(self.al_fallar)
        self.puente.hecho.connect(self.al_hecho)

        self.paginas = QStackedWidget()
        self.paginas.setMaximumWidth(880)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(14, 8, 14, 18)
        arriba = QHBoxLayout()
        arriba.addStretch()
        self.b_forma = boton("↕ Vertical", lambda: self.orientar(not self.vertical))
        self.b_forma.setObjectName("mini")
        arriba.addWidget(self.b_forma)
        caja.addLayout(arriba)
        centro = QHBoxLayout()
        centro.addStretch(1)
        centro.addWidget(self.paginas, 20)
        centro.addStretch(1)
        caja.addLayout(centro, 1)
        self._pagina_inicio()
        self._pagina_escaneo()
        self._pagina_resultados()
        self._pagina_final()
        self._pagina_creditos()
        self._pagina_herramienta()

        self.reloj = QTimer(self)
        self.reloj.timeout.connect(self.consultar)
        self.reloj.start(2000)
        self.tic = QTimer(self)
        self.tic.timeout.connect(self.al_tic)
        self.tic.start(500)
        self.orientar(False)
        self.consultar()

    def orientar(self, vertical):
        """Cambia la ventana entre horizontal y vertical (el fondo se adapta)."""
        self.vertical = vertical
        pantalla = self.screen().availableGeometry()
        ancho, alto = (600, 940) if vertical else (1100, 720)
        ancho = min(ancho, pantalla.width() - 20)
        alto = min(alto, pantalla.height() - 50)
        if self.isMaximized():
            self.showNormal()
        self.resize(ancho, alto)
        self.move(pantalla.x() + (pantalla.width() - ancho) // 2, pantalla.y() + 8)
        self.b_forma.setText("↔ Horizontal" if vertical else "↕ Vertical")

    # ------------------------------------------------------------ páginas
    def _pagina(self):
        w = QWidget()
        caja = QVBoxLayout(w)
        caja.setContentsMargins(4, 0, 4, 0)
        caja.setSpacing(8)
        self.paginas.addWidget(w)
        return w, caja

    def _pagina_inicio(self):
        self.p_inicio, c = self._pagina()
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setMaximumWidth(560)
        dentro = QVBoxLayout(panel)
        dentro.setContentsMargins(24, 14, 24, 14)
        dentro.setSpacing(8)
        dentro.addWidget(texto("✿ Escáner Kawaii ✿", "titulo"))
        self.cara = texto("(｡•́︿•̀｡)", "cara")
        self.estado = texto("Buscando tu teléfono…", "grande")
        self.pista = texto("", "chico")
        for w in (self.cara, self.estado, self.pista):
            dentro.addWidget(w)
        self.b_escanear = boton("🔍 Escaneo profundo ♡", lambda: self.empezar(False))
        self.b_rapido = boton("⚡ Modo rápido", lambda: self.empezar(True), suave=True)
        fila_escaneo = QHBoxLayout()
        fila_escaneo.addStretch()
        for b in (self.b_escanear, self.b_rapido):
            b.setEnabled(False)
            fila_escaneo.addWidget(b)
        fila_escaneo.addStretch()
        dentro.addLayout(fila_escaneo)
        self.b_instalar = boton("⚙ Instalar lo que falta", self.instalar)
        self.b_instalar.hide()
        dentro.addWidget(self.b_instalar, alignment=Qt.AlignCenter)
        dentro.addWidget(texto("Profundo: revisa todo. Rápido: descargas, archivos de "
                               "riesgo y apps de fuera de la tienda.", "chico"))
        self._botones_inicio(dentro)
        if not videos_de_escaneo():
            dentro.addWidget(texto("♡ ¿Quieres videos? Pon scan1.mp4, scan2.mp4… y "
                                   "limpio.mp4 en una carpeta «videos» junto al "
                                   "programa.", "chico"))
        b_creditos = boton("💌 Créditos",
                           lambda: self.paginas.setCurrentWidget(self.p_creditos))
        b_creditos.setObjectName("mini")
        dentro.addWidget(b_creditos, alignment=Qt.AlignCenter)
        fila = QHBoxLayout()
        fila.addStretch(1)
        fila.addWidget(panel, 8)
        fila.addStretch(1)
        c.addStretch()
        c.addLayout(fila)
        c.addStretch()
        self.ahora_inicio = texto("👀 Mirando el puerto USB…", "pastillita")
        self.ahora_inicio.setWordWrap(False)
        c.addWidget(self.ahora_inicio, alignment=Qt.AlignCenter)

    def _pagina_escaneo(self):
        self.p_escaneo, c = self._pagina()
        self.titulo_escaneo = texto("", "pastilla")
        self.contadores = texto("", "pastillita")
        self.titulo_escaneo.setWordWrap(False)
        self.contadores.setWordWrap(False)
        self.video_escaneo = VistaVideo()
        self.barra = QProgressBar()
        self.detalle = texto("", "pastillita")
        self.detalle.setWordWrap(False)
        self.detalle.setMinimumWidth(1)
        self.registro = QPlainTextEdit()         # abajo: lo que va pasando
        self.registro.setReadOnly(True)
        self.registro.setMaximumBlockCount(300)
        self.registro.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.registro.setMinimumHeight(86)
        self.registro.setMaximumHeight(150)
        self.b_cancelar = boton("Cancelar", self.cancelar, suave=True)
        c.addWidget(self.titulo_escaneo, alignment=Qt.AlignCenter)
        c.addWidget(self.contadores, alignment=Qt.AlignCenter)
        c.addWidget(self.video_escaneo, 3)
        c.addWidget(self.barra)
        c.addWidget(self.detalle)
        c.addWidget(self.registro, 1)
        c.addWidget(self.b_cancelar, alignment=Qt.AlignCenter)

    def _pagina_resultados(self):
        self.p_resultados, c = self._pagina()
        self.titulo_res = texto("", "pastilla")
        self.sub_res = texto("", "pastillita")
        self.titulo_res.setWordWrap(False)
        self.sub_res.setWordWrap(False)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.b_borrar = boton("🗑️ Eliminar todo 💥", self.eliminar_todo)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(boton("♡ Inicio", self.ir_inicio, suave=True))
        fila.addWidget(self.b_borrar)
        fila.addStretch()
        c.addWidget(self.titulo_res, alignment=Qt.AlignCenter)
        c.addWidget(self.sub_res, alignment=Qt.AlignCenter)
        c.addWidget(self.area, 1)
        c.addLayout(fila)

    def _pagina_final(self):
        self.p_final, c = self._pagina()
        self.cara_final = texto("", "cara")
        self.titulo_final = texto("", "pastilla")
        self.video_final = VistaVideo()
        self.info_final = texto("", "pastillita")
        self.b_avisos = boton("👀 Ver avisos", lambda: self.mostrar_lista(self.resultado), True)
        c.addStretch()
        c.addWidget(self.cara_final, alignment=Qt.AlignCenter)
        c.addWidget(self.titulo_final)
        c.addWidget(self.video_final, 6)
        c.addWidget(self.info_final)
        c.addStretch()
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(self.b_avisos)
        fila.addWidget(boton("♡ Volver al inicio", self.ir_inicio))
        fila.addStretch()
        c.addLayout(fila)

    def _pagina_creditos(self):
        self.p_creditos, c = self._pagina()
        panel = QFrame()
        panel.setObjectName("panel")
        dentro = QVBoxLayout(panel)
        dentro.setContentsMargins(30, 24, 30, 24)
        dentro.setSpacing(12)
        dentro.addWidget(texto("💌 Créditos", "titulo"))
        dentro.addWidget(texto("(づ￣ ³￣)づ ♡", "cara"))
        dentro.addWidget(texto("Owner del proyecto", "chico"))
        dentro.addWidget(texto(OWNER, "grande"))
        dentro.addWidget(boton("🌐 Visitar scry.fly/recaiste",
                               lambda: QDesktopServices.openUrl(QUrl(ENLACE_OWNER))),
                         alignment=Qt.AlignCenter)
        dentro.addWidget(boton("♡ Volver", self.ir_inicio, suave=True),
                         alignment=Qt.AlignCenter)
        fila = QHBoxLayout()
        fila.addStretch(1)
        fila.addWidget(panel, 6)
        fila.addStretch(1)
        c.addStretch()
        c.addLayout(fila)
        c.addStretch()

    # ------------------------------------------------------------ conexión
    def consultar(self):
        if self.ocupado or self.consultando:
            return
        self.consultando = True

        def tarea():
            try:
                self.adb = self.adb or motor.buscar_adb()
                estado, serial, modelo = motor.detectar_telefono(self.adb)
                self.puente.telefono.emit(estado, serial or "", modelo or "")
                self.puente.faltan.emit(motor.faltantes())
            finally:
                self.consultando = False
        threading.Thread(target=tarea, daemon=True).start()

    def al_faltar(self, lista):
        self.por_instalar = lista
        self.b_instalar.setVisible(bool(lista) and os.name == "nt")

    def instalar(self):
        try:
            motor.instalar(self.por_instalar)
        except OSError as error:
            QMessageBox.warning(self, "No se pudo instalar", str(error))
            return
        self.pista.setText("Se abrió una ventana: acepta lo que pida y espera a que termine.")

    def al_detectar(self, estado, serial, modelo):
        self.serial = serial if estado == "ok" else None
        self.b_escanear.setEnabled(estado == "ok")
        self.b_rapido.setEnabled(estado == "ok")
        for b in self.b_telefono:
            b.setEnabled(estado == "ok")
        if estado == "ok":
            self.modelo = modelo
            self.cara.setText("(ﾉ◕ヮ◕)ﾉ*:･ﾟ✧")
            self.estado.setText(f"Teléfono conectado: {modelo} ♡")
            self.pista.setText("Mantenlo desbloqueado y no desconectes el cable.")
            return
        self.cara.setText("(｡•́︿•̀｡)")
        self.estado.setText(NO_ENCONTRADO)
        self.pista.setText({
            "sin_adb": "Falta ADB en la PC: toca “Instalar lo que falta”.",
            "no_autorizado": "Desbloquea el teléfono y toca “Permitir depuración USB”.",
        }.get(estado, "Conecta el cable USB y activa la Depuración USB (ver README)."))

    # ------------------------------------------------------------ trabajo
    def _en_hilo(self, funcion, senal):
        def tarea():
            try:
                senal.emit(funcion())
            except motor.Cancelado:
                self.puente.fallo.emit("cancelado", "")
            except motor.DispositivoPerdido:
                self.puente.fallo.emit("perdido", "")
            except Exception as error:  # cualquier fallo: nunca decir "limpio"
                self.puente.fallo.emit("error", str(error))
        threading.Thread(target=tarea, daemon=True).start()

    def _mostrar_progreso(self, titulo):
        self.ocupado = True
        self.titulo_escaneo.setText(titulo)
        self.barra.setValue(0)
        self.detalle.setText("Preparando…")
        self.registro.clear()
        self.inicio_trabajo = self.ultimo_cambio = time.monotonic()
        self.paginas.setCurrentWidget(self.p_escaneo)

    def _transcurrido(self):
        s = int(time.monotonic() - self.inicio_trabajo)
        return f"{s // 60:02d}:{s % 60:02d}"

    def al_anotar(self, linea):
        self.ultimo_cambio = time.monotonic()
        self.registro.appendPlainText(f"[{self._transcurrido()}] {linea}")
        barra = self.registro.verticalScrollBar()
        barra.setValue(barra.maximum())
        self.registro.horizontalScrollBar().setValue(0)

    def al_tic(self):
        if not self.ocupado:
            puntitos = "." * (int(time.monotonic() * 2) % 4)
            self.ahora_inicio.setText(
                "✨ ¡Todo listo! Elige escaneo profundo o rápido" if self.serial
                else f"👀 Mirando el puerto USB{puntitos}")
            return
        e = self.motor.estado
        if self.tarea_actual == "escanear":
            self.contadores.setText(
                ("⚡ rápido   " if self.rapido else "")
                + f"⏱ {self._transcurrido()}   📱 {e['apps']} apps   "
                f"📄 {e['revisados']}/{e['total']} revisados   👾 {e['virus']}")
        elif self.tarea_actual == "eliminar":
            self.contadores.setText(
                f"⏱ {self._transcurrido()}   💥 {e['revisados']}/{e['total']} atendidos")
        else:
            self.contadores.setText(
                f"⏱ {self._transcurrido()}"
                + (f"   ✨ {e['revisados']}/{e['total']}" if e["total"] else ""))
        quieto = time.monotonic() - self.ultimo_cambio
        if quieto > 6:       # que nunca parezca trabado
            frase = ANIMOS[int(quieto / 5) % len(ANIMOS)]
            self._poner_detalle(frase)

    def _poner_detalle(self, frase):
        ancho = max(self.paginas.width() - 60, 200)
        self.detalle.setText(self.detalle.fontMetrics().elidedText(
            frase, Qt.ElideMiddle, ancho))

    def empezar(self, rapido):
        if not self.serial:
            return
        self.motor = motor.Motor(self.adb, self.serial)
        self.rapido = rapido
        self.tarea_actual = "escanear"
        self._mostrar_progreso("scaneando dispositivo • (づ｡◕‿‿◕｡)づ")
        self.b_cancelar.show()
        self.video_escaneo.reproducir(*videos_de_escaneo())
        m = self.motor
        self._en_hilo(lambda: m.escanear(self.puente.progreso.emit, self.puente.diario.emit,
                                         rapido), self.puente.escaneado)

    def cancelar(self):
        if self.motor:
            self.motor.cancelar.set()
            self.detalle.setText("Cancelando…")

    def al_avanzar(self, pct, detalle):
        self.ultimo_cambio = time.monotonic()
        self.barra.setValue(pct)
        self._poner_detalle(detalle)

    def al_escanear(self, resultado):
        self.ocupado = False
        self.video_escaneo.detener()
        self.resultado = resultado
        self.resumen_escaneo = self._resumen(resultado)
        if resultado.virus:
            self.mostrar_lista(resultado)
        else:
            self.mostrar_limpio(resultado)

    def _resumen(self, r):
        lineas = [f"Revisadas {r.apps} apps y {r.archivos} archivos "
                  f"en {self._transcurrido()}."]
        if r.rapido:
            lineas.append("⚡ Fue un repaso rápido: no miré fotos, videos ni apps de la "
                          "tienda.\nPara revisar todo, haz el escaneo profundo.")
        if r.no_revisados:
            lineas.append(f"⚠ {len(r.no_revisados)} no se pudieron revisar por completo "
                          "(muy grandes o protegidos).")
        lineas += sorted(set(r.notas))
        return "\n".join(lineas)

    def mostrar_limpio(self, r):
        self.cara_final.setText("٩(◕‿◕｡)۶")
        self.titulo_final.setText("Te felicito Tu telefono esta Limpio!")
        self.info_final.setText(self.resumen_escaneo)
        self.b_avisos.setVisible(bool(r.avisos))
        self.b_avisos.setText(f"👀 Ver {len(r.avisos)} avisos (no son virus confirmados)")
        self.video_final.show()
        self.paginas.setCurrentWidget(self.p_final)
        self.video_final.reproducir("limpio.mp4")    # solo cuando NO hay virus

    def mostrar_lista(self, r):
        self.video_final.detener()
        contenido = QWidget()
        contenido.setObjectName("lista")
        caja = QVBoxLayout(contenido)
        self.casillas = []
        for h in r.virus + r.avisos:
            tarjeta = QFrame()
            tarjeta.setObjectName("tarjeta")
            fila = QHBoxLayout(tarjeta)
            icono = "👾" if h.es_virus else "🤔"
            fila.addWidget(texto(icono, "cara"))
            tipo = "App" if h.tipo == "app" else "Archivo"
            motivo = (f"VIRUS: {h.motivo}" if h.es_virus
                      else f"Aviso, puede ser segura: {h.motivo}")
            datos = texto(f"{tipo}: {h.ruta}\n{motivo}")
            datos.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            datos.setTextInteractionFlags(Qt.TextSelectableByMouse)
            fila.addWidget(datos, 1)
            conservar = QCheckBox("💖 Conservar")
            conservar.setChecked(not h.es_virus)     # los avisos se conservan
            conservar.toggled.connect(self._contar)
            fila.addWidget(conservar)
            caja.addWidget(tarjeta)
            self.casillas.append((conservar, h))
        caja.addStretch()
        self.area.setWidget(contenido)
        contenido.setAutoFillBackground(False)
        self.area.viewport().setAutoFillBackground(False)
        if r.virus:
            self.titulo_res.setText(f"¡{len(r.virus)} bichitos encontrados! (╬ಠ益ಠ)")
        else:
            self.titulo_res.setText("Avisos para revisar (・・？)")
        self.sub_res.setText("Selecciona lo que NO quieres eliminar 💗")
        self._contar()
        self.paginas.setCurrentWidget(self.p_resultados)

    def _contar(self, *_):
        n = sum(not c.isChecked() for c, _ in self.casillas)
        self.b_borrar.setText(f"🗑️ Eliminar todo ({n}) 💥")
        self.b_borrar.setEnabled(n > 0)

    def eliminar_todo(self):
        elegidos = [h for c, h in self.casillas if not c.isChecked()]
        if not elegidos or not self.confirmar(
                f"Se van a eliminar {len(elegidos)} elementos del teléfono.\n"
                "Antes guardo una copia en la Cuarentena de la PC "
                "(las apps vuelven sin sus datos).", "Sí, eliminar 💥"):
            return
        self.tarea_actual = "eliminar"
        self.motor.estado.update(revisados=0, total=len(elegidos))
        self._mostrar_progreso("Eliminando con fuerza bruta 💥 (ง'̀-'́)ง")
        self.b_cancelar.hide()
        self.video_escaneo.reproducir(*videos_de_escaneo())
        m = self.motor
        self._en_hilo(lambda: m.eliminar(elegidos, self.puente.progreso.emit,
                                         self.puente.diario.emit, herramientas),
                      self.puente.eliminado)

    def al_eliminar(self, informe):
        self.ocupado = False
        self.video_escaneo.detener()
        fallidos = [(h, msg) for h, ok, msg in informe if not ok]
        conservados = sum(c.isChecked() and h.es_virus for c, h in self.casillas)
        lineas = [f"Eliminados: {len(informe) - len(fallidos)} de {len(informe)}"]
        lineas += [f"✗ {h.ruta}: {msg}" for h, msg in fallidos[:6]]
        if len(fallidos) > 6:
            lineas.append(f"…y {len(fallidos) - 6} más.")
        if conservados:
            lineas.append(f"⚠ Conservaste {conservados} virus en el teléfono.")
        if any("copia en Cuarentena" in msg for _, ok, msg in informe if ok):
            lineas.append("📦 Guardé copias en Cuarentena por si te equivocaste.")
        lineas.append("Vuelve a escanear para comprobar que quedó limpio.")
        todo_bien = not fallidos and not conservados
        self.cara_final.setText("(＾▽＾)✧" if todo_bien else "(；￣Д￣)")
        self.titulo_final.setText("¡Eliminados! ♡" if todo_bien else "Todavía falta algo")
        self.info_final.setText("\n".join(lineas))
        self.b_avisos.hide()
        self.video_final.hide()
        self.paginas.setCurrentWidget(self.p_final)

    def al_fallar(self, clase, mensaje):
        self.ocupado = False
        self.video_escaneo.detener()
        if clase == "cancelado":
            self.ir_inicio()
            return
        self.cara_final.setText("(╥﹏╥)")
        if clase == "perdido":
            self.titulo_final.setText(NO_ENCONTRADO)
            self.info_final.setText("El teléfono se desconectó. El proceso quedó "
                                    "incompleto: conéctalo y escanea otra vez.")
        else:
            self.titulo_final.setText("Ups, algo falló")
            self.info_final.setText(mensaje)
        self.b_avisos.hide()
        self.video_final.hide()
        self.paginas.setCurrentWidget(self.p_final)

    def videos(self):
        return videos_de_escaneo()

    def ir_inicio(self):
        self.video_final.detener()
        self.video_escaneo.detener()
        self.paginas.setCurrentWidget(self.p_inicio)
        self.consultar()

    def closeEvent(self, evento):
        if self.motor:
            self.motor.cancelar.set()
        evento.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    if hasattr(app.styleHints(), "setColorScheme"):   # que el modo oscuro no lo tape
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    ventana = Ventana()
    ventana.show()
    sys.exit(app.exec())
