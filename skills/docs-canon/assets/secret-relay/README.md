# 키 보관·전달 도구

DB ID/PW와 API 키를 평문 `.env` 대신 운영체제 저장소에 두고, 승인된 앱을 띄울 때 그 앱의 환경변수로만 넣는다.
사용자가 지시하면 에이전트가 실행한다. 에이전트는 항목 이름만 다루고 값은 보지 않는다. 네트워크는 쓰지 않는다.

## 사용

Windows는 `relay.cmd`, macOS는 `python3 -I secret_relay.py` 뒤에 적는다.

| 할 일 | 명령 |
|---|---|
| 처음 등록(입력 창이 뜸) | `register db` |
| 이미 파일에 있는 값 옮기기 | `import db` |
| 값 바꾸기 | `replace db` |
| 앱 실행 | `run server` |
| 등록 여부 / 삭제 | `status db` / `remove db` |
| 평문 사본 다시 찾기 | `traces db` |

`register`와 `replace`는 사용자가 창에 값을 넣을 때까지 최대 5분 기다린다. 에이전트는 명령 제한 시간을 6분으로 두고, 창이 떴다고 먼저 알린다.
에이전트가 중간에 끊겨도 창은 5분까지 남는다. 그 창에 넣은 값은 저장되니 `status`로 확인한다.

## 설정

`relay.config.json`에 적힌 항목과 앱만 쓴다. 지금 값은 예시다.

- `items`: `secret`은 비밀값의 환경변수 이름이다. ID와 쌍이면 `user`도 적는다. `source`는 옮겨 올 파일, `check`는 등록 뒤 한 번 실행할 확인 앱이다.
- `apps`: `file`은 실행 파일 경로, `items`는 넣어 줄 항목이다. 확인 앱은 접속에 성공하면 종료 코드 0을 돌려주면 된다. 출력은 버린다.

## 처음에 평문을 남기지 않는 방법

- **새 값:** `register`로 바로 넣는다. 파일을 만들지 않는다.
- **이미 파일에 있는 값:** `import`가 사본을 찾아 알리고, 저장한 값을 다시 읽어 대조한 뒤 원본에서 값을 비운다. 이름과 나머지 줄은 그대로 둔다. 확인 앱은 값을 비운 상태에서 실행하고, 실패하면 원본을 되돌린다. 그래서 `.env`를 직접 읽는 앱은 실패로 나온다.
- **`import`가 중간에 끊기거나 `NOTE SOURCE_LEFT_CLEARED`가 나오면** 원본의 값이 비어 있을 수 있다. 값은 저장소에 있으니 `status`로 확인하고 `run`으로 쓴다. 확인 앱은 최대 60초 기다리므로 명령 제한 시간을 2분 이상으로 둔다.
- `TRACE`로 나온 사본은 지우지 않는다. 한 번 평문으로 있던 값은 새로 발급하고 `replace`로 바꾸는 것이 확실하다.

| 표시 | 뜻 |
|---|---|
| `TRACE GIT_HISTORY n` / `GIT_STAGED` | 같은 파일의 커밋 n개 / 스테이징 영역에 값이 있음 |
| `NOTE GIT_NOT_CHECKED` | Git 이력을 확인하지 못함. 사본이 없다는 뜻이 아니다 |
| `TRACE SYNC_FOLDER` | OneDrive, Dropbox 등 동기화 폴더 안의 파일 |
| `TRACE VSCODE_HISTORY n` | VS Code 로컬 기록에 사본 n개 |
| `TRACE SOURCE_OTHER_LINE` | 원본의 다른 줄(주석 등)에 같은 값이 남음 |
| `CHECK PASSED` / `FAILED` | 확인 앱의 성공 / 실패. 실패해도 저장은 돼 있다 |

## 입력 방법과 실행 방식

- 화면이 있으면 입력 창, SSH처럼 터미널만 있으면 가려진 터미널 입력을 쓴다. 둘 다 없으면 묻지 않고 같은 이름의 환경변수를 쓰고, 그것도 없으면 `NO_INPUT_METHOD`로 멈춘다.
- 화면도 터미널도 없는 실행(macOS `launchd` 백그라운드, 서비스 등)에서는 운영체제가 저장소를 막을 수 있다. 등록은 `STORE_UNAVAILABLE`로 멈춘다. `run`은 실행 환경에 같은 이름의 환경변수가 모두 있으면 그 값을 쓰고 표준 오류에 `NOTE STORE_UNAVAILABLE USING_ENVIRONMENT 항목`을 남긴다. 없으면 거절한다. 저장소를 읽을 수 있으면 항상 저장된 값을 쓴다.
- 창을 띄우지 못하면 `INPUT_WINDOW_FAILED`, 사용자가 취소하면 `CANCELLED`가 나온다.
- Windows에서 저장소 접근이 거부되면 `STORE_UNAVAILABLE` 대신 `FAILED PermissionError 5`나 `FAILED Win32Exception 5`처럼 오류 종류와 번호가 나온다. PowerShell판은 창 오류도 `FAILED`로 나온다.
- `relay.cmd`는 Python 3.11 이상을 찾으면 `secret_relay.py`를, 없으면 Windows에 기본으로 있는 PowerShell 5.1로 `secret_relay.ps1`을 쓴다. 설정과 저장 형식이 같아 서로 등록한 항목을 읽는다.
- PowerShell판에는 평문 사본 찾기가 없다. `import`는 되지만 `NOTE TRACES_NOT_CHECKED`가 나온다.
- Windows의 시스템 자격 증명 창은 보호된 창이라 입력을 자동으로 시험할 수 없어 쓰지 않았다. Python판은 Win32 기본 대화 상자, PowerShell판은 Windows Forms 창을 띄운다.
- 저장 위치는 Windows 자격 증명 관리자의 `secret-relay/<service>/<항목>`, macOS는 로그인 키체인이다. ID와 비밀값은 함께 암호화되는 칸에 넣는다.

## 한계

- 앱이 환경변수를 출력하면 값이 보인다.
- 같은 사용자로 도는 다른 프로그램은 저장소에서 값을 꺼낼 수 있다. `relay.config.json`에 앱을 추가하면 값을 볼 수 있으니 이 파일의 변경은 사용자가 확인한다.
- 사본 찾기는 같은 경로의 파일만 본다. 다른 이름으로 복사한 파일, 백업, 원격 저장소, 채팅 기록은 찾지 못한다. 지운 값이 디스크에서 완전히 없어졌다고 보장하지 않는다.
- Windows의 Codex 샌드박스 안에서는 자격 증명 관리자 접근이 거부된다. 샌드박스 밖에서 실행한다.
- 한 항목은 ID와 비밀값을 합쳐 약 1,900바이트까지 저장한다.
- Windows 11과 macOS 27에서 가짜 값으로 시험했다. macOS 입력 창은 사람이 취소와 승인을 눌러 확인했다. 실제 SSH 접속과 잠긴 키체인은 아직 시험하지 않았다. 새 PC에서는 쓰기 전에 가짜 값으로 시험한다. Linux 저장소는 지원하지 않는다.

## 시험

`python test_secret_relay.py` (Windows 또는 macOS, Python 3.11 이상, Git). 가짜 값과 `secret-relay/TEST-...` 항목만 쓰고 지운다. Windows에서는 입력 창이 몇 번 떴다가 닫힌다. macOS에서는 입력 창과 PowerShell 시험을 건너뛴다.
