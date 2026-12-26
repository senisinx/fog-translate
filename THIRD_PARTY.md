# Fremde Bestandteile / Third-party components

Fog Translate enthält keinen fremden Quelltext. Die folgenden Bibliotheken werden beim Einrichten von PyPI
installiert (`requirements.txt`, Versionen fest) und stehen unter ihren eigenen Lizenzen – die Nutzungsbedingungen
in `LICENSE` gelten für sie nicht.

Fog Translate contains no third-party source code. The libraries below are installed from PyPI during setup
(`requirements.txt`, pinned versions) and are subject to their own licenses – the terms in `LICENSE` do not apply
to them.

| Paket / Package | Version | Lizenz / License |
|---|---|---|
| PySide6-Essentials, shiboken6 (Qt for Python) | 6.11.2 | LGPL-3.0-only (or GPL-2.0/3.0) |
| numpy | 2.5.4 | BSD-3-Clause (and others, see package) |
| Pillow | 13.0.0 | MIT-CMU |
| mss | 10.2.0 | MIT |

Qt / PySide6 wird unter der LGPL-3.0 genutzt (dynamisch geladen, unverändert). Die Bibliotheken liegen einzeln im
Programmordner (`_internal\PySide6`, `_internal\shiboken6`) und lassen sich austauschen. / Qt / PySide6 is used under the
LGPL-3.0 (dynamically loaded, unmodified). The libraries are separate files in the program folder and can be replaced.

**Quelltext der benutzten Version / Source code of the version used (6.11.2):**

- Qt: [qtbase](https://download.qt.io/official_releases/qt/6.11/6.11.2/submodules/qtbase-everywhere-src-6.11.2.tar.xz),
  [qtsvg](https://download.qt.io/official_releases/qt/6.11/6.11.2/submodules/qtsvg-everywhere-src-6.11.2.tar.xz),
  [qtimageformats](https://download.qt.io/official_releases/qt/6.11/6.11.2/submodules/qtimageformats-everywhere-src-6.11.2.tar.xz)
- PySide6, shiboken6: <https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.11.2>

**Lizenztexte / License texts:** Das installierte Programm bringt sie im Ordner `_internal\licenses` mit, auch die des
fremden Codes in Qt und Python (OpenSSL, FreeType, libpng …). Was die Pakete nicht selbst enthalten, liegt in
`installer/licenses`. / The installed program brings them in the folder `_internal\licenses`, including those of the code
of others inside Qt and Python. What the packages do not contain themselves lies in `installer/licenses`.

Die installierte .exe wird mit **PyInstaller** gebaut (GPL-2.0 mit Ausnahme für damit gebaute Programme) und das
Setup mit **Inno Setup** (eigene, freie Lizenz). / The installed .exe is built with **PyInstaller** (GPL-2.0 with an
exception for programs built with it), the setup with **Inno Setup** (its own free license).

