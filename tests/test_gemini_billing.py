"""FTR-0004 (1.0): Gemini only with billing and from 18 – the confirmation of 0.1 to 0.16 does not count, and before the
new one not a single request goes to Google."""
import json
import os
import re

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from fogtranslate import __main__ as program  # noqa: E402
from fogtranslate import gemini, http, i18n, secret, services, wizard  # noqa: E402
from fogtranslate.app import MainWindow  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402
from fogtranslate.translate import TranslateError  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OK = {"candidates": [{"content": {"parts": [{"text": '{"lines": []}'}]}}]}
LIST = {"models": [{"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]}]}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _a_cipher(monkeypatch):
    monkeypatch.setattr(secret, "CIPHER", lambda data, enc: bytes(b ^ 0x5A for b in data))


@pytest.fixture
def net(monkeypatch):
    """Every request of the program, whatever way it takes; nothing leaves the PC."""
    asked = []

    def exchange(method, url, *a, **kw):
        asked.append(url)
        return 200, (LIST if method == "GET" else OK), {}
    monkeypatch.setattr(http, "exchange", exchange)
    return asked


def _stored(tmp_path, **values):
    """A settings.json as an earlier version left it."""
    folder = tmp_path / "old"
    folder.mkdir(exist_ok=True)
    data = {"service": "gemini", "gemini_key": secret.protect("k-g"), "claude_key": secret.protect("k-c"),
            "models_open": True, "setup_done": True, "region": [0.8, 0.5, 0.15, 0.2], "region_space": "window", **values}
    (folder / "settings.json").write_text(json.dumps(data), encoding="utf-8")
    return Settings(str(folder))


def _every_way(s, tmp_path, monkeypatch):
    """Model list, test button, the running program's translator and --test, one after the other."""
    from PIL import Image
    pic = tmp_path / "chat.png"
    Image.fromarray(np.zeros((40, 60, 3), np.uint8)).save(pic)
    found = [services.list_models(s, "gemini"), services.test_request(s)]
    s.went_out.clear()                                       # time goes by: a translation keeps its distance
    try:
        found.append(services.make(s).request(np.zeros((40, 60, 3), np.uint8)))
    except TranslateError as e:
        found.append(e)
    from fogtranslate import config
    monkeypatch.setattr(config, "Settings", lambda: s)
    monkeypatch.setattr(program, "_log_setup", lambda: None)
    s.went_out.clear()
    code = program.main(["--test", str(pic), "--service", "gemini"])
    return found, code


@pytest.mark.parametrize("accepted", [["gemini"], ["claude", "gemini", "openai"], True, False, [], ["gemini", "gemini"]])
def test_an_old_confirmation_sends_nothing_to_google(tmp_path, monkeypatch, net, capsys, accepted):
    s = _stored(tmp_path, accepted=accepted)
    assert not s.accepted("gemini") and s.has_key("gemini")          # the key stays
    found, code = _every_way(s, tmp_path, monkeypatch)
    assert [getattr(f, "kind", f) for f in found] == ["notice"] * 3 and code == 1
    assert net == [] and "confirm the notice" in capsys.readouterr().out


def test_after_the_new_confirmation_everything_works_and_it_is_kept(tmp_path, monkeypatch, net):
    s = _stored(tmp_path, accepted=["gemini"])
    s.set_accepted("gemini", True)
    s.save()
    s = Settings(str(tmp_path / "old"))
    assert s.accepted("gemini")
    found, code = _every_way(s, tmp_path, monkeypatch)
    assert not [f for f in found if isinstance(f, TranslateError)] and code == 0
    assert net and all(u.startswith(gemini.HOST) for u in net)
    s.set_accepted("gemini", False)                                   # taken back: closed again
    del net[:]
    _every_way(s, tmp_path, monkeypatch)
    assert net == []


def test_the_other_services_keep_their_confirmation(tmp_path):
    s = _stored(tmp_path, accepted=["claude", "gemini", "openai"], service="claude")
    assert s.accepted("claude") and s.accepted("openai") and s.accepted("ollama") and not s.accepted("gemini")
    s.set_accepted("gemini", True)
    s.set_accepted("claude", False)
    assert s.accepted("gemini") and s.accepted("openai") and not s.accepted("claude")
    old = _stored(tmp_path, accepted=True, service="claude", api_key="x")        # 0.1: one service, Claude
    assert old.accepted("claude") and not old.accepted("gemini")


def test_a_key_from_the_environment_makes_no_difference(monkeypatch, net):
    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    s = Settings()
    s["service"] = "gemini"
    assert services.list_models(s, "gemini").kind == "notice" and net == []


def test_the_window_says_what_is_missing_and_goes_on_after_the_tick(app, tmp_path, net):
    s = _stored(tmp_path, accepted=["gemini"])
    win = MainWindow(s)
    assert not win.can_auto_start() and not win.auto_start_now() and not win.running
    assert win.engine.status == "unconfirmed" and "confirm the notice" in win.status.text()
    assert win.hint_btn.isVisibleTo(win)                              # "Show me" leads there
    win._hint_clicked()
    assert win.tabs.currentWidget() is win.service_tab
    assert not win.accept.isChecked() and "18" in win.accept.text() and "billing" in win.notice.text()
    assert services.BILLING_URL["gemini"] in win.key_link.text() and services.KEY_URL["gemini"] in win.key_link.text()
    win.test_service()                                               # neither the test …
    win.toggle()                                                     # … nor Start
    assert not win.running and net == []
    win.accept.setChecked(True)
    assert win.engine.status == "idle" and Settings(str(tmp_path / "old")).accepted("gemini")
    assert win.can_auto_start()
    win.close()


def test_the_tick_is_worded_for_gemini_only(app):
    win = MainWindow(Settings())
    for sid in ("gemini", "claude", "gemini", "openai"):
        win.service.setCurrentIndex(win.service.findData(sid))
        assert ("18" in win.accept.text()) == (sid == "gemini")
        assert ("billing" in win.key_link.text()) == (sid == "gemini")
    win.close()
    wiz = wizard.SetupWizard(Settings())
    for sid in ("gemini", "openai"):
        wiz.radios[sid].setChecked(True)
        wiz._show_page(1)
        assert ("18" in wiz.accept.text()) == (sid == "gemini") and not wiz.accept.isChecked()
        assert ("billing" in wiz.key_help.text()) == (sid == "gemini")
        assert not wiz.test_btn.isEnabled() and not wiz.next_btn.isEnabled()
    wiz.close()


# ---------------------------------------------------------------- the words
FREE = re.compile(r"\bfree\b|kostenlos|kostenfrei|gratis|gratuit|бесплатн|免费|免費|無料|무료", re.I)
GOOGLE = re.compile(r"gemini|google", re.I)


def test_nothing_calls_gemini_free():
    shown = [t for t in (services.SERVICES["gemini"][0], services.NOTICES["gemini"], services.ACCEPT["gemini"],
                         wizard.ABOUT["gemini"], *gemini.CHOICES.values())]
    assert not [t for t in shown if FREE.search(t)]
    for code in i18n.LANGS:
        if code == "en":
            continue
        table = i18n.table(code)
        assert not [t for t in shown if FREE.search(table[t])], code
        assert not [k for k, v in table.items() if GOOGLE.search(k + v) and FREE.search(k + v)], code
        assert "18" in table[services.NOTICES["gemini"]] and "18" in table[services.ACCEPT["gemini"]], code
    places = [os.path.join(ROOT, n) for n in os.listdir(ROOT) if re.fullmatch(r"(README.*|CLAUDE)\.md", n)]
    assert len(places) == 8
    places += [os.path.join(ROOT, "docs", n) for n in ("MANUAL.md", "HANDBUCH.de.md")]
    places += [os.path.join(ROOT, "fogtranslate", n) for n in os.listdir(os.path.join(ROOT, "fogtranslate"))
               if n.endswith(".py")]
    found = []
    for path in places:
        with open(path, encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                if GOOGLE.search(line) and FREE.search(line) and "Nirgends „free“" not in line:
                    found.append(f"{os.path.basename(path)}:{n}")
    assert found == []


def test_what_gemini_costs_is_shown():
    usage = {"promptTokenCount": 2000, "cachedContentTokenCount": 1000, "candidatesTokenCount": 100,
             "thoughtsTokenCount": 100}
    assert gemini.cost_usd("gemini-3.8-flash", usage) == pytest.approx((1100 * 1.5 + 200 * 7.5) / 1e6)
    assert gemini.cost_usd("gemini-3.5-flash-lite", usage) < gemini.cost_usd("gemini-3.8-flash", usage)
    assert gemini.cost_usd("gemini-4-new", usage) > gemini.cost_usd("gemini-3.1-pro-preview", usage)
    for odd in (None, [], {"promptTokenCount": "x", "candidatesTokenCount": -5}):
        assert gemini.cost_usd("gemini-3.8-flash", odd) == 0
