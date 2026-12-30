# 남은 작업

[GitHub Issues](https://github.com/CountJung/docs-canon/issues)에서 개선을 제안한다. 채택한 작업은 고유 ID로 추적하고 완료한 항목은 [변경 이력](HISTORY.md)으로 옮긴다. `main`에 올리기 전에 [반영 절차](RELEASING.md#main에-반영하기)를 확인한다.

| 우선순위 | 상태 | ID | 작업 | 담당 | 다음 행동 | 완료 조건 | 근거 | 갱신일 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | 보류 | [COLLAB-2](#collab-2) | Concord MCP를 통한 네이티브 세션 협업 검증 | Hermes | 열린 앱의 수신·실행 미확인. 사용자 재개 요청 전 중지 | 같은 세션의 실행·검사·회신 증명 | [격리 결과](wiki/app-conversations.md#근거) | 2026-12-30 |
| P2 | 보류 | [COOP-7](#coop-7) | 검증된 원본 세션만 전달 허용 | Hermes | 원본 대화를 식별할 근거 부족. 수동 인계 유지 | 미검증 전송 차단과 수동 인계, 실전 경로 확인 | [판단](wiki/app-conversations.md#결정) | 2026-12-30 |

## 협업 개선

Docs Canon은 프로젝트 문서로 담당·진행 상황·근거·다음 행동을 관리한다. 협업이 필요하면 [팁](../skills/docs-canon/README.md#읽기-전용-칸반에서-작업-이어가기)을 참고해 각 앱에서 직접 요청한다. 아래 두 건은 사용자가 재개를 요청하기 전까지 추가 실험이나 자동 재시도를 하지 않는다.

재개 시에도 한 번에 한 작성자만 수정한다. 기존 구독에서 추가 결제가 꺼져 있는지 확인하고 프로젝트 원문 대신 합성 입력만 사용한다. 전역 훅·원격 제어 변경 및 자동 게시 금지. 대기열 복구는 원본 앱 전송과 별개다.

## COLLAB-2

- 목적: Docs Canon의 Markdown 정본, Wiki, 완료 게이트는 유지하고 필요할 때만 로컬 에이전트 간 메시지 중계를 연결한다.
- 범위: Concord의 고정 버전·라이선스·설치 및 네트워크 코드 검수. 각 앱의 공식 런타임·기존 개인 구독 로그인과 지원되는 MCP/API/CLI만 활용한다. 구독 토큰 직접 읽기·재사용, 외부 추론 프록시, 공유·한도 우회, 유료 오버리지 및 승인 우회는 금지한다.
- 검증: 임시 합성 저장소에서 Claude → Codex 기존 세션에 작업 요청을 전달하고, 같은 세션의 도구 호출·파일 변경·테스트 결과·응답 반환을 대조한다. 중계 저장·전달·수신·완료를 구분하고, 대상 불일치·중복·승인 대기·중단 시 실패 또는 대기를 표시한다. Antigravity 공식 ACP/CLI 경로는 별도 확인한다.
- 보류 사유: 별도 CLI 실행이나 [격리 시험](wiki/app-conversations.md#근거)은 사용자가 열어 둔 앱 대화가 직접 요청을 받아 실행·검사·회신했다는 증거가 아니다.
- 재개 조건: 사용자가 재개를 요청하면 먼저 대상 대화와 연결 범위, 복원 방법을 정하고 별도 승인을 받는다.
- 근거: [Concord MCP](https://github.com/Get-Concord-AI/concord-mcp), [Codex App Server](https://learn.chatgpt.com/docs/app-server), [Anthropic 인증 지침](https://code.claude.com/docs/en/legal-and-compliance), [Antigravity FAQ](https://antigravity.google/docs/faq/).

## COOP-7

- 선행: COLLAB-2
- 검증 근거: `test_protocol_tabs_and_project_guard`에서 연결된 탭이 확인 표식을 보내도 전송·대화 재개·실행 중 지시를 거절하고 대화가 비어 있음을 확인했다. 수동 인계만 제공한다.
- 보류 사유: 서버가 요청과 원본 대화를 대조할 수 없어 다른 대화로 잘못 보낼 위험이 있다. 자동 전달은 열지 않는다.
- 재개 조건: COLLAB-2에서 같은 요청의 수신부터 회신까지 확인하고 사용자가 별도로 요청한 경우에만 해당 경로를 검토한다.
