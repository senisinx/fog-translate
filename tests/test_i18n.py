"""The window's languages (i18n.py, lang_*.py) and its light/dark look (theme.py)."""
import ast
import os
import re

import pytest

from fogtranslate import i18n

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fogtranslate")
PLACEHOLDER = re.compile(r"%(?:\.\d)?[sdf]|\$")
NAMES = ("Fog Translate", "Dead by Daylight", "Ollama", "Claude", "Gemini", "ChatGPT", "OpenAI", "Ctrl+Alt+T", "GitHub", "DPAPI")


def texts():
    """Every text the program shows: the literal in each tr("…") and N_("…")."""
    found, loose = [], []
    for name in sorted(os.listdir(ROOT)):
        if not name.endswith(".py") or name.startswith("lang_"):
            continue
        with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("tr", "N_"):
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.append(arg.value)
                elif node.func.id == "N_":
                    loose.append((name, node.lineno))
    return sorted(set(found)), loose


def test_every_marked_text_is_a_literal():
    assert texts()[1] == []                           # N_(variable) would hide a text from the tables


@pytest.mark.parametrize("code", [c for c in i18n.LANGS if c != "en"])
def test_every_text_is_translated_with_the_same_placeholders(code):
    table = i18n.table(code)
    keys = texts()[0]
    assert len(keys) > 140
    assert [k for k in keys if k not in table] == []
    assert [k for k in table if k not in keys] == []          # nothing left over from a text that is gone
    for key in keys:
        value = table[key]
        assert value.strip(), key
        assert PLACEHOLDER.findall(value) == PLACEHOLDER.findall(key), (key, value)
        assert (key[:1] == " ") == (value[:1] == " ") and (key[-1:] == " ") == (value[-1:] == " "), (key, value)
        assert "<" not in value or "<" in key, (key, value)   # no markup comes in through a translation
        for name in NAMES:
            shown = value.replace("Strg+", "Ctrl+") if code == "de" else value      # the key as German keyboards name it
            assert shown.count(name) >= min(1, key.count(name)), (key, name)


def test_the_setting_chooses_the_language_and_auto_follows_windows(monkeypatch):
    assert i18n.set_language("ru") == "ru" and i18n.tr("Start") != "Start"
    assert i18n.tr("a text nobody translated") == "a text nobody translated"
    assert i18n.set_language("en") == "en" and i18n.tr("Start") == "Start"
    assert i18n.set_language("xx") == i18n.system_language()
    monkeypatch.setattr(i18n, "system_language", lambda: "ja")
    assert i18n.set_language("auto") == "ja" and i18n.current() == "ja"


def test_windows_languages_map_to_ours(monkeypatch):
    from PySide6.QtCore import QLocale

    class Fake:
        def __init__(self, names):
            self.names = names

        def uiLanguages(self):
            return self.names

        def name(self):
            return "en_US"
    for names, want in ((["zh-Hans-CN"], "zh"), (["ko-KR", "en-US"], "ko"), (["de-DE", "ru-RU"], "de"), (["de-CH"], "de"), (["fr-FR", "ru-RU"], "en"),
                        (["it"], "it"), ([], "en")):
        monkeypatch.setattr(QLocale, "system", staticmethod(lambda names=names: Fake(names)))
        assert i18n.system_language() == want, names


# ---------------------------------------------------------------- the windows
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication  # noqa: E402

from fogtranslate import theme  # noqa: E402
from fogtranslate.app import MainWindow  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402
from fogtranslate.lines import ChatLine  # noqa: E402
from fogtranslate.translate import Result  # noqa: E402
from fogtranslate.widgets import message_html  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_choosing_a_language_rebuilds_the_window_and_is_saved(app):
    win = MainWindow(Settings())
    win.engine.answer(Result([ChatLine("Meg", "привет", "ru", "hello", True)], 0.0))
    assert win.run_btn.text() == "Start" and win.language.currentData() == "auto"
    win.language.setCurrentIndex(win.language.findData("it"))
    win._language_changed()
    assert Settings()["ui_language"] == "it" and i18n.current() == "it"
    it = i18n.table("it")
    assert win.run_btn.text() == it["Start"] and win.pick_btn.text() == it["Mark chat area"]
    assert win.update_btn.text() == it["Check for updates"] and win.language.currentData() == "it"
    assert "hello" in win.history.toPlainText()                # what was translated so far is still listed
    win._pump()                                                # the status line comes in the new language
    assert win.status.text() == it["Stopped."] and win.hint.text() == it["Next: confirm the notice for this service."]
    win.language.setCurrentIndex(win.language.findData("en"))
    win._language_changed()
    assert win.run_btn.text() == "Start"
    win.close()


