# ✿ Escáner Kawaii ✿

**English** | [Español](README.es.md)

A kawaii-style scanner for an **Android** phone plugged into a **Windows** PC
over USB. Built with Python (PySide6), ADB and ClamAV. The app itself is in
Spanish.

> ⚠️ Early version: tested with a simulated phone only. Back up anything
> important before deleting.

## Features

- **Deep scan / quick scan** of apps and files with ClamAV signatures. You pick
  what to keep; the rest is removed.
- **🕵️ Spy detector:** apps that can control the screen, read notifications or
  use the camera, microphone or location. Revoke permissions or uninstall.
  Having a permission does not prove an app is spying.
- **🛡️ Phone check:** security patch date, unknown-source installs, Play
  Protect, encryption, root.
- **📦 Quarantine:** a copy is saved on the PC before deleting and can be
  restored. Restored apps come back without their data.
- **🧹 Cleanup:** duplicates, installers and files over 100 MB.
- **🔋 Health:** battery, temperature, storage and memory.
- **📸 Backup:** copies photos and videos to `Pictures/Respaldo Kawaii`.

## Run it

1. **Code > Download ZIP** and unzip it.
2. Double-click `iniciar.bat`. It installs what is missing (Python, PySide6,
   ADB, ClamAV).
3. On the phone: *Settings > About phone*, tap *Build number* 7 times, then
   turn on **USB debugging** in *Developer options*.
4. Plug in the cable and tap **Allow** on the phone.
5. Turn USB debugging off when you finish.

To build a standalone `.exe`, run `crear_exe.bat` (output in `dist`).

## Your own videos (optional)

No videos are included. Create a `videos` folder with `scan1.mp4`, `scan2.mp4`…
(played at random while scanning) and `limpio.mp4` (played only when the phone
is clean).

## Limits

No iPhone. It cannot inspect the factory system or each app's private data,
files over 2 GB, or malware ClamAV does not know yet. "Clean" means nothing was
found in what could be checked.

## Credits

Owner: [recaiste](https://scry.fly/recaiste)
