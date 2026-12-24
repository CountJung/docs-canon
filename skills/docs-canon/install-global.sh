#!/usr/bin/env bash
# 전역 docs-canon 설치. 기존 스킬은 백업하고 명시한 경우에만 도구나 지침을 변경한다.
set -euo pipefail

display=${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}
if [[ "$OSTYPE" == darwin* ]]; then
  preferred=$(defaults read -g AppleLanguages 2>/dev/null || true)
  if [[ $preferred =~ ([a-z][a-z]) ]]; then display=${BASH_REMATCH[1]}; fi
fi
message() {
  case "$display" in
    ko|ko[-_.]*) printf '%s\n' "$1" ;;
    *) printf '%s\n' "$2" ;;
  esac
}

fail() { echo "$*" >&2; exit 1; }
WITH_RULES=0
DOCTOR=0
INSTALL_TOOLS=0
PROJECT=""
while (( $# )); do
  case "$1" in
    --with-rules) WITH_RULES=1 ;;
    --doctor) DOCTOR=1 ;;
    --install-tools) INSTALL_TOOLS=1 ;;
    --project) [[ $# -ge 2 && -d "$2" ]] || fail "$(message "프로젝트 폴더가 없습니다." "Project folder not found.")"
               PROJECT="$(cd "$2" && pwd -P)"; shift ;;
    *) fail "$(message "사용법 — bash install-global.sh [--doctor | --install-tools] [--with-rules] [--project 경로]" "Usage — bash install-global.sh [--doctor | --install-tools] [--with-rules] [--project path]")" ;;
  esac
  shift
done
if (( DOCTOR && (WITH_RULES || INSTALL_TOOLS) )); then
  fail "$(message "--doctor는 설치나 지침 변경과 함께 사용할 수 없습니다." "--doctor cannot be combined with installation or global rule changes.")"
fi

command -v dirname >/dev/null || fail "$(message "dirname이 필요합니다. 시스템 기본 유틸리티를 확인하세요." "Missing dirname. Check the system utilities.")"
SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
for file in SKILL.md scripts/doctor.py scripts/check_docs.py scripts/board_chat.py scripts/claude_statusline.py scripts/board_chat.html scripts/test_board_chat.py scripts/init_project.py scripts/test_init_project.py scripts/board_lock.py scripts/board_flow.py scripts/board_flow.html scripts/test_board_flow.py scripts/board_queue.py scripts/queue_cli.py scripts/queue_store.py scripts/board_queue.html scripts/test_board_queue.py scripts/skill_intake.py scripts/test_skill_intake.py scripts/skill_review.py scripts/test_skill_review.py references/office.md references/office/office-accounting.md references/office/office-general.md references/office/office-legal.md references/office/office-medical.md references/office/office-reporting.md; do
  [[ -s "$SOURCE/$file" ]] || fail "$(message "스킬 패키지가 불완전합니다. 누락 파일 — $file" "Incomplete skill package. Missing file — $file")"
done
TARGET="$HOME/.claude/skills/docs-canon"
CODEX="$HOME/.agents/skills/docs-canon"
if (( ! DOCTOR )); then
  commands=(date mkdir diff cp mv ln readlink find rm)
  if (( WITH_RULES )); then commands+=(awk cat cmp mktemp); fi
  for tool in "${commands[@]}"; do
    command -v "$tool" >/dev/null || fail "$(message "$tool 명령이 필요합니다. 기본 유틸리티(coreutils, diffutils, awk)를 확인하세요." "Missing $tool. Check coreutils, diffutils and awk.")"
  done
fi

# Python 런처의 자동 다운로드와 macOS 개발 도구 안내 창을 진단 중 열지 않는다.
export PYTHON_MANAGER_AUTOMATIC_INSTALL=false
unset PYLAUNCHER_ALLOW_INSTALL PYLAUNCHER_ALWAYS_INSTALL
available() {
  local path
  path=$(command -v "$1") || return 1
  if [[ "$OSTYPE" == darwin* && "$path" == /usr/bin/* ]]; then
    xcode-select -p >/dev/null 2>&1 || return 1
  fi
}

find_python() {
  local cmd version
  # The system python3 can be older than one installed next to it, for example by Homebrew.
  for cmd in python3 python python3.{15..11} py; do
    available "$cmd" || continue
    PYTHON=("$cmd")
    if [[ "$cmd" == py ]]; then PYTHON+=(-3); fi
    if version=$("${PYTHON[@]}" -I -B -S -c 'import sys; print(int(sys.version_info >= (3,11)))' 2>/dev/null) &&
       [[ "${version%$'\r'}" == 1 ]]; then
      return 0
    fi
  done
  PYTHON=()
  return 1
}

missing=()
find_python || missing+=(python3)
available git || missing+=(git)
if (( ${#missing[@]} )); then
  message "Python 3.11 이상과 Git이 필요합니다. 누락된 도구 — ${missing[*]}" "Python 3.11+ and Git are required. Missing tools — ${missing[*]}"
  if (( ! ${#PYTHON[@]} )) && { available python3 || available python; }; then
    message "설치된 Python이 3.11보다 오래됐습니다. 배포판 패키지도 오래됐을 수 있습니다. python.org에서 최신 버전을 설치하세요." "The installed Python is older than 3.11, and the packaged one may be too. Install the latest version from python.org."
  fi
  if [[ "$OSTYPE" == darwin* ]]; then
    manager=(brew install)
  elif command -v apt-get >/dev/null; then
    manager=(apt-get install)
  elif command -v dnf >/dev/null; then
    manager=(dnf install)
  elif command -v brew >/dev/null; then
    manager=(brew install)
  else
    manager=()
  fi
  if (( ${#manager[@]} )); then message "설치 명령 — ${manager[*]} ${missing[*]}" "Install with ${manager[*]} ${missing[*]}"; fi
  if (( INSTALL_TOOLS )); then
    if (( ! ${#manager[@]} )) || ! command -v "${manager[0]}" >/dev/null; then
      fail "$(message "지원 패키지 관리자가 없습니다. OS 설치 도구로 준비한 후 다시 실행하세요." "No supported package manager found. Install the tools with your OS installer and retry.")"
    fi
    "${manager[@]}" "${missing[@]}" || fail "$(message "도구 설치가 완료되지 않았습니다. 설치 권한과 저장소를 확인하세요." "Tool installation failed. Check permissions and package repositories.")"
    hash -r
    find_python && available git || fail "$(message "패키지 관리자의 Python이 3.11보다 오래됐을 수 있습니다. python.org에서 최신 버전을 설치하고 새 터미널에서 다시 실행하세요." "The packaged Python may be older than 3.11. Install the latest version from python.org and retry in a new terminal.")"
  elif (( ! DOCTOR )) || [[ "$OSTYPE" == darwin* ]]; then
    fail "$(message "도구 설치를 원하면 --install-tools를 지정하세요. 스킬 설치를 중단합니다." "Specify --install-tools to install missing tools. Skill installation stopped.")"
  fi
  (( ${#PYTHON[@]} )) || fail "$(message "Python 3.11 이상을 설치하고 다시 실행하세요." "Install Python 3.11+ and retry.")"
fi

message "선택한 Python — ${PYTHON[*]}" "Selected Python — ${PYTHON[*]}"
doctor() {
  local folder="$1" output mark='[docs-canon:ready]'
  shift
  if [[ "${1:-}" == --preflight ]]; then mark='[docs-canon:preflight]'; fi
  if [[ -n "$PROJECT" ]]; then set -- "$@" --project "$PROJECT"; fi
  if ! output=$("${PYTHON[@]}" -I -B -S -X utf8 "$folder/scripts/doctor.py" --profile "$HOME" "$@"); then
    fail "$output"
  fi
  printf '%s\n' "$output"
  [[ "${output##*$'\n'}" == "$mark"* ]] || fail "$(message "완료 신호 누락. 패키지와 검사기를 확인하세요." "Completion marker missing. Check the package and checker.")"
}
if (( DOCTOR )); then
  if [[ "$SOURCE" == "$TARGET" ]]; then
    doctor "$SOURCE" --adapter "$CODEX"
  else
    doctor "$SOURCE"
  fi
  exit 0
fi
doctor "$SOURCE" --preflight
STAMP="$(date +%Y%m%d-%H%M%S)"

backup_existing() {
  local path="$1" suffix=0 dest
  local base="$HOME/.docs-canon-backups/$STAMP/${path#"$HOME"/}"
  mkdir -p "$(dirname "$base")"
  dest="$base"
  while [[ -e "$dest" || -L "$dest" ]]; do
    suffix=$((suffix+1))
    dest="$base-$suffix"
  done
  mv "$path" "$dest"
  message "기존 항목 보존: $dest" "Previous item saved at $dest"
}

# Python 캐시와 Finder 기록은 스킬 내용이 아니다. Windows 설치기처럼 비교와 복사에서 뺀다.
same_skill() { diff -qr -x __pycache__ -x '*.py[co]' -x .DS_Store "$1" "$2" >/dev/null 2>&1; }

mkdir -p "$(dirname "$TARGET")" "$(dirname "$CODEX")"
if [[ "$SOURCE" != "$TARGET" ]]; then
  if [[ -d "$TARGET" && ! -L "$TARGET" ]] && same_skill "$SOURCE" "$TARGET"; then
    message "스킬 원본과 설치본 일치 (재설치 생략): $TARGET" "Skill already up to date — $TARGET"
  else
    if [[ -e "$TARGET" || -L "$TARGET" ]]; then backup_existing "$TARGET"; fi
    cp -R "$SOURCE" "$TARGET"
    find "$TARGET" \( -name __pycache__ -o -name '*.py[co]' -o -name .DS_Store \) -prune -exec rm -rf {} +
    message "스킬 전역 설치: $TARGET" "Skill installed globally at $TARGET"
  fi
else
  message "이미 전역 원본에서 실행 중: $TARGET" "Already running from the global installation at $TARGET"
fi

if [[ -L "$CODEX" && "$(readlink "$CODEX")" == "$TARGET" ]]; then
  message "Codex 연결 유지: $CODEX" "Codex link unchanged — $CODEX"
elif [[ ( "$OSTYPE" == msys* || "$OSTYPE" == cygwin* ) && -d "$CODEX" && ! -L "$CODEX" ]] &&
     same_skill "$TARGET" "$CODEX"; then
  message "Git Bash 복사본 일치 (재설치 생략): $CODEX" "Git Bash copy already up to date — $CODEX"
else
  if [[ -e "$CODEX" || -L "$CODEX" ]]; then backup_existing "$CODEX"; fi
  ln -s "$TARGET" "$CODEX"
  message "Codex 연결 설치: $CODEX -> $TARGET" "Codex link installed — $CODEX -> $TARGET"
fi

message "스킬 파일 배치 완료. 설치한 문서 검사기와 회귀 시험을 확인합니다." "Skill files installed. Checking the document checker and running regression tests."
doctor "$TARGET" --adapter "$CODEX"

if (( WITH_RULES )); then
  BEGIN_MARK='<!-- docs-canon:global:start -->'
  END_MARK='<!-- docs-canon:global:end -->'
  BLOCK="${BEGIN_MARK}
저장소나 지정된 사무 업무 폴더에서 작업을 착수·재개·완료·보류하거나 TODO·PENDING·완료 이력·정본 문서를 고칠 때 설치된 \`docs-canon\` 스킬을 따른다.
로컬 프로젝트 작업 착수·재개 시 TODO가 없어도 docs-canon의 scripts/check_docs.py에 프로젝트 루트와 --board ensure를 주어 칸반을 열고 주소를 알린다. 같은 세션에서도 새 변경 작업마다 이를 실행해 꺼진 보드를 다시 켜고, 중단된 일괄 작업은 자동 재개하지 않는다. 개발·사무 업무의 착수와 재개 시 docs-canon의 스킬 탐색 절차로 로컬 후보를 찾고, 부족하면 공식 사이트와 공개 커뮤니티에서 후보를 찾는다. 환경 구축과 스킬 설치·갱신은 docs-canon의 설치 보안 규칙을 따른다. 공식 저장소·공식 배포 도메인만 허용하며, 사용자가 지정한 두 SkillBook의 본인 게시 버전만 출처 예외로 둔다. 외부 스크립트는 실행 전에 검토하고 제공된 체크섬과 디지털 서명을 각각 검증한다. 의심스러운 설치 명령을 실행했다면 즉시 중단하고 영향받은 세션 폐기와 인증정보 교체 절차를 따른다. 검토한 스킬만 해당 업무와 단계에 연결한다. 남은 공백만 보완하거나 신설한다. 문서 작성·수정에는 humanize를 기본 적용하고 원문·수치·인용과 지정 양식을 보존한다. 사용자가 지정한 새 사무 폴더는 일반 초기화에 앞서 --init --office <유형> --board ensure로 준비하고 원문·식별정보를 외부 검색에 쓰지 않는다. 기존 탭을 재사용하며 원격·CI·조회 전용·명시적 비활성화는 제외한다. docs-canon -init 요청은 --init --board ensure로 처리한다. 초기화 시 현재 에이전트가 구현과 문서를 대조해 상태와 근거 있는 작업 후보를 기록한다. 사용자가 구현·검토 연계를 지정한 경우 docs-canon의 자동 검토 절차에 따라 구현·자체 검증 후 --handoff로 검토 의견을 받아 대조하고 반영 결과를 알린다.
착수와 완료 전에 검사기의 --translations 첫 줄에서 작성 언어를 확인한다. 사용자가 지정한 언어와 필수 양식을 우선하고, 프로젝트에서 선택한 새 문서 언어가 없으면 시스템 표시 언어를 따른다. 화면이나 기존 원문 언어로 결정하지 않는다. 새 문서·작업명·다음 행동·완료 이력도 같은 기준으로 작성하고 변경 문구를 --changed --strict-warnings로 확인한다. 번역은 관리 요청이 있는 언어만 원본을 보존하며 갱신한다. 같은 프로젝트의 칸반이 열려 있으면 해당 탭을 유지하고 추가로 열지 않는다.
프로젝트의 더 엄격한 규칙이 우선이며, 이 지침은 삭제·커밋·푸시·배포 권한을 새로 부여하지 않는다.
${END_MARK}"

  update_rules() {
    local file="$1" tmp
    mkdir -p "$(dirname "$file")"
    tmp=$(mktemp)
    if [[ -f "$file" ]]; then
      # 마커 순서·중복과 읽기 오류를 모두 검사하고, 실패한 출력은 적용하지 않는다.
      # macOS awk rejects literal newlines in -v arguments.
      if ! DC_RULES_BLOCK="$BLOCK" awk -v begin="$BEGIN_MARK" -v end="$END_MARK" '
        BEGIN {block=ENVIRON["DC_RULES_BLOCK"]}
        {line=$0; sub(/\r$/, "", line)}
        index(line, begin) {
          if (line != begin || state != 0) exit 2
          state=1; print block; next
        }
        index(line, end) {
          if (line != end || state != 1) exit 2
          state=2; next
        }
        state != 1 {print}
        END {
          if (state == 1) exit 2
          if (state == 0) print "\n" block
        }
      ' "$file" > "$tmp"; then
        rm "$tmp"
        fail "$(message "전역 지침 읽기 오류 또는 잘못된 마커로 변경하지 않음 — $file" "Cannot read global rules or markers are invalid. File unchanged — $file")"
      fi
    else
      printf '%s\n' "$BLOCK" > "$tmp"
    fi
    if [[ -f "$file" ]] && cmp -s "$file" "$tmp"; then
      rm "$tmp"
      message "전역 지침 변경 없음: $file" "Global rules unchanged — $file"
    else
      if [[ -f "$file" ]]; then
        local b="${file}.backup-${STAMP}" i=0
        while [[ -e "$b" || -L "$b" ]]; do i=$((i+1)); b="${file}.backup-${STAMP}-${i}"; done
        cp -p "$file" "$b"
        message "전역 지침 백업: $b" "Global rules backed up at $b"
      fi
      # 심볼릭 링크로 관리하는 지침은 링크와 권한을 유지하고 내용만 바꾼다.
      cat "$tmp" > "$file" || { rm "$tmp"; fail "$(message "전역 지침에 쓸 수 없습니다. 파일 권한과 링크 대상을 확인하세요 — $file" "Cannot write global rules. Check permissions and the link target — $file")"; }
      rm "$tmp"
      message "전역 지침 적용: $file" "Global rules updated — $file"
    fi
  }

  update_rules "$HOME/.claude/CLAUDE.md"
  update_rules "$HOME/.codex/AGENTS.md"
  update_rules "$HOME/.gemini/GEMINI.md"
fi

message "설치 완료. 새 Claude Code / Codex / Gemini 세션에서 docs-canon 스킬을 확인하세요." "Installation complete. Check docs-canon in a new Claude Code, Codex or Gemini session."