@pytest.mark.parametrize("code", [c for c in i18n.LANGS if c != "en"])
def test_the_windows_build_in_every_language(app, code):
    from fogtranslate.wizard import SetupWizard
    s = Settings()
    s["ui_language"] = code
    i18n.set_language(code)
    win = MainWindow(s)
    win.running = True
    win.engine.error = "net"
    for status in ("watching", "asking", "cap", "error", "no_game"):
        win.engine.status = status
        win._refresh()
        assert win.status.text()
    win.running = False
    wiz = SetupWizard(s)
    for page in range(3):
        wiz._show_page(page)
    assert wiz.next_btn.text() == i18n.tr("Finish") != "Finish"
    wiz.close()
    win.close()


def test_the_assistant_can_switch_the_language_and_keeps_the_choice(app):
    from fogtranslate.wizard import SetupWizard
    s = Settings()
    told = []
    wiz = SetupWizard(s, relang=lambda: told.append(1))
    wiz.radios["ollama"].setChecked(True)
    wiz.language.setCurrentIndex(wiz.language.findData("ko"))
    wiz._language_changed()
    assert told == [1] and Settings()["ui_language"] == "ko"
    assert wiz.radios["ollama"].isChecked() and wiz.next_btn.text() == i18n.table("ko")["Next"]
    wiz.close()


def test_light_and_dark_are_set_and_saved(app):
    win = MainWindow(Settings())
    try:
        for name, dark in (("dark", True), ("light", False)):
            win.theme.setCurrentIndex(win.theme.findData(name))
            win._theme_changed()
            assert Settings()["theme"] == name and theme.is_dark(app) is dark
            assert app.style().objectName().lower() == "fusion"
        win.theme.setCurrentIndex(win.theme.findData("auto"))
        win._theme_changed()
        dark = app.styleHints().colorScheme().name == "Dark"                       # like Windows
        assert Settings()["theme"] == "auto" and theme.is_dark(app) is dark
        assert theme.apply(app, "pink") == "auto"
    finally:
        theme.apply(app, "auto")
        win.close()


def test_the_message_list_is_readable_in_both_looks():
    def contrast(a, b):
        def lum(c):
            v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
            return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)
    for name, c in theme.COLOURS.items():
        for back in ("bg", "side", "surface", "subtle"):
            assert contrast(c["text"], c[back]) >= 7, (name, back)
            for colour in ("muted", "accent", "ok", "bad", "warn"):
                assert contrast(c[colour], c[back]) >= 4.5, (name, colour, back)
        assert contrast(c["muted"], c["soft"]) >= 4.5 and contrast(c["text"], c["warn_soft"]) >= 7, name
        assert contrast(c["on_strong"], c["strong"]) >= 4.5 and contrast(c["on_strong"], c["strong2"]) >= 4.5, name
        for badge in c["badges"]:
            assert contrast(c["on_badge"], badge) >= 4.5, (name, badge)


def test_a_message_shows_its_badge_its_time_and_the_original(app):
    line = ChatLine("Meg", "привет", "ru", "hello", True, "21:04")
    html = message_html([line])
    assert 'src="lang:RU"' in html and "21:04" in html and "привет" in html
    assert "lang:" not in message_html([ChatLine("Meg", "gg", "en", "", False)])
    from fogtranslate.widgets import MessageList, language_code
    assert language_code('zh-Hans"><x') == "ZH" and language_code("") == ""
    from PySide6.QtCore import QUrl
    ml = MessageList()
    assert ml.loadResource(2, QUrl("lang:RU")).width() > 0
    assert ml.loadResource(2, QUrl("file:///C:/x.png")) is None and ml.loadResource(2, QUrl("https://x/y.png")) is None


def test_the_window_follows_windows_only_on_automatic(app, monkeypatch):
    win = MainWindow(Settings())
    built = []
    monkeypatch.setattr(win, "rebuild", lambda: built.append(1))
    try:
        theme.apply(app, "auto")
        win.windows_look_changed()
        assert built == []                                     # nothing changed
        theme._design = "dark" if theme._design == "light" else "light"       # as before Windows was switched
        win.windows_look_changed()
        assert built == [1]
        win.settings["theme"] = "dark"
        theme._design = "light"
        win.windows_look_changed()
        assert built == [1]
    finally:
        theme.apply(app, "auto")
        win.close()


def _first(families, *names):
    return min(names, key=families.index)


