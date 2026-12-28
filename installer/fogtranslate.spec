# -*- mode: python -*-
# PyInstaller build of Fog Translate as a folder app (onedir: nothing is unpacked at each start; the installer
# copies the folder). Built in GitHub Actions on Windows (.github/workflows/build.yml); by hand, from the repository
# root, with requirements.txt and requirements-build.txt installed:
#     python -m PyInstaller --noconfirm --clean installer/fogtranslate.spec
# Result: dist/FogTranslate/FogTranslate.exe. Check: FogTranslate.exe --selftest <result.json> (fogtranslate/selftest.py).
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))
sys.path.insert(0, ROOT)
sys.path.insert(0, SPECPATH)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PACKAGE = os.path.join(ROOT, "fogtranslate")
datas = [(os.path.join(ROOT, name), ".") for name in ("LICENSE", "THIRD_PARTY.md", "README.md", "README.de.md", "PRIVACY.md")]
datas += [(os.path.join(ROOT, name), ".") for name in sorted(os.listdir(ROOT))      # 1.1: what is new (whatsnew.py)
          if name.startswith("HISTORY") and name.endswith(".md")]
datas.append((os.path.join(PACKAGE, "assets"), os.path.join("fogtranslate", "assets")))  # 0.11.3: the icon pictures (icon.ASSETS)
hiddenimports = sorted(f"fogtranslate.{name[:-3]}" for name in os.listdir(PACKAGE)
                       if name.endswith(".py") and name != "__init__.py")

os.makedirs(workpath, exist_ok=True)
ICON = os.path.join(workpath, "fogtranslate.ico")
from fogtranslate import __version__, icon  # noqa: E402  (the logo is drawn, not a file)
import license_texts  # noqa: E402  (installer/license_texts.py)
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,  # noqa: E402
                                                 VarFileInfo, VarStruct, VSVersionInfo)
icon.save_ico(ICON)

a = Analysis(
    [os.path.join(SPECPATH, "fogtranslate_exe.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter"],
    noarchive=False,
)
# never used: Qt's software OpenGL (20 MB) and Qt's own translations (the program brings its own texts, i18n.py)
a.binaries = [b for b in a.binaries if not b[0].replace("\\", "/").endswith("opengl32sw.dll")]
a.datas = [d for d in a.datas if "/translations/" not in d[0].replace("\\", "/")]
# 1.0: the license text of everything that is really in here (folder "licenses"); a part without one stops the build
a.datas += [(to, src, "DATA") for to, src in license_texts.everything(
    license_texts.packaged(a.pure, a.binaries, a.datas) - {"fogtranslate"})]
# 0.16: the .exe's version resource (Explorer → Properties → Details, Task Manager); checked in build.yml
_parts = __version__.split(".")
_numbers = tuple(int(p) for p in _parts) + (0,) * (4 - len(_parts))
VERSION = VSVersionInfo(
    ffi=FixedFileInfo(filevers=_numbers, prodvers=_numbers),
    kids=[StringFileInfo([StringTable("040904B0", [
        StringStruct("CompanyName", "senisinx"),
        StringStruct("FileDescription", "Fog Translate"),
        StringStruct("FileVersion", __version__),
        StringStruct("InternalName", "FogTranslate"),
        StringStruct("LegalCopyright", "Copyright (c) 2026 senisinx"),
        StringStruct("OriginalFilename", "FogTranslate.exe"),
        StringStruct("ProductName", "Fog Translate"),
        StringStruct("ProductVersion", __version__)])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])])])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FogTranslate", icon=ICON, console=False,
          upx=False, version=VERSION)
coll = COLLECT(exe, a.binaries, a.datas, name="FogTranslate", upx=False)
