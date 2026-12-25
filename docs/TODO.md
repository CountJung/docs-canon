# 남은 작업

[GitHub Issues](https://github.com/CountJung/docs-canon/issues)에서 개선을 제안한다. 채택한 작업은 고유 ID로 추적하고 완료한 항목은 [변경 이력](HISTORY.md)으로 옮긴다. `main`에 올리기 전에 [반영 절차](RELEASING.md#main에-반영하기)를 확인한다.

| 우선순위 | 상태 | ID | 작업 | 담당 | 다음 행동 | 완료 조건 | 근거 | 갱신일 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | 진행 중 | LEAN-1 | [스킬 본문과 사용 설명서 간소화](#lean-1) | Claude | 본문의 세부 절차를 사용 설명서로 옮기고 크기 시험 추가 | 규칙 누락 0건, 본문 11,000자 이하, 전체 시험과 GitHub 검사 통과 | 본문이 사흘 만에 17KB에서 31KB로 늘었다 | 2026-12-25 |
| P2 | 예정 | COLLAB-2 | [Concord MCP를 통한 네이티브 세션 협업 검증](#collab-2) | 미정 | 사용자 착수 지시 후 공식 버전·인증·전달 방식 검수 | 같은 실제 세션에서 전달·도구 실행·검증·회신 및 실패 경계 확인 | [공식 소스](https://github.com/Get-Concord-AI/concord-mcp) | 2026-12-24 |

## LEAN-1

- 목적: 호출할 때마다 읽히는 `SKILL.md`를 줄인다. 1.3.4에서 약 5,000자로 줄였지만 14,856자로 다시 늘었다.
- 범위: ① 본문의 세부 절차를 [사용 설명서](../skills/docs-canon/README.md)와 [검사기 사용법](../skills/docs-canon/references/check.md)으로 옮긴다. ② 본문 크기 시험을 추가한다. ③ 사용 설명서를 판 번호 대신 기능별로 묶는다.
- 유지: 완료 판정, 상태 표, 같은 ID 재개, 비밀값 보호, 설치 보안, 권한 경계와 기존 링크 주소.
- 완료 조건: 옮기기 전후 문장을 대조해 빠진 규칙이 없다. 본문이 11,000자를 넘으면 시험이 실패한다. 저장소와 설치본의 전체 시험이 통과한다.

## COLLAB-2

- 목적: Docs Canon의 Markdown 정본, Wiki, 완료 게이트는 유지하고 필요할 때만 로컬 에이전트 간 메시지 중계를 연결한다.
- 범위: Concord의 고정 버전·라이선스·설치 및 네트워크 코드 검수. 각 앱의 공식 런타임·기존 개인 구독 로그인과 지원되는 MCP/API/CLI만 활용한다. 구독 토큰 직접 읽기·재사용, 외부 추론 프록시, 공유·한도 우회, 유료 오버리지 및 승인 우회는 금지한다.
- 검증: 임시 합성 저장소에서 Claude → Codex 기존 세션에 작업 요청을 전달하고, 같은 세션의 도구 호출·파일 변경·테스트 결과·응답 반환을 대조한다. 중계 저장·전달·수신·완료를 구분하고, 대상 불일치·중복·승인 대기·중단 시 실패 또는 대기를 표시한다. Antigravity 공식 ACP/CLI 경로는 별도 확인한다.
- 완료 조건: 실제 네이티브 세션과 승인 경계가 검증된 경로만 채택한다. 미지원 경로는 수동 인계로 남긴다. 현재는 할 일 등록만이며 착수·설치·구현·게시를 수행하지 않는다.
- 근거: [Concord MCP](https://github.com/Get-Concord-AI/concord-mcp), [Codex App Server](https://learn.chatgpt.com/docs/app-server), [Anthropic 인증 지침](https://code.claude.com/docs/en/legal-and-compliance), [Antigravity FAQ](https://antigravity.google/docs/faq/).
