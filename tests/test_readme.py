"""The README is short; the long texts are the manual in docs/. Its links lead somewhere, all seven languages say the same,
the names of buttons are the program's, and what protects users and author stands in the README itself."""
import os
import re
import urllib.parse

import pytest

from fogtranslate import i18n, services
from fogtranslate.config import DEFAULTS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODES = ("en", "de", "it", "ru", "zh", "ja", "ko")
NAME = {c: "README.md" if c == "en" else "README.%s.md" % c for c in CODES}
READMES = tuple(NAME.values())
DOCS = READMES + ("docs/MANUAL.md", "docs/HANDBUCH.de.md")
MAX_BYTES = 15 * 1024
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
BUTTONS = ("Mark chat area", "Save", "Start", "Show me", "Show last capture", "Hide the translation in screenshots and recordings",
           "Options")

LEGAL = {
    "en": ("Unofficial fan tool – use at your own risk.", "is not approved by them", "no guarantee against warnings or bans",
           "without warranty and without liability", "does not access the game process", "Fog Translate is not approved. The decision is Behaviour's.",
           "It can show other players' names and messages", "18 or older", "selling it is not permitted"),
    "de": ("Inoffizielles Fan-Tool – Nutzung auf eigene Gefahr.", "von ihnen nicht genehmigt", "keine Garantie gegen Verwarnungen oder Sperren",
           "ohne Gewähr und ohne Haftung", "greift nicht auf den Spielprozess", "Fog Translate ist nicht freigegeben. Den Entscheid trifft Behaviour.",
           "Es kann Namen und Nachrichten anderer Spieler zeigen", "ab 18 Jahren", "Verkaufen ist nicht gestattet"),
    "it": ("Strumento non ufficiale creato da un fan – usalo a tuo rischio.", "non è approvato da loro",
           "Non c'è alcuna garanzia contro avvertimenti o ban.", "senza garanzie e senza responsabilità", "non accede al processo del gioco",
           "Fog Translate non è approvato. La decisione spetta a Behaviour.", "Può mostrare nomi e messaggi di altri giocatori", "dai 18 anni",
           "la vendita non è consentita", "In caso di differenze vale la [versione inglese](README.md)"),
    "ru": ("Неофициальный фанатский инструмент – используйте на свой риск.", "не одобрен ими",
           "Нет никаких гарантий от предупреждений или блокировок.", "без гарантий и без ответственности", "не обращается к процессу игры",
           "Fog Translate не одобрен. Решение принимает Behaviour.", "могут быть имена и сообщения других игроков", "от 18 лет",
           "продажа не допускается", "При расхождениях действует [английская версия](README.md)"),
    "zh": ("非官方粉丝工具，使用风险自负。", "未经其认可", "不保证不会受到警告或封禁。", "不提供任何担保，也不承担责任", "不访问游戏进程",
           "Fog Translate 也未经认可。决定权在 Behaviour。", "图片中可能有其他玩家的名字和消息", "年满 18 岁", "禁止出售",
           "如有出入，以 [英文版](README.md) 为准"),
    "ja": ("非公式のファンツールです。自己責任でご利用ください。", "承認も受けていません", "警告や BAN を受けないという保証はありません。",
           "無保証で提供され、作者は責任を負いません", "ゲームのプロセスやそのメモリにアクセスせず",
           "Fog Translate は承認されていません。判断するのは Behaviour です。", "ほかのプレイヤーの名前やメッセージが写ることがあり", "18 歳以上",
           "販売は認められません", "相違がある場合は [英語版](README.md) が適用されます"),
    "ko": ("비공식 팬 도구입니다 – 사용에 따른 책임은 본인에게 있습니다.", "승인을 받지 않았습니다", "경고나 이용 정지를 받지 않는다는 보장은 없습니다.",
           "어떠한 보증이나 책임 없이 제공됩니다", "게임 프로세스나 그 메모리에 접근하지 않고",
           "Fog Translate는 승인되지 않았습니다. 결정은 Behaviour가 합니다.", "다른 플레이어의 이름과 메시지가 보일 수 있으며", "18세 이상",
           "판매는 허용되지 않습니다", "차이가 있는 경우 [영어판](README.md)이 적용됩니다"),
}


def _read(name):
    with open(os.path.join(ROOT, *name.split("/")), encoding="utf-8") as fh:
        return fh.read()


def _links(text):
    return [urllib.parse.unquote(x) for x in LINK.findall(text)]


def _anchors(text):
    """The anchors GitHub makes of the headings: lower case, letters, digits, _, - and spaces (as -)."""
    return {re.sub(r"[^\w\- ]", "", m.lower()).replace(" ", "-") for m in re.findall(r"^#{1,6} +(.+?)\s*$", text, re.M)}


@pytest.mark.parametrize("code", CODES)
def test_the_readme_is_short_and_says_what_protects_users_and_author(code):
    text = _read(NAME[code])
    assert len(text.encode("utf-8")) <= MAX_BYTES                  # long texts belong in the manual
    assert not re.search(r"\b(since|seit|ab|from) \d\.\d", text)   # no version history
    assert _links(text).count("docs/HANDBUCH.de.md" if code == "de" else "docs/MANUAL.md") == 1
    plain = " ".join(text.replace("**", "").split())
    assert [x for x in LEGAL[code] if x not in plain] == []
    assert plain.index(LEGAL[code][0]) < 1500                      # high up, before the steps to install it
    if code not in ("en", "de"):                                   # the terms the setup shows in this language
        assert "installer/terms/terms_%s.txt" % code in _links(text)


@pytest.mark.parametrize("name", DOCS)
def test_every_relative_link_and_anchor_leads_somewhere(name):
    links = [x for x in _links(_read(name)) if not re.match(r"[a-z]+:", x)]
    assert len(links) >= 4
    for link in links:
        path, _, anchor = link.partition("#")
        target = os.path.normpath(os.path.join(os.path.dirname(name), path)).replace(os.sep, "/") if path else name
        assert not target.startswith("..") and os.path.isfile(os.path.join(ROOT, *target.split("/"))), link
        assert not anchor or anchor in _anchors(_read(target)), link


@pytest.mark.parametrize("code", CODES)
def test_every_language_has_the_same_parts_and_leads_to_the_others(code):
    text = _read(NAME[code])
    row = text.splitlines()[2]
    assert _links(row) == [n for n in READMES if n != NAME[code]] and row.count("**") == 2
    english, other = (_read(n).split("\n", 3)[3] for n in ("README.md", NAME[code]))        # below the row of languages
    for part in ("\n## ", "\n| ", "\n- ", "\n1. ", "\n2. ", "\n3. ", "\n**"):
        assert english.count(part) == other.count(part), part
    outside = [sorted(x for x in _links(t) if x.startswith("https:")) for t in (english, other)]
    assert outside[0] == outside[1]


@pytest.mark.parametrize("code", CODES)
def test_buttons_services_and_numbers_are_the_programs(code):
    text = _read(NAME[code])
    table = i18n.table(code) if code in i18n.LANGS else {}         # the window is not in German: English names there
    assert [k for k in BUTTONS if table.get(k, k) not in text] == []
    assert [k for k in ("Claude", "Gemini", "ChatGPT", "Ollama") if "\n| **%s**" % k not in text] == []
    assert len(services.SERVICES) == 4 and " %d" % DEFAULTS["daily_cap"] in text
    assert re.findall(r"3\.1\d", text) == ["3.12", "3.14"]
