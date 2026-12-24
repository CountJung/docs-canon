# 보드가 고르는 프로젝트 폴더

- 갱신일: 2026-12-24
- 검색어: 최상위, 하위 폴더, 모노레포, cwd, identity

훅과 에이전트가 서로 다른 폴더를 프로젝트로 고르면 같은 TODO가 다른 보드로 열린다.

## 판단

보드는 프로젝트 폴더와 작업 문서 경로로 구분한다. TODO가 같아도 프로젝트 폴더가 다르면 다른 보드다. Git 최상위에 작업 목록이 없는 저장소에서 훅은 최상위를, 에이전트는 하위 폴더를 골랐다.

## 결정

- 최상위나 그 `docs`에 작업 목록이 있으면 최상위를 쓴다. 하위 폴더의 README가 저장소 세션을 돌리지 않는다.
- 최상위에 작업 목록이 없으면 진입 문서와 `docs/TODO.md`가 있는 가장 가까운 폴더를 쓴다.
- 하위 프로젝트가 여러 개면 추정하지 않는다. 사용할 폴더를 직접 지정한다.
- 상위 폴더에서 시작한 대화는 에이전트가 `--board ensure`를 실행할 때 연결한다.

## 근거

- BOARD-11 회귀 시험 [test_board_extensions.py](../../skills/docs-canon/scripts/test_board_extensions.py)
- 판정 코드 [board_origin.py](../../skills/docs-canon/scripts/board_origin.py)
- SESSION-1과 APP-2-3의 [압축 전 이력](https://github.com/CountJung/docs-canon/blob/3008154d8f3f42f871a64f10dbc3a0e2cd89b221/docs/HISTORY.md)

## 변경 이력

| 날짜 | 이전 | 개선 |
| --- | --- | --- |
| 2026-12-23 | 상위 폴더에서 시작한 Claude 대화의 대상을 알 수 없음 | 마지막으로 명시한 저장소 하나로 연결 (APP-2-3) |
| 2026-12-24 | 항상 Git 최상위를 선택 | 최상위에 작업 목록이 없으면 하위 프로젝트를 선택 (BOARD-11) |
