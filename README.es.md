# ✿ Escáner Kawaii ✿

[English](README.md) | **Español**

Escáner con estilo kawaii para un teléfono **Android** conectado por USB a una
PC con **Windows**. Hecho en Python (PySide6), ADB y ClamAV.

> ⚠️ Versión temprana: probada solo con un teléfono simulado. Respalda lo
> importante antes de borrar.

## Funciones

- **Escaneo profundo / modo rápido** de apps y archivos con las firmas de
  ClamAV. Eliges qué conservar; el resto se elimina.
- **🕵️ Detector de espías:** apps que pueden controlar la pantalla, leer
  notificaciones o usar cámara, micrófono o ubicación. Permite quitar permisos
  o desinstalar. Tener un permiso no prueba que una app espíe.
- **🛡️ Revisión del teléfono:** fecha del parche de seguridad, instalación de
  apps de fuera, Play Protect, cifrado, root.
- **📦 Cuarentena:** antes de borrar se guarda una copia en la PC que se puede
  restaurar. Las apps vuelven sin sus datos.
- **🧹 Limpieza:** repetidos, instaladores y archivos de más de 100 MB.
- **🔋 Salud:** batería, temperatura, espacio y memoria.
- **📸 Respaldo:** copia fotos y videos a `Imágenes/Respaldo Kawaii`.

## Cómo usarlo

1. **Code > Download ZIP** y descomprímelo.
2. Doble clic en `iniciar.bat`. Instala lo que falte (Python, PySide6, ADB,
   ClamAV).
3. En el teléfono: *Ajustes > Acerca del teléfono*, toca 7 veces *Número de
   compilación* y activa **Depuración USB** en *Opciones de desarrollador*.
4. Conecta el cable y toca **Permitir** en el teléfono.
5. Cuando termines, apaga la Depuración USB.

Para crear el `.exe`, abre `crear_exe.bat` (queda en `dist`).

## Tus videos (opcional)

No se incluyen videos. Crea una carpeta `videos` con `scan1.mp4`, `scan2.mp4`…
(salen al azar mientras escanea) y `limpio.mp4` (solo cuando el teléfono está
limpio).

## Límites

No sirve con iPhone. No revisa el sistema de fábrica ni los datos privados de
cada app, archivos de más de 2 GB, ni virus que ClamAV todavía no conozca.
"Limpio" significa que no se encontró nada en lo que se pudo revisar.

## Créditos

Owner: [recaiste](https://scry.fly/recaiste)
