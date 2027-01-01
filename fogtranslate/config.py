"""Settings in the user's data folder (``settings.json``); written atomically."""
from __future__ import annotations

import json
import logging
import os
import shutil
import sys
import tempfile
import time
import unicodedata

from . import __version__, geometry, i18n, models, services, single, theme, translate

log = logging.getLogger(__name__)
APP_DIR = "FogTranslate"
ENV = "FOGTRANSLATE_DATA_DIR"            # tests
LOCK_WAITS = (0.25, 0.5, 0.75, 1.0, 1.0)     # settings.json held by another program: 3.5 s at most, only then

# signs that show nothing but count as letters, marks or symbols
BLANKS = "\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0" + "".join(map(chr, range(0xFE00, 0xFE10)))


def clean_key(text: str) -> str:
    """An API key as it is meant: no spaces, line breaks or invisible signs, wherever a copied one has them."""
    return "".join(c for c in text if unicodedata.category(c)[0] not in "CZ" and c not in BLANKS)


DEFAULTS = {
    "region": None,                  # [x, y, w, h] relative to the whole game window (client area)
    "chat_field": None,              # learnt places of the chat's entry line in this area (field.places) – numbers only
    "region_space": "window",        # what "region" is relative to; a file from before 0.7.1 does not say it (see _load)
    "target": "de",
    "service": services.DEFAULT,     # claude | gemini | openai | ollama
    "claude_model": models.AUTO,       # "auto", a family ("…-latest") or one certain model
    "gemini_model": models.AUTO,
    "openai_model": models.AUTO,
    "ollama_model": models.AUTO,
    "models_open": True,             # False/missing: saved before 0.14 → services.OLD_MODELS
    "ollama_port": 11434,
    "claude_key": "",                # "dpapi:…" only
    "gemini_key": "",                # "dpapi:…" only
    "openai_key": "",                # "dpapi:…" only
    "accepted": [],                  # cloud services whose notice the user confirmed (services.confirmation)
    "look_s": 0.5,                   # seconds between looks at the region (a look costs ~16 ms)
    "min_gap_s": 2.0,                # at least this long between two requests
    "daily_cap": 300,                # requests per day at most
    "show_s": 25.0,                  # how long new translations stay on screen
    "show_all": False,               # also show lines already in the target language
    "suggest_replies": False,        # ask for suggested answers, too: every answer is longer, so it costs more
    "hide_in_captures": False,       # True: the overlay is left out of screenshots/recordings (Windows)
    "read_background": True,         # also read with DBD behind another window – only if nothing covers the chat
    "auto_start": True,              # start watching when the program opens (area marked, notice confirmed, key there)
    "hide_without_chat": True,       # translations are on screen only while the marked area shows the chat
    "ui_language": "auto",           # the window's language: "auto" (Windows) or a code from i18n.LANGS
    "theme": "auto",                 # auto (as Windows) | light | dark
    "font_px": 18,
    "overlay_spot": None,            # [x, y, w, h] like "region": translations start at its top left corner
    "close_to_tray": False,          # closing the window keeps the program running in the tray
    "setup_done": False,             # the setup assistant was finished or skipped
    "update_mode": "ask",            # installed .exe, after the start: ask (pop-up) | auto (installs) | off (no look)
    "update_tried": "",              # version last installed without a click – never tried twice (restart loop)
    "seen_version": __version__,     # the version whose news were closed (whatsnew.py); a new installation has none to show
    "hide_hotkey": "Ctrl+Alt+T",     # hides/shows the translations ("" = none)
    "reply_keys": "Ctrl+Shift",      # with 1, 2 or 3: copies a suggested answer, only while they are on screen ("" = none)
    "spent": {},                     # "YYYY-MM" → estimated USD
    "requests": {},                  # "YYYY-MM-DD" → count
}


def data_dir() -> str:
    forced = os.environ.get(ENV)
    if forced:
        return forced
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, APP_DIR)


def _read_json(path: str):
    """The stored settings; tried again while another program (virus scanner, backup) holds the file.
    PermissionError when it stays locked."""
    for wait in LOCK_WAITS + (None,):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)
        else:
            if not isinstance(data, dict):
                raise ValueError("no object")
            return data


