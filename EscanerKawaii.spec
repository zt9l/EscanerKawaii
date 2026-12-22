# Receta para crear EscanerKawaii.exe (la usa crear_exe.bat)
# Partes de Qt que el programa no usa: se quitan para que el .exe pese menos
import os

SOBRA = ("opengl32sw", "qt6pdf", "qt6quick", "qt6qml", "qt6virtualkeyboard",
         "qtvirtualkeyboard", "qpdf", "translations")


def hace_falta(entrada):
    return not any(s in entrada[0].lower() for s in SOBRA)


# Solo empaqueta las carpetas que existan (los videos son opcionales)
datas = [(d, d) for d in ("videos", "imagenes") if os.path.isdir(os.path.join(SPECPATH, d))]

a = Analysis(["escaner_kawaii.py"],
             datas=datas)
a.binaries = [x for x in a.binaries if hace_falta(x)]
a.datas = [x for x in a.datas if hace_falta(x)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="EscanerKawaii",
          console=False, upx=False, icon="imagenes/icono.ico")
