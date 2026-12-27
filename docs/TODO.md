# 남은 작업

[GitHub Issues](https://github.com/CountJung/docs-canon/issues)에서 개선을 제안한다. 채택한 작업은 고유 ID로 추적하고 완료한 항목은 [변경 이력](HISTORY.md)으로 옮긴다. `main`에 올리기 전에 [반영 절차](RELEASING.md#main에-반영하기)를 확인한다.

| 우선순위 | 상태 | ID | 작업 | 담당 | 다음 행동 | 완료 조건 | 근거 | 갱신일 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | 진행 중 | SEC-5 | [비밀값을 도구로만 쓰는 절차와 기본 도구](#sec-5) | Claude | 고친 커밋을 Mac에서 다시 시험하고 입력 창을 직접 눌러 확인한 뒤 `main` 반영 | Windows·macOS 시험과 필수 검사 통과 | [비밀값 사용 절차](../skills/docs-canon/references/credential-protection.md) | 2026-12-27 |
| P2 | 예정 | COLLAB-2 | [Concord MCP를 통한 네이티브 세션 협업 검증](#collab-2) | 미정 | 사용자 착수 지시 후 공식 버전·인증·전달 방식 검수 | 같은 실제 세션에서 전달·도구 실행·검증·회신 및 실패 경계 확인 | [공식 소스](https://github.com/Get-Concord-AI/concord-mcp) | 2026-12-24 |

## SEC-5

- 원인: 기존 절차는 값을 옮기는 방법만 설명해, 처음 평문으로 저장된 값을 정리하거나 평소에 안전하게 쓰는 방법이 없었다. 프로젝트마다 도구를 새로 만들어야 했다.
- 변경: 비밀값의 원본을 운영체제 저장소에 두고 [기본 도구](../skills/docs-canon/assets/secret-relay/README.md)로만 쓰게 했다. 전용 스킬이나 프로젝트 문서가 정한 방식은 그대로 우선한다.
- 검증: Windows 11에서 Python 3.13·3.11과 PowerShell 5.1로 가짜 값의 등록, 이동, 앱 실행, 거절, 삭제를 시험했다.
- 검토: 독립 리뷰의 지적 14건을 반영했다.
- macOS 27에서 Python 3.11·3.14로 등록, 이동, 앱 실행, 거절, 삭제를 시험했다. 화면 없는 세션에서 원인을 알리지 못하던 문제와 창 오류를 취소로 표시하던 문제를 고쳤고, 고친 뒤 재시험은 남아 있다.
- 미검증: macOS 입력 창의 취소·저장, 실제 SSH 접속, 잠긴 키체인, 실제 서비스 인증.

## COLLAB-2

- 목적: Docs Canon의 Markdown 정본, Wiki, 완료 게이트는 유지하고 필요할 때만 로컬 에이전트 간 메시지 중계를 연결한다.
- 범위: Concord의 고정 버전·라이선스·설치 및 네트워크 코드 검수. 각 앱의 공식 런타임·기존 개인 구독 로그인과 지원되는 MCP/API/CLI만 활용한다. 구독 토큰 직접 읽기·재사용, 외부 추론 프록시, 공유·한도 우회, 유료 오버리지 및 승인 우회는 금지한다.
- 검증: 임시 합성 저장소에서 Claude → Codex 기존 세션에 작업 요청을 전달하고, 같은 세션의 도구 호출·파일 변경·테스트 결과·응답 반환을 대조한다. 중계 저장·전달·수신·완료를 구분하고, 대상 불일치·중복·승인 대기·중단 시 실패 또는 대기를 표시한다. Antigravity 공식 ACP/CLI 경로는 별도 확인한다.
- 완료 조건: 실제 네이티브 세션과 승인 경계가 검증된 경로만 채택한다. 미지원 경로는 수동 인계로 남긴다. 현재는 할 일 등록만이며 착수·설치·구현·게시를 수행하지 않는다.
- 근거: [Concord MCP](https://github.com/Get-Concord-AI/concord-mcp), [Codex App Server](https://learn.chatgpt.com/docs/app-server), [Anthropic 인증 지침](https://code.claude.com/docs/en/legal-and-compliance), [Antigravity FAQ](https://antigravity.google/docs/faq/).
