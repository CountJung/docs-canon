# 로컬에서는 통과하고 GitHub에서 실패하는 검사

- 갱신일: 2026-12-27
- 검색어: CI, 필수 검사, macOS, 줄바꿈, autocrlf, CP949, strict-warnings, Playwright

한국어 Windows에서 통과한 변경도 영어 환경, 오래된 Python, 느린 장비에서 실패할 수 있다.

## 판단

| 증상 | 원인 | 예방 |
| --- | --- | --- |
| 새 시험이 영어 환경에서만 실패 | 한국어 문구를 비교함 | 작업 ID와 행 번호로 확인하거나 언어를 지정 (BOARD-10, VIEW-1, BOARD-12) |
| Intel macOS에서 시간 초과 | 고정된 10초 한도 | 같은 장비의 기준 처리 시간과 비교 (REL-20) |
| 최소 Python에서만 실패 | 새 버전 전용 인수 사용 | 최소 버전으로 시험 실행 (GATE-1) |
| ZIP과 Git의 파일 내용이 다름 | Windows의 `core.autocrlf` | 묶을 때 `git -c core.autocrlf=false` 사용 (REL-20) |
| 설치기 출력을 읽다가 멈춤 | PowerShell이 CP949로 출력 | UTF-8 출력을 지정 (QA-5) |
| 회귀 시험은 통과했는데 배포 검사가 실패 | `--strict-warnings`가 경고도 실패로 처리 | 커밋 전에 엄격 검사 실행 ([이력 크기](history-and-wiki.md)) |
| Apple silicon 검사가 15분 뒤 취소 | GitHub가 실행 장비를 배정하지 못함 | 필수 검사가 아니므로 나머지 5개 결과로 판단 |
| 새로고침 직후 화면 시험이 포커스를 찾지 못함 | 보드가 시작하는 동안 본문을 숨김 | 요소가 보일 때까지 기다린 뒤 키 입력 (WIKI-1) |
| 흉내 시험은 통과했는데 실제 Mac에서 입력 창이 실패 | 운영체제 명령의 응답만 흉내 내고 스크립트는 실행하지 않음 | 창을 띄우는 문장만 바꾸고 나머지는 실제 운영체제에서 실행 (SEC-5) |

## 결정

- 커밋 전에 전체 회귀 시험과 `--strict-warnings`를 함께 실행한다.
- 새 시험은 `system_language`와 `korean_console`이 영어를 돌려주게 바꾼 스크립트 사본에서도 실행한다. 같은 실수가 세 번 되풀이됐다.
- `main`은 필수 검사 5개를 통과한 커밋만 받는다. 작업 브랜치에서 먼저 검사하고 같은 커밋을 푸시한다.
- 검사 실행을 취소하면 필수인 화면 검사도 함께 취소될 수 있다. `gh run rerun --job`으로 그 작업만 다시 실행한다.

## 근거

- [배포 절차](../RELEASING.md#main에-반영하기)
- BOARD-10, REL-20, GATE-1, SEC-5 [변경 이력](../HISTORY.md)
- VIEW-1과 QA-5 [압축 전 이력](https://github.com/CountJung/docs-canon/blob/3008154d8f3f42f871a64f10dbc3a0e2cd89b221/docs/HISTORY.md)
- 취소 뒤 화면 검사만 다시 실행한 [GitHub 검사](https://github.com/CountJung/docs-canon/actions/runs/51542505567)
- 배정 실패와 엄격 검사 실패 [GitHub 검사](https://github.com/CountJung/docs-canon/actions/runs/51539747670)
