# Version history

## Unreleased

[View open work](TODO.md)

### SEC-3 — 받은 스킬의 악성 여부 검수 · 2026-12-23 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Claude |
| 근거 | 사용자 요청에 따라 [검수 절차](../skills/docs-canon/references/office.md#악성-여부-검수)와 `--skills review`를 추가했다. 받은 파일을 실행하거나 압축을 풀지 않고 위치와 원문을 붙여 세 단계로 판정한다. `inspect`에도 같은 검사를 적용하고 `hiddenComments`를 `review` 결과로 합쳤다. |
| 검증 | 악성 유형, 우회 표현, 정상 지침 시험을 포함해 `e07aa08`의 [운영체제별 검사](https://github.com/CountJung/docs-canon/actions/runs/51200595980) 통과. Windows 회귀 시험 303건 통과. |
| 한계 | 알려진 문구와 명령만 찾는다. 표현을 바꾸거나 여러 파일로 나눈 공격은 사람이 원문을 읽어야 한다. |

### INST-1 — macOS·Linux 설치기의 재설치와 지침 링크 · 2026-12-23 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Claude |
| 근거 | Python 캐시와 Finder 기록을 비교와 복사에서 제외해 불필요한 재설치를 막는다. 심볼릭 링크인 전역 지침은 링크를 유지하고 내용만 바꾼다. |
| 검증 | `4824f44`의 [운영체제별 검사](https://github.com/CountJung/docs-canon/actions/runs/51195863065)에서 Ubuntu 2종과 macOS 2종의 반복 설치·링크 유지 확인 완료. Windows와 브라우저 3종도 통과. |

### ENV-3 — 보드 없이 칸반 문서로 운영 · 2026-12-23 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Claude |
| 근거 | 사용자 의견에 따라 `--board file`로 TODO 옆에 [칸반 문서](../skills/docs-canon/README.md#칸반-문서로-운영하기)를 만든다. 상태의 정본은 TODO 하나로 유지한다. 직접 수정한 문서는 보존하고, TODO와 다르면 문서 검사가 알린다. |
| 검증 | 상태 변경 반영, 직접 수정 보호, 추가 이력 지정 시험을 포함해 Windows 전체 회귀 시험 289건 통과, 생략 0건. |

### ENV-1 — 보드를 열 수 없는 환경의 텍스트 칸반 · 2026-12-23 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Claude |
| 근거 | 별도 프로그램 없이 스킬만으로 칸반을 제공한다는 목표에 맞춰, 보드 서버가 뜨지 못하면 같은 카드를 텍스트로 출력한다. 화면이 없는 Linux에서는 터미널 브라우저를 띄우지 않고 텍스트 칸반을 안내한다. [환경별 기능](../skills/docs-canon/README.md#환경별로-쓸-수-있는-기능)을 정리했다. |
| 검증 | Windows에서 Git이 없고 사용자 홈에 쓸 수 없는 조건을 만들어 출력 확인 완료. 화면이 없는 Linux 조건은 모의 시험 통과. Windows 전체 회귀 시험 287건 통과, 생략 0건. |

### QA-5 — 한국어 Windows의 배포 검사 · 2026-12-23 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Claude |
| 근거 | PowerShell 설치기 출력을 UTF-8로 받는다. 이전에는 CP949 출력을 읽다가 멈췄다. |
| 검증 | 한국어 Windows에서 ZIP 대조, 반복 설치, 보드 동작까지 배포 검사 통과. |

### CHK-1 — 저장소 하위 폴더의 변경 검사 · 2026-12-23 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Claude |
| 근거 | 하위 폴더를 검사 루트로 지정해도 새로 깨진 링크, 바뀐 작업 ID, 사라진 이력을 찾는다. 폴더 밖에서 삭제된 링크 대상도 이번 변경으로 분류한다. |
| 검증 | 새 회귀 시험 통과. 같은 시험은 수정 전 코드의 누락을 재현했다. |

### SEC-2 — 외부 스킬의 숨은 내용 확인 · 2026-12-23 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Claude |
| 근거 | `--skills inspect`와 `link`가 제로폭 문자, 태그 문자, 이체자 선택자를 거절하고 파일·줄·문자 코드를 표시한다. 일반 이모지는 허용한다. HTML 주석은 `hiddenComments`에 줄 번호로 알린다. |
| 검증 | 문자 종류별 거절과 정상 지침 시험 통과. 저장소 조회는 모의 응답을 사용했다. |

### QA-3 — 시험 파일의 직접 실행 · 2026-12-23 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Claude |
| 근거 | 시험 없이 성공으로 끝나던 세 파일에 실행 진입점을 넣고, 모든 시험 파일의 진입점을 확인하는 시험을 추가했다. Windows에서 전체 회귀 시험 285건이 통과했고 생략은 없었다. |

## v1.6.1

Search community directories for ideas and install from the original publisher. For your own published skills on the two named SkillBooks, [verify a specific download](../skills/docs-canon/references/office.md#skillbook-게시본-확인) before reviewing the package. The [installation rules](../skills/docs-canon/SKILL.md#환경-구축과-설치-보안) cover script review, supplied checksums and signatures, and credential recovery.

### SEC-1 — Installation sources and package review · 2026-12-22 (Done)

| ID | Verified by Codex |
| --- | --- |
| SEC-1-1 | All 14 intake tests passed. Community results cannot be linked. The two published 1.3.8 downloads matched their respective catalog records. |
| SEC-1-2 | Both the source and the shared installation passed 280 tests each. Korean and English board output matched across the four entry points. |
| SEC-1-3 | Checked the package file list and version against the distribution source. Publication and download checks follow separately. |

## v1.6.0

Keep conversations with each card, pass replies between agents and reconnect to a verified project session. Use the board for office work, choose a writing language separately from the display language and keep established project filenames.

[Release and hosted verification](https://github.com/CountJung/docs-canon/releases/tag/v1.6.0) · [Manual](../skills/docs-canon/README.md#160-달라진-점)

### REL-16 — 1.6.0 배포 준비 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | [게시 절차](RELEASING.md)에 맞춰 아래 세 항목을 점검했다. 태그 대상의 [운영체제별 검사](https://github.com/CountJung/docs-canon/actions/workflows/verify.yml)와 공개 파일의 해시 확인은 게시 단계에서 따로 수행한다. |

### REL-16-1 — 구독 잔여량과 전송 우선 처리 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | [잔여량](../skills/docs-canon/README.md#141-구독-잔여량)은 같은 탭의 이전 확인값과 Claude의 로컬 기록만 읽는다. Chromium·Firefox·WebKit에서 5초 갱신, 새로고침, 표시 만료와 전송 전 결과 재사용을 확인했다. 모의 조회 중 전송이 우선하며 동의와 조회 간격을 유지했다. 실제 구독 조회와 발송은 하지 않았다. |

### REL-16-2 — Antigravity의 보드 재사용과 교체 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | [보드 준비](../skills/docs-canon/README.md#138-작업-시작과-지시문)에서 별도 실행이 필요한 경우에만 명령을 안내한다. 실제 로컬 소켓과 모의 상태 응답으로 구판이 점유한 포트의 교체 안내, 다른 서비스 보호, 작업 중 교체 보류와 같은 판본 재사용을 확인했다. Antigravity 앱의 데몬 실행은 모의 시험 범위 밖이다. |

### REL-16-3 — 설치본 대조와 패키지 준비 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 65개 파일 가운데 설치 환경에만 필요한 문서 5개의 차이를 보존했다. 실행 파일과 시험은 일치한다. 저장소와 설치본의 회귀 시험이 각각 278건 통과했고 생략은 없었다. 세 에이전트 진입점에서 한국어 및 영어 보드 출력을 비교했다. |

### LANG-1 — 프로젝트별 언어 선택 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | [언어 설정](../skills/docs-canon/README.md)에서 화면과 새 문서의 언어를 따로 선택한다. 설치본과 커밋 대상의 전체 회귀 시험이 각각 276건 통과했다. 세 에이전트 진입점에서 한국어와 영어 칸반 출력을 대조했다. |

### LANG-1-1 — 시스템 표시 언어와 로케일 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 표시 언어와 지역 형식이 모두 ko-KR인 Windows에서 확인했다. 두 설정이 다른 경우는 en-US와 ko-KR로 모의 시험했다. 선택한 언어를 작업 지시와 새 문서에 사용한다. |
| 추가 검증 | macOS Intel 검사에서 자동 시작이 꺼져도 지역 조회가 먼저 실행됐다. 자동 시작 설정을 먼저 확인하도록 바꿨고 모의 시험에서 비활성 상태의 프로세스 실행이 1회에서 0회로 줄었다. |

### LANG-1-2 — 개인 언어 목록 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | Chromium·Firefox·WebKit에서 지역 형식 선택, 잘못된 입력 거부, 개인 언어 추가·관리, 다시 열기와 제거를 확인했다. 공통 설정과 기존 번역 파일은 그대로 남았다. |

### NAME-1 — 역할별 문서 이름 통일 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | [문서 이름 확인](../skills/docs-canon/references/check.md#문서-이름-확인)으로 기존 정본을 먼저 찾는다. 이 저장소는 HISTORY.md를 유지하고 새 프로젝트에서 처음 만드는 완료 이력은 JOURNAL.md를 쓴다. |

### NAME-1-1 — 초기화·검사·칸반 경로 일치 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 기존 작업 목록과 중복 이력, 대소문자, 첫 이력 작성 후 보드 연결을 검사했다. 별도 폴더의 CURRENT.md를 등록하고 실제 자식 서버가 해당 현황을 반환하는지 확인했다. |

### NAME-1-2 — 정본 이름 변경 전 확인 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 격리 저장소에서 미리보기와 적용을 실행하고 진입점 링크를 확인했다. 변경 감지, Git 제외 대상, 비공개 폴더, 하위 저장소, 여러 줄 링크, 부분 실패 복원까지 문서 이름 회귀 시험 13건이 통과했다. 기존 프로젝트는 이름을 유지했다. |

### SESSION-1 — 보드를 열지 못한 세션에 다음 행동 알리기 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Claude |
| 근거 | 여러 저장소의 상위 폴더에서 시작하거나 대화가 압축·초기화·재개되면 [세션 시작 훅](../skills/docs-canon/README.md#세션-시작-연동)이 실행할 명령을 에이전트에게 알린다. 이전 버전 보드의 탭이 남아 있으면 그 주소도 알린다. 회귀 시험 261건이 통과했고 독립 검토의 필수 2건을 고쳤다. |

보지 못한 것: 실제 대화 압축에서 훅이 도는 모습과 Codex·Gemini가 안내를 받아 쓰는지.

### APP-1 — 원본 앱과 칸반에서 대화 이어가기 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 같은 프로젝트의 앱 세션이 확인되면 AI 대화가 [원본 앱 대화](../skills/docs-canon/README.md#원본-앱-대화)로 열린다. 앱이 작업 중일 때는 칸반에서 답변을 기다리며 초안을 쓸 수 있다. |

### APP-1-1 — 프로젝트 세션 연결 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 실제 Codex 세션의 질문과 최종 답변을 확인했다. 다른 프로젝트와 카드에 같은 대화가 표시되지 않았다. Claude Code와 Antigravity는 모의 이벤트만 시험했다. |

### APP-1-2 — 같은 세션에서 답변 확인 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 별도 Codex 시험 세션에서 칸반으로 한 번 질문하고 앱의 같은 세션에서 답변을 확인했다. 열린 앱 창의 즉시 갱신은 확인하지 않았다. 구독 확인 중 세션이나 작업 상태가 바뀌면 전송을 막는다. 저장소와 설치본에서 회귀 시험이 각각 258건 통과했고 Chromium, Firefox, WebKit에서 화면 검증을 통과했다. |

### SYNC-1 — 공용판과 설치본 대조 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 양쪽 62개 파일을 대조해 공유할 규칙과 검사를 병합했다. 줄바꿈을 제외하면 57개가 일치한다. 연결 경로, 승인 범위와 검토 방식 등 설치 환경에 따른 안내는 문서 5개에만 남겼다. |

### SYNC-1-1 — 작업 표와 검사기 병합 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 상태 기호와 날짜, 문자와 숫자가 섞인 ID, 우선순위와 하위 업무 정렬을 검증했다. 선행 작업 링크에 딸린 결과를 현재 작업의 완료로 인정하지 않고 같은 줄의 독립된 검증 결과는 보존하는 시험도 통과했다. |

### SYNC-1-2 — 실행 경로 검증 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 공용판과 설치본에서 회귀 시험이 각각 250건 통과했다. 원본과 세 에이전트의 한국어·영어 보드 출력이 언어별로 일치했다. 두 로컬 보드에서 같은 실행 버전을 확인했고 Chromium, Firefox, WebKit에서 화면 검증을 통과했다. |

### COLLAB-1 — 카드 단위 협업과 실행 상태 · 2026-12-22 (완료)

[칸반 사용법](../skills/docs-canon/README.md#139-언어와-로컬-보드)에 자동 갱신과 실행 표시를 정리했다. 서버를 다시 시작해도 중단한 작업은 승인을 받아야 이어간다.

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 저장소 검사 239건과 설치본 검사 245건이 통과했다. Chromium, Firefox, WebKit에서 카드와 원문, 실행 표시, 자동 시작 설정, 협업 미리보기를 확인했다. |

### COLLAB-1-7 — 카드에서 응답과 스크린샷 확인 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 인사 대화 스크린샷을 해당 카드에서 열었다. 격리된 시험 프로젝트에서는 한 카드에 실제 응답 요약 6건과 이미지가 표시되고 다른 카드에는 둘 다 없었다. 새로고침 뒤에는 응답 요약만 남았다. 확인 중 전송과 업로드 요청은 없었다. 세 브라우저에서 이미지 선택·카드 간 분리·제거와 자동 갱신 도중 클릭을 재검증했다. |

### COLLAB-1-6 — 시스템 언어로 새 문서 작성 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 한국어 Windows에서 새 작업표와 상태를 한국어로 만들었다. 영문 원문과 메뉴 언어를 바꿔도 신규 문서 기본값이 ko-KR로 유지됐다. |

### COLLAB-1-5 — 실행 카드 표시와 원문 연결 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 여섯 카드 중 실행 카드 한 건만 강조하고 대상 변경·종료·동작 줄이기를 확인했다. 실제 프로젝트 11건에서 원문 위치, 메시지 초안, 협업 창을 대조했다. 같은 탭에서 새 판본으로 바뀌고 자동 갱신을 끄면 유지됐다. |

### COLLAB-1-4 — 유휴 세션에서 이어서 대화 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | Codex, Claude Code, Antigravity에서 각각 별도로 만든 시험 세션을 공식 명령으로 다시 열었다. 세션 ID와 첫 요청의 임의 단어가 모두 일치했다. 열린 앱 창에는 메시지를 넣지 않았다. |

### COLLAB-1-3 — 선택한 문서 번역과 승인 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 임시 프로젝트에서 한국어 안내문을 Codex로 번역했다. 브라우저에서 승인 후 영어 파일만 생성됐다. 작업 ID가 달라지거나 원문이 바뀐 경우 저장을 거절하는 시험을 통과했다. |

### COLLAB-1-2 — 반려와 재작업 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 기존 .NET 프로젝트의 격리 사본에 경계값 두 건을 요청했다. Codex의 첫 구현을 Claude Code가 반려하고, Codex 수정 후 Claude Code와 Antigravity가 통과시켰다. 한 번의 지시로 6회 호출했으며 해당 테스트가 8건에서 10건으로 늘어 모두 통과했다. |

### COLLAB-1-1 — 카드 이력과 공통 메모 · 2026-12-22 (완료)

| 항목 | 결과 |
| --- | --- |
| 담당 | Codex |
| 근거 | 기본 독립 대화와 선택한 저장 대화를 분리했다. 프로젝트·서비스·카드별 조회 범위, 이전 메모를 바꾼 뒤 재승인, 단계별 요약 전송을 검사했다. |

### RELAY-1 — Ordered chat · 2026-12-22 (Done)

[Ordered relay](../skills/docs-canon/README.md#순차-자동-전달) collects text from 2–8 steps. The first reply went only to Claude. The final three greetings included one reported model ID and two explicitly requested IDs.

| Field | Result |
| --- | --- |
| Owner | Codex |
| Evidence | Passed one live submission with four replies in order from Codex → Claude Code → Antigravity → Codex. Offline tests passed for cancellation, partial results, consent, sensitive text, model attribution and redraws. |

### ARCHIVE-1 — Earlier completions and holds · 2026-12-22 (Done)

[Older cards](../skills/docs-canon/README.md#오래된-카드-찾기) stay searchable in separate sections for earlier completions and long-term holds. Dates and workflow states stay in the original documents.

| Field | Result |
| --- | --- |
| Owner | Codex |
| Evidence | English and Korean Chromium checks passed for totals, expansion, search and opening a card. Regression tests passed for date boundaries and unknown dates. |

### OFFICE-1 (Done)

Start an [office workflow](../skills/docs-canon/references/office.md) in a document folder without Git. Accounting, reporting, legal, medical and general office work each start with four cards. The owner decides whether to approve the result. Tests cover all five workflows, existing files, translated views and unfinished prerequisites.

### OFFICE-2 (Done)

Find installed skills first. For missing capabilities, compare public directories locally. Review a standalone guide and its license before adding it to one project. A trial import of a public meeting guide found the same files on a second run and left them unchanged.

### OFFICE-3 (Done)

Humanize is on by default for document prose. The board adds editing guidance to worker and report steps, leaving the selected task skill in place. A local Chromium check switched editing off and back on for an accounting card and a project card. No messages went to AI providers.

## v1.5.0

Run a batch from the board or the command line. Review its scope, pause at a safe boundary or interrupt the current process, then inspect the checkpoint before resuming. The local journal upgrades separately from the skill. A new change request reopens the board without restarting paused work. At task intake, agents look for a relevant procedure and create a focused project skill if needed.

[Release and hosted verification](https://github.com/CountJung/docs-canon/releases/tag/v1.5.0) · [Usage and recovery](../skills/docs-canon/README.md#150-일괄-실행)

The Windows package passed 211 regression tests with no skips. Browser checks ran on Chromium, Firefox and WebKit. Local project checks ran on the working board. Provider replies and limits were simulated. No subscription messages were sent.

### BATCH-1 — Select and order batches (Done)

- Owner: Maintainer
- Evidence: Passed range, selection, custom task, duplicate ID, dependency and stale plan tests.

### BATCH-2 — Pause and resume workflows (Done)

- Owner: Maintainer
- Evidence: The local board paused after one of seven cards. Reload and explicit approval resumed the run to seven of seven. Child process interruption and stop passed in temporary projects.

### BATCH-3 — Preserve checkpoints across upgrades (Done)

- Owner: Maintainer
- Evidence: Passed migration of a paused run, backup, rollback, incompatible database, stale writer and interrupted run tests.

### BATCH-4 — Reuse collaboration steps (Done)

- Owner: Maintainer
- Evidence: Simulated plan, edit, review, rework, verification and approval produced the expected file. Project skill discovery passed.

### BATCH-5 — Check the project and preserve results (Done)

- Owner: Maintainer
- Evidence: Real local commands passed. A failed check, a changed output and uncertain finalization each prevented automatic continuation.

### BATCH-6 — Enforce workflow limits (Done)

- Owner: Maintainer
- Evidence: Call limits, simulated quota exhaustion, review stops, changed scope and independent work past a blocked card passed.

### BATCH-7 — Restore the board and verify the release path (Done)

- Owner: Maintainer
- Evidence: Browser restart, wide desktop layouts and CLI recovery passed. Clean profile checks now run the queue, restart and read the same run on each hosted OS.

## v1.4.7

Choose a model on the card, then prepare a message or assign a workflow. Review the proposed files and recipients before execution. Switch between open windows without losing drafts. Dashboard counts follow the active filters. The skill now explains when to update an existing procedure or create a project skill.

[Release and verification results](https://github.com/CountJung/docs-canon/releases/tag/v1.4.7)

The Windows package checks passed 186 tests. Local Chromium, Firefox and WebKit checks covered desktop and mobile widths, with English and Korean across the suite. Workflow replies were simulated. No subscription messages were sent.

### BOARD-4 — Route a card to the selected agent and model (Done)

- Owner: Maintainer
- Evidence: Card and model routing passed in both languages. A repeated handoff preserved the user’s notes and the workflow kept its first model after a template change.

### FLOW-3 — Review the sharing scope before running a workflow (Done)

- Owner: Maintainer
- Evidence: Sharing checks passed. The execution button stayed disabled until all relevant confirmations were checked. Changing the scope invalidated approval. Stopping a tab during discovery prevented a late start.

### FLOW-4 — Make reference and editable files optional (Done)

- Owner: Maintainer
- Evidence: File scope tests passed. Local selection preserved explicit read access. Tests covered ignored or sensitive files, no match, a proposed new path, preview changes and reviewed edits before applying.

### BOARD-5 — Move and switch between open board windows (Done)

- Owner: Maintainer
- Evidence: Pointer and keyboard movement, focus switching, minimization, Escape and isolated drafts passed. The narrow screen keeps model selection above the two actions.
- Firefox initially pushed the actions below the viewport on tall cards. Scrolling inside the window kept both buttons fully visible in all three local browsers.

### SKILL-1 — Preserve reusable fixes in relevant skills (Done)

- Owner: Maintainer
- Evidence: The document checks passed. The entry point and task checklist link to the existing skill update and new project skill procedure. Reviewed first discovery, duplicate, permission and repeat cases.

### BOARD-6 — Match dashboard totals with the current lanes (Done)

- Owner: Maintainer
- Evidence: Browser count checks passed. The working project displayed 16 cards across two populated lanes during verification. Search, filtering, zero results and folded columns matched the dashboard.

### REL-2 — Prepare the 1.4.7 release (Done)

- Owner: Maintainer
- Evidence: The Windows checkout and installed package each passed 186 tests. Codex, Claude Code and Antigravity started and reused the 1.4.7 board. After restarting the project board, Firefox kept the title and both actions in view when a long card scrolled to the bottom. Both actions kept the selected model. Execution remained disabled before sharing confirmation.

## v1.4.6

[Hosted verification](https://github.com/CountJung/docs-canon/actions/runs/50748196252) ran against package commit `296b933`. Chromium, Firefox and WebKit passed the browser checks. Provider replies were simulated. No subscription messages were sent.

### CI-1 — Test the release on GitHub Actions (Done)

- Owner: Maintainer
- Evidence: All six jobs passed. Windows ran 180 tests twice. Both macOS and both Ubuntu jobs passed 177 tests per installation and skipped three Windows-only checks.

### FLOW-1 — Stop a plan that needs user input (Done)

- Owner: Maintainer
- Evidence: Planner checks passed. The built-in docs-canon guidance stays in the assigned role. A blocked plan or a user decision stops execution before the worker runs.

### FLOW-2 — Limit each step to its assigned materials (Done)

- Owner: Maintainer
- Evidence: Scope tests passed for read and edit access, review diffs and targeted rework. The preview freezes the selected recipients and attachments until you edit the plan.

### BOARD-1 — Select project files in the side panel (Done)

- Owner: Maintainer
- Evidence: Tree, search, file preview and assignment checks passed. The browser excludes ignored files, sensitive paths and links that could lead outside the project.

### BOARD-2 — Review screenshots before sharing (Done)

- Owner: Maintainer
- Evidence: Paste, preview, redaction and recipient checks passed. Codex and Claude Code accept images. Antigravity uses text. The system screen picker requires manual permission.

### BOARD-3 — Fold long card lists and workflow steps (Done)

- Owner: Maintainer
- Evidence: Lane, checklist and middle-step controls passed browser checks. The local project board fit widths of 375, 768, 1280 and 1920 pixels.

### QA-1 — Install and restart on macOS (Done)

- Owner: Maintainer
- Evidence: Apple silicon and Intel jobs passed clean installation, unchanged reinstallation, shared skill links and board startup, reuse and shutdown. Multiline rules now use the environment in awk. The local server skips reverse DNS.

### QA-2 — Install and restart on Linux (Done)

- Owner: Maintainer
- Evidence: Ubuntu 22.04 with Python 3.9 and Ubuntu 24.04 with Python 3.13 passed installation, reinstallation, shared skill links and the board lifecycle.

### REL-1 — Prepare the 1.4.6 release (Done)

- Owner: Maintainer
- Evidence: All 45 package files passed Git comparison. Local checks passed through the Codex, Claude Code and Antigravity entries. See the [release ZIP and checksum](https://github.com/CountJung/docs-canon/releases/tag/v1.4.6).

## v1.4.5

The first GitHub release packages the existing docs-canon skill, checker and local board. Earlier feature notes are in the [skill manual](../skills/docs-canon/README.md).

- Customize per-card planning, implementation, review, bounded rework and verification. Review the file diff before applying it.
- Start from existing Markdown or initialize missing task documents. Keep task IDs across handoffs and translated documents.
- Use English or Korean menus and request additional document languages.

### PUB-1 — Public package validation (Done)

Packaging checks passed on Windows. A clean installation ran 158 tests without skips. A separate simulated English locale passed 99 checker and initialization tests. No live subscription messages were sent in these checks.

[GitHub releases and checksums](https://github.com/CountJung/docs-canon/releases) · [Release procedure](RELEASING.md)
