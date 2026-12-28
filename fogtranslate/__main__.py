"""``python -m fogtranslate`` – start the program. ``--test PICTURE.png`` translates one screenshot crop once."""
from __future__ import annotations

import argparse
import logging
import os
import sys


AGAIN = "FOGTRANSLATE_AGAIN"      # for the start after one that waited for an update
_CRASH = None          # kept open for faulthandler as long as the program runs


def _log_setup():
    """Log file + every uncaught error (window thread and other threads) + a hard crash/hang dump."""
    global _CRASH
    import faulthandler
    import threading
    from . import __version__
    from .config import data_dir
    from .errlog import where
    folder = data_dir()
    os.makedirs(folder, exist_ok=True)
    logging.basicConfig(filename=os.path.join(folder, "fogtranslate.log"), level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s")
    log = logging.getLogger("fogtranslate")
    log.info("Fog Translate %s, Python %s", __version__, sys.version.split()[0])

    def on_error(kind, value, tb):
        log.error("Unerwarteter Fehler: %s", kind.__name__ if value is None else where(value))

    sys.excepthook = on_error
    threading.excepthook = lambda a: on_error(a.exc_type, a.exc_value, a.exc_traceback)
    try:
        _CRASH = open(os.path.join(folder, "crash.txt"), "w", encoding="utf-8")
        faulthandler.enable(_CRASH, all_threads=True)
    except OSError:
        pass


def _show(text: str) -> None:
    if sys.platform == "win32":                          # pythonw has no console
        import ctypes
        ctypes.WinDLL("user32").MessageBoxW(None, ctypes.c_wchar_p(text), ctypes.c_wchar_p("Fog Translate"), 0x10030)
    else:
        print(text)


def _updating() -> bool:
    """An update of the folder is under way: nothing of it is loaded then. True = this start ends here. After the wait it
    starts anew, once: the word about it goes only to that start, and ends with it."""
    waited = os.environ.pop(AGAIN, "")
    try:
        from . import update
        state = update.start_waits()
    except Exception:                                    # noqa: BLE001 – of another version than this file, or half written
        _show("Die Programmdateien passen gerade nicht zusammen, vermutlich läuft ein Update. Bitte gleich noch einmal "
              "mit start.bat starten.\n\nThe program files do not fit together right now, probably because of an "
              "update. Please start again with start.bat in a moment.")
        return True
    if not state:
        return False
    if state == "again" and not waited:
        os.environ[AGAIN] = "1"
        if update.restart():
            return True
    try:
        from .config import Settings
        from .i18n import set_language, tr
        set_language(Settings()["ui_language"])
    except Exception:                                    # noqa: BLE001 – they may be half written just now
        tr = str
    text = (tr("An update of Fog Translate is not complete. Please start the program with start.bat in its folder.")
            if state == "broken" else
            tr("Fog Translate is being updated right now. Please start it again in a moment."))
    _show(text)
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fogtranslate")
    ap.add_argument("--test", metavar="PICTURE", help="translate one picture (chat crop) once")
    ap.add_argument("--service", choices=("claude", "gemini", "openai", "ollama"), help="service for --test")
    ap.add_argument("--selftest", metavar="RESULT.json", help="check the program, write the result, exit")
    args = ap.parse_args(argv)
    if args.selftest:
        from .selftest import run as selftest
        return selftest(args.selftest)
    if not args.test and _updating():
        return 1
    _log_setup()
    if args.test:
        import numpy as np
        from PIL import Image
        from .config import Settings
        from . import services
        from .translate import TranslateError
        s = Settings()
        if args.service:
            s["service"] = args.service
        img = np.asarray(Image.open(args.test).convert("RGB"))[..., ::-1]
        try:
            res = services.make(s).request(img)
        except TranslateError as e:
            print("Error:", e.kind, "– " + services.ERRORS[e.kind] if e.kind == "notice" else "")
            return 1
        for ln in res.lines:
            print(("✓ " if not ln.translate else "→ ") + "[%s] %s: %s  |  %s"
                  % (ln.language, ln.sender, ln.text, ln.translation))
        print("Cost about $%.4f" % res.cost_usd)
        return 0
    from .app import run
    return run()


if __name__ == "__main__":
    sys.exit(main())
