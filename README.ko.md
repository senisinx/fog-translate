# Fog Translate

[English](README.md) · [Deutsch](README.de.md) · [Italiano](README.it.md) · [Русский](README.ru.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · **한국어**

Fog Translate는 플레이하는 동안 Dead by Daylight 채팅을 번역합니다. 채팅 영역을 한 번만 지정하면, 다른 언어로 된 새 메시지가 번역되어 채팅 바로 위의 작은 창에 표시됩니다. Windows용이며, 프로그램은 무료이고 자체 계정이 필요 없습니다.

**[최신 버전 다운로드](https://github.com/senisinx/fog-translate/releases/latest)** · [웹사이트](https://fogforge.app/translate/) · [설명서(영어)](docs/MANUAL.md)

> **비공식 팬 도구입니다 – 사용에 따른 책임은 본인에게 있습니다.** Fog Translate는 Behaviour Interactive, Epic Games(Easy Anti-Cheat) 및 번역 서비스 제공업체와 아무런 제휴 관계가 없으며, 이들의 **승인을 받지 않았습니다**. **경고나 이용 정지를 받지 않는다는 보장은 없습니다.** 어떠한 보증이나 책임 없이 제공됩니다. 이용 약관은 [`LICENSE`](LICENSE)에 있습니다(모든 권리 보유, [한국어 번역](installer/terms/terms_ko.txt)). 무엇을 읽고 무엇을 하지 않는지는 [페어 플레이](#페어-플레이)를 참조하세요.

*이 페이지는 번역본입니다. 차이가 있는 경우 [영어판](README.md)이 적용됩니다.*

## 기능

- **모든 문자를 읽습니다:** 키릴 문자, 한국어, 일본어, 중국어, 악센트가 있는 라틴 문자 등. 언어는 자동으로 인식합니다.
- **13개 언어로 번역합니다:** 독일어, 영어, 프랑스어, 스페인어, 이탈리아어, 포르투갈어, 폴란드어, 러시아어, 튀르키예어, 네덜란드어, 중국어(간체), 일본어, 한국어.
- **방해하지 않습니다:** 클릭은 번역을 통과해 게임에 전달되고, 번역은 채팅과 함께 사라집니다.
- **서비스 선택:** 자신의 API 키로 Claude, Gemini, ChatGPT를 쓰거나, 자신의 PC에서 Ollama를 사용합니다.

프로그램 화면은 영어, 독일어, 이탈리아어, 러시아어, 중국어, 일본어, 한국어를 지원합니다. [Fog Scout](https://github.com/senisinx/fog-scout)와 별개로 동작하며 동시에 사용할 수도 있습니다.

## 설치

1. [최신 릴리스](https://github.com/senisinx/fog-translate/releases/latest)에서 `FogTranslate-Setup-<버전>.exe`를 다운로드합니다.
2. 파일을 실행합니다. 설치 프로그램에는 서명이 없으므로 Windows SmartScreen이 경고를 표시할 수 있습니다: ‘추가 정보’ → ‘실행’. 이 페이지에서 받은 파일에만 그렇게 하세요. 먼저 [다운로드를 확인](SECURITY.md#check-a-download--download-prüfen)할 수도 있습니다. 관리자 권한은 필요 없습니다.
3. 이용 약관에 동의합니다. 처음 시작하면 설정 도우미가 서비스와 API 키 설정을 도와줍니다.

시작 후 Fog Translate는 GitHub에 새 버전을 확인하며, 기본 설정에서는 동의한 경우에만 설치합니다(‘옵션’).

## 첫 단계

1. 서비스와 읽고 싶은 언어를 선택합니다. API 키를 입력하고 안내를 확인합니다.
2. 채팅이 보이는 로비에서 Dead by Daylight를 열고 ‘채팅 영역 지정’을 클릭합니다. 입력란(영어판 게임에서는 ‘Enter text…’)을 포함한 채팅 전체를 가장 긴 줄보다 조금 넓게 상자로 감쌉니다.
3. ‘저장’을 클릭합니다. 그러면 번역이 자동으로 시작됩니다. 시작되지 않으면 ‘시작’을 클릭하세요.

`Ctrl+Alt+T`로 번역을 숨기거나 다시 표시합니다. 원하면 상대방의 언어로 답장을 제안합니다. 클릭하거나 `Ctrl+Shift+1`, `2`, `3`으로 그중 하나를 복사합니다.

## 서비스와 비용

| 서비스 | 필요한 것 | 비용 |
|---|---|---|
| **Claude** (Anthropic) | [API 키](https://console.anthropic.com) | 요청당 1센트의 몇 분의 일(Haiku), 약 0.5~1센트(Opus) |
| **Gemini** (Google) | [결제가 활성화된](https://aistudio.google.com/billing) Google 프로젝트의 [API 키](https://aistudio.google.com/apikey), 18세 이상 | 요청당 보통 1센트 미만(Flash) |
| **ChatGPT** (OpenAI) | 잔액이 있는 [API 키](https://platform.openai.com/api-keys). ChatGPT 구독에는 포함되지 않습니다 | 요청당 1센트의 몇 분의 일(GPT Luna) |
| **Ollama**(자신의 PC) | [Ollama](https://ollama.com)와 이미지 모델, 적합한 그래픽 카드 | 없음 |

비용은 제공업체에 직접 지불하며, 금액은 추정치입니다. 채팅이 바뀌었을 때만 요청을 보내며 하루 최대 300회입니다. 이 일일 한도는 변경할 수 있습니다.

## 요구 사항

- Windows 10 또는 11(64비트), 창 모드 또는 ‘전체 창 모드’로 실행하는 Dead by Daylight.
- 인터넷 연결과 API 키, 또는 Ollama. Ollama에서 `qwen2.5vl:7b`를 쓰려면 8GB 이상의 그래픽 카드가 필요합니다.

## 자주 묻는 질문

**이것 때문에 이용 정지를 당할 수 있나요?** 그렇지 않다고는 아무도 약속할 수 없습니다. 결정은 BHVR이 합니다. 이 위험을 감수하고 싶지 않다면 Fog Translate를 사용하지 마세요.

**아무것도 번역되지 않습니다.** 창 위쪽 줄에 무엇이 빠졌는지 표시되며, ‘이동’을 누르면 해당 위치로 갑니다. ‘마지막 캡처 보기’는 마지막으로 보낸 이미지를 보여 줍니다. 줄이 잘려 있으면 영역을 조금 더 넓게 다시 지정하세요.

**번역은 항상 맞나요?** 아니요. AI 모델이 메시지를 잘못 읽거나 잘못 번역할 수 있으므로, 누군가를 신고할 때처럼 중요한 경우에는 번역에만 의존하지 마세요.

**내 방송 시청자에게 번역이 보이나요?** 네. ‘스크린샷과 녹화에서 번역 숨기기’를 선택하면 보이지 않습니다.

**내 데이터는 어디에 있나요?** `%LOCALAPPDATA%\FogTranslate`에 있습니다. 제거(Windows 설정 → 앱)해도 이 폴더는 남으므로 직접 삭제하세요.

## 페어 플레이

**하지 않는 것:** 게임에 입력을 보내지 않고, 채팅에 아무것도 쓰지 않으며, 게임 프로세스나 그 메모리에 접근하지 않고, 게임 파일을 읽거나 변경하지 않습니다.

**읽는 것:** 지정한 영역의 화면 픽셀, 그리고 게임을 찾고 다른 창이 채팅을 가리는지 확인하기 위한 창 정보입니다.

**규정에 대하여:** 번역 오버레이에 대한 공식 승인은 알려진 바 없으며, Fog Translate는 승인되지 않았습니다. 결정은 Behaviour가 합니다. 게임 규칙을 지키는 것은 본인의 책임입니다.

## 개인정보

Claude, Gemini, ChatGPT를 사용하면 지정한 영역의 이미지가 선택한 제공업체로 전송됩니다. **다른 플레이어의 이름과 메시지가 보일 수 있으며**, 그들은 이 사실을 모릅니다. Ollama를 사용하면 이미지는 PC에 남습니다.

Fog Translate에는 자체 서버, 계정, 원격 측정, 광고가 없습니다. 이미지, 메시지, 번역을 저장하지 않습니다. API 키는 Windows(DPAPI)로 암호화하여 저장합니다. 그 밖에 업데이트를 위해 인터넷에 연결합니다(GitHub). 자세한 내용(영어): [`PRIVACY.md`](PRIVACY.md#privacy-policy--fog-translate).

## 문제 신고

- **오류와 아이디어:** [이슈를 등록](https://github.com/senisinx/fog-translate/issues)해 주세요. 로그 `fogtranslate.log`는 위에서 말한 폴더에 있습니다. 오류 메시지에 Windows 사용자 이름이 들어 있을 수 있으니 공유하기 전에 확인하세요.
- **채팅 이미지**에는 플레이어 이름이 보입니다. 공유하기 전에 알아볼 수 없게 가리세요.
- **보안 문제:** 비공개로 신고해 주세요. [`SECURITY.md`](SECURITY.md)를 참조하세요.

## 소스 코드에서 실행

개발자용입니다. 그 외에는 설치 프로그램을 사용하세요. Python 3.12~3.14를 준비하고 저장소를 복제한 뒤 `start.bat`을 실행합니다. 자체 환경을 만듭니다. `main` 브랜치가 공개된 상태입니다. 업데이트가 중간에 끊겨 `start.bat` 자체가 손상된 경우(아무 일도 일어나지 않거나 오류로 끝남) 프로그램 폴더에서 `.venv\Scripts\python.exe -I .git\fogtranslate-repair.py --repair` 를 실행하세요. 그래도 해결되지 않거나 파일이 없으면 저장소를 다시 복제하세요. 설정은 다른 곳에 있어 그대로 유지됩니다. 테스트: `python -m pytest tests`.

## 라이선스

Copyright (c) 2026 senisinx. 모든 권리 보유. Fog Translate는 무료로 사용할 수 있고, **수정하지 않은** 상태로 무료로 공유할 수 있습니다. 이 페이지의 링크를 공유하는 것이 가장 쉽습니다. 수정하거나 수정한 버전을 공개하려면 서면 허락이 필요하며, 판매는 허용되지 않습니다. 제3자 구성 요소에는 자체 라이선스가 적용됩니다: [`THIRD_PARTY.md`](THIRD_PARTY.md). [`LICENSE`](LICENSE)의 조건이 적용됩니다.

Dead by Daylight는 Behaviour Interactive의 상표입니다.
