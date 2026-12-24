# 릴리즈 게시 절차

설치할 스킬은 [skills/docs-canon](../skills/docs-canon/)에 둔다. 저장소 메타데이터, 배포 자동화와 개인 설정은 이 폴더 밖에 둔다. Git 태그로 원본을 식별한다. 배포 ZIP의 최상위에는 스킬 파일을 담은 `docs-canon/` 폴더 하나만 둔다.

## 준비

1. 버전은 `MAJOR.MINOR.PATCH` 형식으로 정한다. 호환되는 수정은 패치, 호환되는 기능 추가는 마이너, 호환성이 깨지는 변경은 메이저 버전을 올린다. 공개한 태그는 옮기지 않는다.
2. [남은 작업](TODO.md)을 검토한다. 패키지 사용법, `scripts/check_docs.py`의 `BOARD_VERSION`, `scripts/board_chat.py`의 클라이언트 버전과 [저장소 README](../README.md)의 다운로드 링크를 갱신한다. 변경 내용은 [변경 이력](HISTORY.md)에 기록한다.
3. [Python 지원 일정](https://devguide.python.org/versions/)을 확인한다. 지원이 끝난 버전이 있으면 `scripts/check_docs.py`의 `MIN_PYTHON`, 두 설치기, [검증 워크플로](../.github/workflows/verify.yml)와 안내 문서의 최소 버전을 함께 올리고 변경 이력에 적는다. 새 안정 버전이 나왔으면 설치기의 WinGet ID와 `python3.x` 검색 범위, 사용 설명서의 설치 명령도 올린다.
4. 배포할 파일 목록, 라이선스, 연락처, 생성 파일과 인증정보 포함 여부를 확인한다. 개인 설정, 비공개 작업, 로그, 시험 캡처와 Git 메타데이터는 제외한다.
5. 저장소 루트에서 아래 명령을 실행한다. 필요하면 `python3`을 사용한다. 화면이나 동작을 바꿨으면 해당 보드에서 작업 흐름도 확인한다. 제공자 응답을 모의한 결과와 실제 서비스 검증을 구분한다.

```sh
python -I -B -S -X utf8 skills/docs-canon/scripts/doctor.py
python -I -B -S -X utf8 skills/docs-canon/scripts/check_docs.py . --strict-warnings
git diff --cached --check
git ls-files skills/docs-canon
```

## GitHub에서 검증

[검증 워크플로](../.github/workflows/verify.yml)는 `main`, `codex/**`와 `claude/**` 브랜치, 풀 리퀘스트, 수동 실행을 지원한다. 같은 커밋을 Windows, Ubuntu, Apple silicon과 Intel macOS에서 검증한다. [설치 검사](../.github/verify_release.py)는 ZIP과 Git을 대조하고 임시 프로필에서 두 번 설치한다. [브라우저 검사](../.github/test_board_ui.py)는 Chromium, Firefox, WebKit에서 로컬 보드를 확인한다. CI에는 제공자 인증정보를 넣지 않는다. Safari와 화면 캡처 권한 창은 별도로 확인한다.

### main에 반영하기

`main`은 필수 검사를 통과한 커밋만 받는다. 검사 전 커밋을 바로 푸시하면 GitHub가 거부한다. 풀 리퀘스트 없이 반영하려면 작업 브랜치에서 먼저 검사하고 같은 커밋을 `main`에 푸시한다.

```sh
git push origin HEAD:refs/heads/claude/작업-ID
gh run list --branch claude/작업-ID --limit 1
gh run watch 실행-ID --exit-status
git push origin HEAD:refs/heads/main
git push origin --delete claude/작업-ID
```

검사하는 동안 `main`이 앞서 나갔으면 그 위로 다시 정리하고 새 커밋을 검사한다. 강제 푸시로 넘기지 않는다. 필수 검사 목록은 [저장소 규칙](https://github.com/CountJung/docs-canon/rules)의 `main required checks`에서 관리한다. Apple silicon 검사는 실행 장비가 배정되지 않아 취소된 적이 있어 필수에서 뺐다. 이 검사만 취소돼도 `gh run watch`는 실패로 끝난다. `gh run view 실행-ID`에서 필수 검사 5개가 통과했으면 `main`에 푸시하고, 취소된 검사는 게시 전에 다시 실행해 결과를 확인한다. 워크플로의 작업 이름이나 Python 버전을 바꾸면 필수 검사 이름도 같이 바꾼다.

## 패키지 생성과 게시

독립 검토를 마치면 승인된 파일을 커밋하고 푸시할 커밋 범위를 확인한다. 게시 대상 커밋에 주석이 있는 `vMAJOR.MINOR.PATCH` 태그를 붙인다. 아래 명령의 버전을 바꿔 태그가 가리키는 하위 폴더를 내보낸다.

```sh
git -c core.autocrlf=false archive --format=zip --prefix=docs-canon/ -o docs-canon-X.Y.Z.zip vX.Y.Z:skills/docs-canon
```

Windows의 `core.autocrlf` 설정은 ZIP 안의 줄바꿈을 바꾸므로 명령에서 끈다. 새 사용자 프로필에서 ZIP을 풀어 시험한다. 각 파일이 태그의 원본과 일치하는지 대조하고 ZIP의 SHA-256을 계산한다. 검증한 태그로 GitHub 릴리즈를 게시하고 `docs-canon-X.Y.Z.zip`과 `SHA256SUMS`를 첨부한다. 로그아웃 상태에서 공개 README, 라이선스, 주제 태그, 버전 태그의 커밋, 파일 다운로드와 체크섬을 확인한다. 배포 파일을 수정할 때는 새 패치 버전으로 게시한다.
