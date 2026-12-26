"""FTR-0005 (1.0): the setup brings the license text of every part, and PRIVACY.md names every connection."""
import hashlib
import importlib.metadata
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "installer"))

import license_texts  # noqa: E402


def _read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as fh:
        return fh.read()


def _packages():
    return dict(re.findall(r"^([A-Za-z][\w.-]*)==([\w.]+)", _read("requirements.txt"), re.M))


def test_every_packaged_library_has_its_license_text():
    for name in _packages():
        found = license_texts.of_package(name)
        assert all(to.startswith("licenses/") and os.path.getsize(src) > 200 for to, src in found), name
    for name in license_texts.BUILD:                       # there where the setup is built, not where only tests run
        try:
            importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue
        assert license_texts.of_package(name)
    assert [to for to, _ in license_texts.of_python()] == ["licenses/Python/LICENSE.txt", "licenses/Python-third-party.txt"]


def test_a_library_without_a_text_stops_the_build(monkeypatch, tmp_path):
    # Qt's packages bring only the text of the paid license: without the fixed texts they count as missing
    monkeypatch.setattr(license_texts, "FIXED", {})
    with pytest.raises(license_texts.Missing):
        license_texts.of_package("PySide6_Essentials")
    # any new package that brings none
    info = tmp_path / "newlib-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: newlib\nVersion: 1.0\n", encoding="utf-8")
    (tmp_path / "newlib.py").write_text("", encoding="utf-8")
    (info / "RECORD").write_text("newlib.py,,\nnewlib-1.0.dist-info/METADATA,,\nnewlib-1.0.dist-info/RECORD,,\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    names = license_texts.packaged([("newlib", str(tmp_path / "newlib.py"), "PYMODULE")])
    assert names == {"newlib"}                             # found by what is packaged, not by a list to keep up
    with pytest.raises(license_texts.Missing):
        license_texts.of_package("newlib")
    with pytest.raises(license_texts.Missing):
        license_texts.of_python(str(tmp_path))


def test_the_build_uses_what_was_packaged():
    spec = _read("installer", "fogtranslate.spec")
    assert "license_texts.packaged(a.pure, a.binaries, a.datas)" in spec and '"PRIVACY.md"' in spec
    assert spec.index("license_texts.everything(") < spec.index("COLLECT(")


def test_the_gnu_texts_are_the_original_ones():
    for name, want in (("LGPL-3.0.txt", "e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118"),
                       ("GPL-3.0.txt", "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986")):
        with open(os.path.join(license_texts.HERE, name), "rb") as fh:
            assert hashlib.sha256(fh.read()).hexdigest() == want, name


def test_the_qt_texts_and_source_links_are_those_of_the_version_used():
    """A new PySide6: run tools/license_texts.py again and change the links."""
    versions = _packages()
    qt = versions["PySide6_Essentials"]
    assert versions["shiboken6"] == qt
    text = _read("installer", "licenses", "Qt-third-party.txt")
    assert text.startswith("Code of others inside Qt %s and Qt for Python %s," % (qt, qt))
    for part in ("Freetype", "HarfBuzz", "LibPNG", "LibJPEG", "libtiff", "libwebp", "PCRE2", "zlib", "Unicode"):
        assert part in text, part
    third = _read("THIRD_PARTY.md")
    for repo in ("qtbase", "qtsvg", "qtimageformats"):
        assert "/qt/%s/%s/submodules/%s-everywhere-src-%s.tar.xz" % (qt.rsplit(".", 1)[0], qt, repo, qt) in third
    assert "pyside-setup.git/tag/?h=v" + qt in third
    for name, version in versions.items():
        assert re.search(r"\| %s \|" % re.escape(version), third), (name, version)


def test_the_terms_allow_replacing_the_lgpl_libraries():
    """FOG-0010 R-07: the LGPL forbids terms that rule this out – said in every language the setup shows."""
    texts = [_read("installer", "terms", n) for n in sorted(os.listdir(os.path.join(ROOT, "installer", "terms")))]
    assert len(texts) == 7
    for text in texts:
        last = text.split("\n8. ", 1)[1]
        assert "LGPL" in last and "PySide6" in last
    assert _read("LICENSE").count("LGPL") == 2


# ---------------------------------------------------------------- PRIVACY.md
def test_the_privacy_text_names_every_address_the_program_talks_to():
    from fogtranslate import claude, gemini, ollama, openai, relupdate, update
    german, english = _read("PRIVACY.md").split("\n# Privacy Policy – Fog Translate\n")
    hosts = {re.match(r"https://([^/]+)", u)[1] for u in (claude.HOST, gemini.HOST, openai.HOST, relupdate.API,
                                                         relupdate.DOWNLOAD_PREFIX, update.VERSION_URL)}
    hosts |= {ollama.HOST, "pypi.org"}
    for half in (german, english):
        for host in hosts:
            assert "`%s`" % host in half, host
        for word in ("settings.json", "fogtranslate.log", "crash.txt", "settings.json.broken", "DPAPI", "Ollama",
                     relupdate.USER_AGENT, "%LOCALAPPDATA%\\FogTranslate", "ANTHROPIC_API_KEY", "GEMINI_API_KEY",
                     "OPENAI_API_KEY", "https://github.com/senisinx/fog-translate/issues"):
            assert word in half, word
    assert "@" not in german + english                     # no address of a person


def test_the_privacy_text_is_linked():
    from fogtranslate import services
    assert services.PRIVACY_URL.endswith("/blob/main/PRIVACY.md")
    assert "(PRIVACY.md" in _read("README.md") and "(PRIVACY.md" in _read("README.en.md")
    assert "services.PRIVACY_URL" in _read("fogtranslate", "app.py")