@pytest.mark.parametrize("code", list(i18n.LANGS))
def test_every_language_has_its_own_font_in_front(app, code):
    """FTR-0013: Chinese was written in two fonts within one word – what the Japanese one has, then the Chinese one."""
    s = Settings()
    s["ui_language"] = code
    i18n.set_language(code)
    win = MainWindow(s)
    for text in (win.title, win.notice, win.costs):
        text.ensurePolished()
        found = text.font().families()
        assert found[0] == ("Microsoft YaHei UI" if code == "zh" else "Segoe UI")
        assert code == "zh" or tuple(found) == ("Segoe UI", "Yu Gothic UI", "Microsoft YaHei UI", "Malgun Gothic")
    win.service.setCurrentIndex(win.service.findData("gemini"))             # the model can be typed: a field in the list
    assert (win.model.lineEdit().font().families() == found) == (code == "zh")            # the others: as before
    win.close()


def test_chinese_is_drawn_in_one_font_whatever_was_drawn_before(app, windows_fonts):
    """With the real fonts: Qt shares the further fonts between two lists with the same first font and size."""
    from PySide6.QtGui import QFont, QTextLayout
    if not windows_fonts.issuperset(theme.FONTS):
        pytest.skip("not all of the fonts are here")

    def drawn(text, language):
        font = QFont()
        font.setFamilies(list(theme.fonts(language)))
        font.setPixelSize(18)
        layout = QTextLayout(text, font)
        layout.beginLayout()
        layout.createLine().setLineWidth(1e6)
        layout.endLayout()
        return {run.rawFont().familyName() for run in layout.glyphRuns()}
    for _ in range(2):
        assert drawn("直接来てください", "ja") == {"Yu Gothic UI"}
        assert drawn("请等我一下，我马上就来。语言", "zh") == {"Microsoft YaHei UI"}
        assert drawn("기다릴게요", "ko") == {"Malgun Gothic"} and drawn("Привет", "ru") == {"Segoe UI"}


@pytest.mark.parametrize("target", ["zh", "ja", "ko", "de"])
def test_the_translations_are_written_in_the_font_of_their_language(app, monkeypatch, target):
    from fogtranslate import overlay
    monkeypatch.setattr(overlay.sys, "platform", "win32")
    s = Settings()
    s["target"] = target
    win = MainWindow(s)
    monkeypatch.setattr(overlay, "exclude_from_capture", lambda *a: True)
    ov = win.overlay
    ov.set_font_px(18)

    def chinese_first(font):
        return _first(font.families(), "Yu Gothic UI", "Microsoft YaHei UI") == "Microsoft YaHei UI"
    win.running = True
    monkeypatch.setattr(win.engine, "region_on_screen", lambda game: (10, 500, 300, 100))
    monkeypatch.setattr(win.engine, "chat_shown", lambda: True)
    lines = [ChatLine("玩家", "你好", "zh-CN", "…", True), ChatLine("選手", "直接", "ja", "…", True),
             ChatLine("Meg", "再见", "zh", "", False)]
    monkeypatch.setattr(win.engine, "visible", lambda: lines)
    win._refresh_overlay()
    (name, text, original), (name2, text2, original2), (name3, own) = ([r[2] for r in ov.rows(x)] for x in lines)
    assert chinese_first(text) == chinese_first(text2) == (target == "zh")
    assert chinese_first(name) and chinese_first(original) and chinese_first(name3) and chinese_first(own)
    assert not chinese_first(name2) and not chinese_first(original2)
    before = ov._shown
    s["target"] = "ru" if target == "zh" else "zh"                      # another language: measured and painted again
    win._refresh_overlay()
    assert ov._shown != before and chinese_first(ov.rows(lines[0])[1][2]) == (target != "zh")
    win.running = False
    i18n.set_language("zh")                                             # "Preview" is in the window's language
    win.preview_overlay()
    assert chinese_first(ov.rows(ov.lines[0])[1][2])
    win.close()


def test_the_message_list_writes_chinese_in_one_font(app):
    from PySide6.QtGui import QTextDocument
    line = ChatLine("Meg", "你好", "zh", "直接", True)

    def fonts(html):
        doc, found = QTextDocument(), {}
        doc.setHtml(html)
        block = doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                part = it.fragment()
                found[part.text().strip()] = part.charFormat().fontFamilies()
                it += 1
            block = block.next()
        return found
    german = fonts(message_html([line], "de"))
    assert _first(german["你好"], "Yu Gothic UI", "Microsoft YaHei UI") == "Microsoft YaHei UI"
    assert not german["直接"]                                            # the window's own font
    assert _first(fonts(message_html([line], "zh"))["直接"], "Yu Gothic UI", "Microsoft YaHei UI") == "Microsoft YaHei UI"
    assert "font-family" not in message_html([ChatLine("Meg", "привет", "ru", "hallo", True)], "de")
    i18n.set_language("zh")
    assert "font-family" not in message_html([line], "zh")