class Settings:
    def __init__(self, folder: str | None = None):
        self.folder = folder or data_dir()
        self.path = os.path.join(self.folder, "settings.json")
        self.values = dict(DEFAULTS)
        self.session_keys: dict[str, str] = {}      # keys kept only for this run (no DPAPI)
        self._in_file: dict = {}                    # setting → the stored text the file holds – see key_saved
        self.key_changes: dict[str, int] = {}       # service → how often its key was replaced or deleted in this run
        self._from_env: set[str] = set()            # services: the stored key was unreadable, the environment's was used
        self.went_out: dict[str, float] = {}        # service with ``SERVICE_GAP_S`` → when it last got a picture, from anyone
        self.withdrawn: set[str] = set()            # services whose confirmation was taken back in this run
        self._key_there: dict[str, tuple] = {}      # service → (stored text, env set, answer) – see has_key
        self.locked = False          # the file could not be read or kept: nothing is written over it in this run
        self._save_failed = False
        self._load()

    def _load(self):
        try:
            data = _read_json(self.path)
        except FileNotFoundError:
            return
        except PermissionError:
            # locked is not broken: until 0.15.1 the next save replaced the intact file (keys, area) by the defaults
            log.warning("Einstellungen gesperrt – Standardwerte, in dieser Sitzung wird nichts gespeichert")
            self.locked = True
            return
        except (OSError, ValueError, RecursionError) as e:
            log.warning("Einstellungen nicht lesbar (%s) – Standardwerte", type(e).__name__)
            try:
                shutil.copyfile(self.path, self.path + ".broken")      # the keys in it may still be saved by hand
            except OSError:
                self.locked = True
            return
        if isinstance(data, dict):
            # 0.1 had one service: "api_key"/"model" were Claude's, "accepted" a bool
            if "api_key" in data and "claude_key" not in data:
                data["claude_key"] = data["api_key"]
            if "model" in data and "claude_model" not in data:
                data["claude_model"] = data["model"]
            if isinstance(data.get("accepted"), bool):
                data["accepted"] = ["claude"] if data["accepted"] else []
            for k, v in data.items():
                if k in DEFAULTS and (DEFAULTS[k] is None or isinstance(v, type(DEFAULTS[k]))
                                      or (isinstance(DEFAULTS[k], float) and isinstance(v, int))):
                    self.values[k] = v
        if "seen_version" not in data:              # last used before 1.1; "chat_field" came with 1.0
            self.values["seen_version"] = "1.0" if "chat_field" in data else "0.16"
        # before 0.7.1 the area was relative to 16:9 and clipped, and the file does not say what it is relative to: mark again.
        # "" is what the versions up to 1.0 wrote after a start without a file: marked in the whole window
        if self.values["region"] is not None and (data.get("region_space") not in ("window", "")
                                                  or not geometry.valid_region(self.values["region"])):
            self.values["region"] = None
        self.values["region_space"] = "window"
        if self.values["overlay_spot"] is not None and not geometry.valid_region(self.values["overlay_spot"]):
            self.values["overlay_spot"] = None
        if self.values["target"] not in translate.LANGUAGES:
            self.values["target"] = "de"
        if self.values["service"] not in services.SERVICES:
            self.values["service"] = services.DEFAULT
        old = isinstance(data, dict) and not data.get("models_open")
        self.values["models_open"] = True
        for service, key in services.MODEL_SETTING.items():
            if old:
                self.values[key] = services.OLD_MODELS.get(self.values[key], self.values[key])
            if not services.valid_model(service, self.values[key]):
                self.values[key] = models.AUTO
        self.values["accepted"] = [x for x in self.values["accepted"] if x in map(services.confirmation, services.SERVICES)]
        # 0.8.2: faster defaults – values still at the old defaults (saved by earlier versions) move along
        if float(self.values["look_s"]) == 1.0:
            self.values["look_s"] = DEFAULTS["look_s"]
        if float(self.values["min_gap_s"]) == 3.0:
            self.values["min_gap_s"] = DEFAULTS["min_gap_s"]
        if self.values["ui_language"] != "auto" and self.values["ui_language"] not in i18n.LANGS:
            self.values["ui_language"] = "auto"
        if self.values["update_mode"] not in ("ask", "auto", "off"):
            self.values["update_mode"] = "ask"
        if self.values["theme"] not in theme.THEMES:
            self.values["theme"] = "auto"
        if not 10 <= int(self.values["font_px"]) <= 48:
            self.values["font_px"] = DEFAULTS["font_px"]
        if not 3 <= float(self.values["show_s"]) <= 600:
            self.values["show_s"] = DEFAULTS["show_s"]
        for name, kind in (("requests", int), ("spent", float)):       # one that is no number: only that one is left out
            self.values[name] = {k: kind(v) for k, v in self.values[name].items()
                                 if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e9}
        if not 10 <= int(self.values["daily_cap"]) <= 5000:
            self.values["daily_cap"] = DEFAULTS["daily_cap"]
        if not 1 <= int(self.values["ollama_port"]) <= 65535:
            self.values["ollama_port"] = 11434
        self._keys_in_file()

    def __getitem__(self, key):
        return self.values[key]

    def __setitem__(self, key, value):
        if key not in DEFAULTS:
            raise KeyError(key)
        self.values[key] = value

    def save(self) -> bool:
        """True when the file holds the values now. Locked or a full disk: said once in the log, the next save tries
        again – never an error in the middle of a click or an answer. After ``single.release`` the file is the next copy's."""
        if self.locked or single.let_go:
            return False
        try:
            self._write()
        except OSError as e:
            if not self._save_failed:
                log.warning("Einstellungen nicht gespeichert: %s", type(e).__name__)
            self._save_failed = True
            return False
        self._save_failed = False
        self._keys_in_file()
        return True

    def _keys_in_file(self):
        self._in_file = {k: self.values[k] for k in services.KEY_SETTING.values()}

    def _write(self):
        os.makedirs(self.folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=self.folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.values, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ---- keys
    ENV_KEYS = {"claude": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY"}

    def api_key(self, service: str) -> str:
        from . import secret
        setting = services.KEY_SETTING.get(service)
        if setting is None:
            return ""
        key = self.session_keys.get(service) or clean_key(secret.unprotect(self.values[setting]))
        if key:
            return key
        if self.values[setting]:
            self._from_env.add(service)
        return clean_key(os.environ.get(self.ENV_KEYS[service], ""))

    def has_key(self, service: str) -> bool:
        """Whether ``api_key(service)`` would give a key – without decrypting it each time (0.12: the window asked
        five times a second and every answer ran DPAPI and put the clear key in memory). Remembered per stored
        text and environment variable, so a new key or a changed variable is seen at once."""
        from . import secret
        setting = services.KEY_SETTING.get(service)
        if setting is None:
            return False
        if self.session_keys.get(service):
            return True
        stored, env = self.values[setting], bool(clean_key(os.environ.get(self.ENV_KEYS[service], "")))
        hit = self._key_there.get(service)
        if hit is not None and hit[:2] == (stored, env):
            return hit[2]
        yes = env or bool(clean_key(secret.unprotect(stored)))
        self._key_there[service] = (stored, env, yes)
        return yes

    def has_stored_key(self, service: str) -> bool:
        setting = services.KEY_SETTING.get(service)
        return bool(setting and (self.values[setting] or self.session_keys.get(service)))

    def key_saved(self, service: str) -> bool | None:
        """Only for what the windows say: True = the key is in the file, False = kept for this session only (no DPAPI, a
        locked file, a full disk), None = no key."""
        if not self.has_stored_key(service):
            return None
        setting = services.KEY_SETTING[service]
        return not self.session_keys.get(service) and self.values[setting] == self._in_file.get(setting)

    def _key_changed(self, service: str):
        self.key_changes[service] = self.key_changes.get(service, 0) + 1

    def set_api_key(self, service: str, key: str) -> bool:
        """True = stored encrypted; False = kept for this session only. With another key than before nothing built so far
        sends any more (``services._only_while_kept``)."""
        from . import secret
        setting = services.KEY_SETTING[service]
        key = clean_key(key)
        stored = self.values[setting]        # one that cannot be read now is another one, whatever the environment holds
        before = self.session_keys.get(service) or (clean_key(secret.unprotect(stored)) if stored else self.api_key(service))
        another = key != before or bool(stored and not before) or service in self._from_env
        self._from_env.discard(service)
        try:
            self._key_there.pop(service, None)
            self.values[setting] = secret.protect(key)
            self.session_keys.pop(service, None)
        except secret.CannotProtect:
            self.values[setting] = ""
            self.session_keys[service] = key
        if another:                          # after the new one is there: what is built from now on has it
            self._key_changed(service)
        return service not in self.session_keys and self.save()

    def delete_api_key(self, service: str) -> bool:
        """Delete the key of this service, stored and kept for this session. False = the file could not be written: the
        key is still there. Either way nothing built with it so far sends any more (``services._only_while_kept``)."""
        setting = services.KEY_SETTING[service]
        stored, session = self.values[setting], self.session_keys.pop(service, None)
        self._key_there.pop(service, None)
        self.values[setting] = ""
        self._key_changed(service)
        if self.save():
            return True
        self.values[setting] = stored
        if session:
            self.session_keys[service] = session
        return False

    def accepted(self, service: str) -> bool:
        return not services.is_cloud(service) or services.confirmation(service) in self.values["accepted"]

    def set_accepted(self, service: str, yes: bool):
        name = services.confirmation(service)
        if yes:
            self.withdrawn.discard(service)
        elif self.accepted(service):
            self.withdrawn.add(service)
        rest = [x for x in self.values["accepted"] if x != name]
        self.values["accepted"] = rest + ([name] if yes else [])

    # ---- counters
    def count_request(self, day: str, month: str, usd: float):
        req = {k: v for k, v in self.values["requests"].items() if k >= day[:8]}   # keep this month only
        req[day] = int(req.get(day, 0)) + 1
        self.values["requests"] = req
        spent = dict(self.values["spent"])
        spent[month] = round(float(spent.get(month, 0.0)) + usd, 6)
        self.values["spent"] = {k: spent[k] for k in sorted(spent)[-12:]}

    def requests_today(self, day: str) -> int:
        return int(self.values["requests"].get(day, 0))
