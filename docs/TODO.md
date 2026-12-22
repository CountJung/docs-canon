# Open work

Use [GitHub Issues](https://github.com/CountJung/docs-canon/issues) to propose a change. Track accepted work here with a stable ID. Move completed work to [version history](HISTORY.md).

| 우선순위 | 상태 | ID | 작업 | 담당 | 다음 행동 | 완료 조건 | 근거 | 갱신일 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P3 | 예정 | [ENV-2](#env-2) | 검사기와 설치기 안내를 사용자 언어로 표시 | 에이전트 | 한국어로 고정된 메시지를 조사한다 | 한국어·영어 환경의 출력 대조 | 보드 안내와 검사 결과가 한국어로 고정됨 | 2026-12-23 |
| P3 | 예정 | [QA-4](#qa-4) | 회귀 시험 시간 단축 | 에이전트 | 느린 시험의 원인을 측정한다 | 같은 시험 수를 유지하며 doctor 시간을 줄인 전후 기록 | `test_check_docs.py` 단독 116초 | 2026-12-23 |

## ENV-2

칸반 화면은 한국어와 영어를 지원하지만 `--board ensure` 안내, 문서 검사 결과, 두 설치기의 메시지는 한국어로 고정돼 있다. 다른 언어를 쓰는 사용자나 에이전트가 실패 원인을 읽기 어렵다.

## QA-4

2026-12-23 Windows, Python 3.13 기준이다. 시험 파일을 병렬로 실행해도 `test_check_docs.py` 111건이 116초, `test_init_project.py` 8건이 28초 걸렸다. 설치할 때마다 doctor가 전체 시험을 실행하므로 설치 시간에 그대로 더해진다.
