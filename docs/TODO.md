# Open work

Use [GitHub Issues](https://github.com/CountJung/docs-canon/issues) to propose a change. Track accepted work here with a stable ID. Move completed work to [version history](HISTORY.md).

| 우선순위 | 상태 | ID | 작업 | 담당 | 다음 행동 | 완료 조건 | 근거 | 갱신일 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | 진행 중 | [CHK-1](#chk-1) | 저장소 하위 폴더에서 `--changed`가 변경을 놓침 | Claude | Git 경로를 검사 루트 기준으로 읽는다 | 하위 폴더의 깨진 링크와 바뀐 ID를 찾는 회귀 시험 통과 | 임시 저장소에서 재현 | 2026-12-23 |
| P1 | 착수 가능 | [SEC-2](#sec-2) | 외부 스킬 검토가 보이지 않는 문자를 통과시킴 | Claude | 숨은 문자를 거절하고 HTML 주석 위치를 알린다 | 문자 종류별 거절과 정상 지침 통과 시험 | 제로폭·태그 문자로 재현 | 2026-12-23 |
| P2 | 착수 가능 | [INST-1](#inst-1) | macOS·Linux 설치기의 불필요한 재설치와 지침 링크 교체 | Claude | 캐시 제외와 링크 보존을 적용한다 | 재설치와 링크 유지 확인을 배포 검사에 추가 | 임시 프로필에서 재현 | 2026-12-23 |
| P3 | 착수 가능 | [QA-3](#qa-3) | 직접 실행하면 시험 0건으로 끝나는 시험 파일 | Claude | 실행 진입점을 추가한다 | 모든 시험 파일의 직접 실행 확인 | 세 파일에서 재현 | 2026-12-23 |
| P3 | 예정 | [QA-4](#qa-4) | 회귀 시험 시간 단축 | 에이전트 | 느린 시험의 원인을 측정한다 | 같은 시험 수를 유지하며 doctor 시간을 줄인 전후 기록 | `test_check_docs.py` 단독 116초 | 2026-12-23 |

## CHK-1

`git diff --name-only`와 `git show HEAD:<경로>`는 저장소 최상위를 기준으로 삼는다. 검사 루트가 하위 폴더이면 바뀐 파일의 경로가 어긋난다. 새로 깨진 링크가 기존 오류로 분류되고 종료 코드는 0이 된다.

## SEC-2

`--skills inspect`와 `link`는 양방향 제어 문자를 거절하지만 제로폭 문자, 태그 문자, 보충 이체자 선택자는 통과시킨다. HTML 주석도 별도 표시가 없다. 검토자가 화면에서 볼 수 없는 지시가 연결될 수 있다.

## INST-1

`install-global.sh`는 `__pycache__`만 달라도 설치본 전체를 백업하고 다시 설치한다. Windows 설치기는 이 파일을 비교에서 뺀다. `--with-rules`는 심볼릭 링크인 전역 지침 파일을 일반 파일로 바꿔 원본과의 연결을 끊는다.

## QA-3

`test_board_extensions.py`, `test_board_queue.py`, `test_skill_intake.py`를 직접 실행하면 시험 없이 종료 코드 0을 낸다. doctor는 전체를 탐색하므로 배포 검사에는 영향이 없다.

## QA-4

2026-12-23 Windows, Python 3.13 기준이다. 시험 파일을 병렬로 실행해도 `test_check_docs.py` 111건이 116초, `test_init_project.py` 8건이 28초 걸렸다. 설치할 때마다 doctor가 전체 시험을 실행하므로 설치 시간에 그대로 더해진다.
