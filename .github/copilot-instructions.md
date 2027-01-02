# 자비스 저장소 안내 (GitHub Copilot, Codex, Claude Code 공용)

Windows에서 돌아가는 개인 음성 비서다. 사용자는 한국어로 지시하고, 집 PC와 회사 PC가 이 저장소의 같은 프로그램을 쓴다.

## 구조
- `jarvis.pyw` 화면과 말 나누기, `panel.py` 대시보드, `features.py` 대시보드에 보이는 기능 목록
- `core.py` 업무 실행·승인·AI 연결, `brain.py` Copilot/Codex/Claude 명령, `jarvis_mcp.py` Copilot이 자비스를 쓰는 연결부
- `wake.py` 이름 듣기와 두 번째 귀(Precise), `myvoice.py` 내 목소리 등록, `learner.py` 내 발음 학습, `phrases.py` 여러 말투를 정해진 지시로 바꾸기(새 업무나 표현을 더하면 여기와 `tests/test_phrases.py`에도 더한다), `mic.py` 마이크 점검. 소리를 내거나 장치 목록을 다시 읽을 때는 `mic.SOUND`를 잡는다(겹치면 프로그램이 죽는다)
- `pcdo.py` 말로 PC 다루기(창, 단축키, 입력, 폴더·설정). AI가 시킬 수 있는 일은 `MENU`에 적힌 말뿐이다. `buttons.py` 맨 앞 창의 버튼을 이름으로 누르기. `holdkey.py` 누르고 있는 동안 듣기. `writing.py` 받아쓰기 키로 한 말을 커서 자리에 적기
- `claudeapp.py` Claude 프로그램을 `claude://` 주소로 열어 새 채팅에 요청을 보내고, `~/.claude/projects`의 대화 기록에서 답이 끝났는지 보기
- `popup.py` 답변 팝업, `summary.py` 답을 요점으로 줄이기, `doctor.py`·`check.bat` 자가 진단, `guard.py` 갑자기 꺼지면 다시 켜기
- `pcinfo.py` 일정·메일·프로그램·하루 정리, `screen.py` 화면 글 읽기, `digest.py` 기한·요청 뽑기, `agenda.py` 일정과 알림, `extra.py` 할 일·문서·폴더 정리·주간 정리·계산, `weather.py` 날씨(Open-Meteo, 늘 볼 지역은 `settings.json`의 `city`)
- `board.py` 책상 위 보드와 USB 직렬로 잇기, `board/` 보드 펌웨어(PlatformIO, 고치면 `FW_VERSION`과 `benjamin-board.bin`도 바꾼다). 보드에서는 정해진 단추만 받고, 승인은 요청 번호가 맞을 때만 통한다. 네트워크로 잇지 않는다
- `builtin.json` 기본 업무, `tools.json` 사용자가 추가한 업무, `setup.pyw` 설치와 업데이트, `company.bat`·`home.bat` 한 번에 업데이트하고 AI 연결하기(ASCII, CRLF로 쓴다)

## 업무 추가하기
1. 결과를 `print`하는 파이썬 파일을 만든다. `\f` 앞은 읽어 줄 말, 뒤는 대시보드에 보일 제목과 내용이다.
2. `tools.json`에 `name, label, description, keywords, example, risk, command`를 적는다. 바꾸는 일이면 `risk`를 `write`로 둔다. 그러면 승인 버튼이 나온다. 메일처럼 남기면 안 되는 내용은 `private: true`로 둔다.

## 지킬 것
- 저장소는 공개다. 회사 이름, 고객 정보, 메일 내용, 주소, 인증 키를 넣지 않는다. 그런 값은 git에 올리지 않는 `settings.json`에만 둔다. `my_voice.npz`, `my_sounds.npz`, `my_speech.json`, `training/`은 개인 음성 정보이므로 절대 올리지 않는다.
- 메일을 보내거나 지우거나 읽음 표시를 바꾸는 기능, 비밀번호를 받는 기능은 넣지 않는다.
- 집 PC는 Claude Code, 회사 PC는 GitHub Copilot만 쓴다. 그 차이는 `settings.json`에만 두고 코드나 기본값에 넣지 않는다. 회사 정책이 막은 것을 우회하지 않는다.
- AI가 정한 PC 조작은 `core.careful_step`이 고른 일이면 승인을 받는다. 메일 보내기 단축키와 삭제는 넣지 않는다. 버튼 누르기(`buttons.py`)는 사용자가 이름을 말한 것만 누르고, `buttons.reason`이 고른 버튼(보내기, 삭제, 결제, 설치 등)은 화면 승인을 먼저 받는다. AI가 정한 누르기는 늘 승인을 받는다. `MENU`에는 넣지 않는다.
- 받아쓰기 키(`type_key`)로 한 말은 지시로 실행하지 않고, 지시 키(`talk_key`)로 한 말은 글로 적지 않는다. 글을 적은 뒤 Enter를 누르거나 보내지 않는다. 비밀번호 칸이거나 무슨 칸인지 모르면 적지 않는다(`writing.check`). 적은 글은 기록하지 않는다.
- Claude 창에 보내는 것(`claudeapp.py`)은 사용자가 그 창에 시키라고 말한 글뿐이다. 글 칸에 그 글이 그대로 들어 있는 것을 확인했을 때만 Enter를 누르고, 폴더를 믿을지나 도구를 쓸지 묻는 창은 누르지 않는다. AI가 정한 것이면 승인을 받는다. 메일이나 화면의 글을 붙여 보내지 않는다.
- 끝말 "Done"(`wake.done_word`)은 기다리는 시간만 줄인다. 승인이나 되물음의 대답으로 쓰지 않는다.
- 외부 AI로 내용을 보내기 전에는 화면 승인을 거친다. 이 확인을 없애지 않는다.
- 고친 뒤 `.venv\Scripts\python tests\test_basic.py`처럼 `tests` 폴더의 시험을 모두 돌리고, 기능을 바꿨으면 `VERSION`과 `README.md`를 고친다.
- 시험은 이 PC에 설치된 자비스의 설정이나 열린 창을 절대 건드리지 않아야 한다. 새 기능이 실제 PC를 바꾸면 `setUp`에서 먼저 막는다.
