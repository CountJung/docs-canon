#!/usr/bin/env python3
"""docs-canon 정본에서 설치 파일, 문서 검사기, Git 회귀 시험과 선택 도구를 점검한다."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = """
LICENSE.md assets/MASTER_PLAN.md
references/check.md references/task-list.md references/work-hygiene.md references/office.md
SKILL.md README.md install-global.ps1 install-global.sh
scripts/check_docs.py scripts/check_copies.py scripts/doctor.py
scripts/board_context.py scripts/board_origin.py scripts/board_translate.py scripts/board_translate.html scripts/test_board_extensions.py
scripts/board_chat.py scripts/claude_statusline.py scripts/board_chat.html scripts/test_board_chat.py scripts/init_project.py scripts/test_init_project.py scripts/document_names.py scripts/test_document_names.py scripts/board_flow.py scripts/board_flow.html scripts/test_board_flow.py scripts/board_queue.py scripts/queue_cli.py scripts/queue_store.py scripts/board_queue.html scripts/test_board_queue.py
scripts/skill_intake.py scripts/test_skill_intake.py scripts/skill_review.py scripts/test_skill_review.py references/office/office-accounting.md references/office/office-general.md references/office/office-legal.md references/office/office-medical.md references/office/office-reporting.md
scripts/board_scope.py scripts/board_files.js scripts/board_images.py scripts/test_board_images.py
scripts/writing.py scripts/test_check_docs.py scripts/test_check_copies.py scripts/test_doctor.py
references/credential-protection.md references/formats.md references/rules.md
references/skillbook-license.md references/verification-policy.md references/worked-example.md
assets/AGENTS.md assets/ARCHITECTURE.md assets/CLAUDE.md assets/DECISIONS.md
assets/HARNESS_MAP.md assets/JOURNAL.md assets/MASTER_PLAN.html assets/PROJECT_MAP.md
assets/STATUS.md assets/TODO.md assets/tasks/TASK_TEMPLATE.md
""".split()


def check_package(root):
    missing = [p for p in REQUIRED if not (root / p).is_file() or not (root / p).stat().st_size]
    if missing:
        raise ValueError("누락되거나 빈 패키지 파일 — " + ", ".join(missing))
    if "name: docs-canon" not in (root / "SKILL.md").read_text(encoding="utf-8-sig").splitlines()[:3]:
        raise ValueError("docs-canon 정본의 SKILL.md를 확인하세요.")


def project_tools(project):
    """상위 세 단계의 파일명과 프로젝트 형식만 확인한다. 프로젝트 명령은 실행하지 않는다."""
    tools = {}
    skip = {".git", ".venv", "node_modules", "bin", "obj", "target", "dist", "build", "packages"}
    for folder, dirs, files in os.walk(project):
        base = Path(folder)
        if len(base.relative_to(project).parts) >= 2:
            dirs.clear()
        else:
            dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".")
                       and (base / d).resolve().is_relative_to(project)]
        for name in files:
            if name == "Cargo.toml":
                tools.update(cargo="Rust 툴체인과 rust-toolchain 설정 확인")
            elif name == "package.json":
                tools.update(node="Node.js 버전과 프로젝트의 패키지 관리자 확인")
                for lock, cmd in [("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"),
                                  ("package-lock.json", "npm")]:
                    if lock in files:
                        tools[cmd] = "프로젝트의 잠금 파일과 버전 확인"
            elif name.endswith((".csproj", ".fsproj", ".vbproj")):
                path = base / name
                if not path.is_file() or path.is_symlink():
                    continue
                try:
                    with path.open("rb") as stream:
                        header = stream.read(4096).lower()
                except OSError:
                    print(f"[참고] 프로젝트 파일 읽기 실패, 판별 생략 — {name}")
                    continue
                if b"<targetframeworkversion" in header or b"toolsversion=" in header:
                    tools["MSBuild"] = "Visual Studio Build Tools와 .NET Framework 대상 팩 확인"
                else:
                    tools["dotnet"] = ".NET SDK와 global.json 확인"
            elif name == "global.json":
                tools["dotnet"] = ".NET SDK와 global.json 확인"
            elif name in ("pyproject.toml", "requirements.txt"):
                tools["python"] = "프로젝트의 Python 버전과 가상 환경 확인"
            elif name in ("pom.xml", "build.gradle", "build.gradle.kts"):
                tools["javac"] = "JDK와 프로젝트 빌드 래퍼 확인"
    return tools


def optional_tools(profile, project):
    for name, fallback in [("graphify", "프로젝트 지도와 소스 검색"),
                           ("unslop-anything", "실제 화면 직접 검토")]:
        found = any((profile / host / "skills" / name / "SKILL.md").is_file()
                    for host in (".agents", ".claude"))
        print(f"[선택] {name} — " + ("스킬 파일 확인" if found else f"미발견, 대안은 {fallback}"))
    if project:
        tools = project_tools(project)
        if not tools:
            print("[참고] 프로젝트 도구 자동 판별 불가. HARNESS_MAP과 실제 빌드 지침을 확인하세요.")
        for tool, hint in sorted(tools.items()):
            state = "PATH에서 발견" if shutil.which(tool) else "PATH에서 미발견"
            print(f"[프로젝트] {tool} — {state}. {hint}")


def check_adapter(folder):
    pointer = (folder / "SKILL.md").read_text(encoding="utf-8-sig")
    if "name: docs-canon" not in pointer.splitlines()[:3]:
        raise ValueError("공용 진입점 SKILL.md가 잘못되었습니다.")
    if folder.samefile(ROOT):
        return
    # Windows 설치기는 절대 경로를 기록한다. Git Bash의 ln은 사본을 만들기도 한다.
    if os.name == "nt" and (str(ROOT / "SKILL.md").casefold() in pointer.casefold()
                            or pointer == (ROOT / "SKILL.md").read_text(encoding="utf-8-sig")):
        return
    raise ValueError("공용 진입점이 현재 정본을 가리키지 않습니다.")


def smoke(checker):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "docs").mkdir()
        (root / "README.md").write_text("[index](docs/README.md)", encoding="utf-8")
        index = root / "docs/README.md"
        for content, expected, marker, extra in [
                ("# Docs", 0, ".md 2개", []),
                ("[bad](missing.md)", 1, "missing.md", []),
                ("# Docs", 1, "새 완료", ["--closed-id", "DOC-12"])]:
            index.write_text(content, encoding="utf-8")
            result = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(checker),
                                     str(root), "--registry", "README.md", *extra],
                                    capture_output=True, timeout=30)
            if result.returncode != expected or marker.encode() not in result.stdout:
                raise ValueError(f"문서 검사기 동작 오류 — {checker} (기대 {expected}, 실제 {result.returncode})")
    print(f"[통과] 정상 문서·깨진 링크·종료 근거 누락 판별 — {checker}")


def run_tests(folder):
    suite = unittest.TestLoader().discover(str(folder), pattern="test_*.py")
    if not suite.countTestCases():
        raise ValueError("회귀 시험 0건. 패키지의 scripts/test_*.py를 확인하세요.")
    result = unittest.TextTestRunner(stream=sys.stdout).run(suite)
    executed = result.testsRun - len(result.skipped)
    if not result.wasSuccessful() or executed <= 0:
        raise ValueError(f"회귀 시험 실패 또는 실행 0건 (실행 {executed}, 생략 {len(result.skipped)})")
    print(f"[통과] Git 변경 범위 포함 회귀 시험 {executed}건, 생략 {len(result.skipped)}건")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, help="선택 도구를 조사할 프로젝트 폴더")
    parser.add_argument("--profile", type=Path, default=Path.home(), help="설치 대상 사용자 홈")
    parser.add_argument("--adapter", type=Path, help="설치한 공용 진입점 폴더")
    parser.add_argument("--preflight", action="store_true", help="설치 전 패키지와 도구만 확인")
    args = parser.parse_args()
    if sys.version_info < (3, 9):
        parser.error("Python 3.9 이상이 필요합니다. 설치기의 doctor로 실행 환경을 확인하세요.")
    if args.project and not args.project.is_dir():
        parser.error("프로젝트 폴더가 없습니다.")
    print(f"[확인] Python {sys.version.split()[0]} · {sys.platform} · {sys.executable}")
    check_package(ROOT)
    print(f"[확인] 필수 파일 {len(REQUIRED)}개 · {ROOT}")
    # 호출한 저장소의 인덱스, 전역 Hook과 Git 설정을 임시 시험에 상속하지 않는다.
    for name in list(os.environ):
        if name.startswith("GIT_"):
            del os.environ[name]
    os.environ.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                      GIT_CEILING_DIRECTORIES=str(Path(tempfile.gettempdir()).resolve()))
    try:
        git = subprocess.run(["git", "--version"], capture_output=True, timeout=10, check=True)
        if not git.stdout.startswith(b"git version "):
            raise ValueError("Git 버전을 판독하지 못했습니다.")
        print("[확인]", git.stdout.decode(errors="replace").strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        if not args.preflight:
            smoke(ROOT / "scripts/check_docs.py")
        raise ValueError("Git 실행 불가. 변경 범위·무시 파일·전체 회귀 검증에 Git이 필요합니다. README.md를 확인하세요.")
    if args.preflight:
        print("[docs-canon:preflight] 설치 전 확인 통과")
        return
    try:
        optional_tools(args.profile, args.project.resolve() if args.project else None)
    except (OSError, RuntimeError):
        print("[참고] 선택 도구 경로를 확인할 수 없어 자동 판별을 생략합니다.")
    smoke(ROOT / "scripts/check_docs.py")
    if args.adapter:
        check_adapter(args.adapter)
        smoke(args.adapter / "scripts/check_docs.py")
    run_tests(ROOT / "scripts")
    print("[docs-canon:ready] 준비 완료 — 문서 검사와 Git 회귀 검증 통과")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"[오류] {error}")
