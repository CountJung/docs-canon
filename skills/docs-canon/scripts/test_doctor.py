"""설치 하네스의 누락·오인 성공·선택 도구 판별 회귀 시험."""
import contextlib
from io import StringIO
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import doctor


class DoctorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def write(self, name, content="example"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_every_entry_point_names_the_same_minimum_python(self):
        major, minor = doctor.MIN_PYTHON
        text = {name: (doctor.ROOT / name).read_text(encoding="utf-8-sig")
                for name in ("install-global.ps1", "install-global.sh", "README.md", "references/check.md")}
        for name in ("install-global.ps1", "install-global.sh"):
            self.assertIn(f"sys.version_info >= ({major},{minor})", text[name])
            self.assertIn(f"Python {major}.{minor}+", text[name])
        package = re.search(r"Python\.Python\.3\.\d+", text["install-global.ps1"])[0]
        self.assertEqual(set(re.findall(r"Python\.Python\.3\.\d+", text["README.md"])), {package})
        self.assertIn("python3.{" + package.rsplit(".", 1)[1] + f"..{minor}}}", text["install-global.sh"])
        for name, body in text.items():
            self.assertIn(f"Python {major}.{minor} 이상", body, name)

    def test_skill_body_stays_small(self):
        """The whole body is read on every call. Move details to README.md or references/ instead of raising the limit."""
        body = (doctor.ROOT / "SKILL.md").read_text(encoding="utf-8-sig")
        self.assertLessEqual(len(body), 11_000)

    def test_package_requires_tests_references_and_templates(self):
        doctor.check_package(doctor.ROOT)
        for name in doctor.REQUIRED:
            self.write(name)
        self.write("SKILL.md", "---\nname: docs-canon\n---\n")
        doctor.check_package(self.root)
        for name in ("scripts/test_check_docs.py", "references/rules.md", "assets/HARNESS_MAP.md"):
            with self.subTest(name=name):
                self.write(name, "")
                with self.assertRaisesRegex(ValueError, name):
                    doctor.check_package(self.root)
                self.write(name)

    def test_batch_reports_failure_and_skips(self):
        def fail():
            self.fail("expected failure")

        def skip():
            self.skipTest("expected skip")

        count, skipped, passed, output = doctor.run_batch(
            [unittest.FunctionTestCase(test) for test in (fail, skip)])
        self.assertEqual((count, skipped, passed), (2, 1, False))
        self.assertIn("expected failure", output)

    def test_no_tests_is_not_success(self):
        with contextlib.redirect_stdout(StringIO()), self.assertRaises(ValueError):
            doctor.run_tests(self.root)

    def test_each_test_file_runs_directly(self):
        # Without this entry point, direct execution passes with zero tests.
        for path in (doctor.ROOT / "scripts").glob("test_*.py"):
            with self.subTest(path=path.name):
                self.assertIn("unittest.main()", path.read_text(encoding="utf-8").splitlines()[-1])

    def test_invalid_adapter_rejected(self):
        for pointer in ("", "---\nname: docs-canon\n---\nwrong/SKILL.md"):
            self.write("SKILL.md", pointer)
            with self.assertRaises(ValueError):
                doctor.check_adapter(self.root)

    def test_unreadable_project_does_not_block_other_tools(self):
        self.write("app.csproj")
        self.write("Cargo.toml")
        with patch.object(Path, "open", side_effect=PermissionError), contextlib.redirect_stdout(StringIO()):
            self.assertEqual(set(doctor.project_tools(self.root)), {"cargo"})

    def test_checker_ignoring_invalid_link_is_rejected(self):
        fake = self.write("checker.py", "print('.md 2개')")
        with self.assertRaises(ValueError):
            doctor.smoke(fake)

    def test_tools_from_project_files_exclude_build_outputs(self):
        self.write("src/client/app.csproj", "<Project Sdk='Microsoft.NET.Sdk'/>")
        self.write("legacy/server.csproj", "<Project ToolsVersion='4.0'/>")
        self.write("web/package.json", "{}")
        self.write("web/pnpm-lock.yaml")
        self.write("worker/Cargo.toml")
        self.write("node_modules/unused/pom.xml")
        self.write("target/requirements.txt")
        self.assertEqual(set(doctor.project_tools(self.root)), {"dotnet", "MSBuild", "node", "pnpm", "cargo"})

    def test_optional_skills_do_not_run_project_commands(self):
        self.write(".agents/skills/graphify/SKILL.md")
        self.write("package.json", '{"scripts":{"test":"exit 1"}}')
        with patch("check_docs.korean_console", return_value=True), contextlib.redirect_stdout(StringIO()) as output:
            doctor.optional_tools(self.root, self.root)
        self.assertIn("graphify — 스킬 파일 확인", output.getvalue())
        self.assertIn("unslop-anything — 미발견", output.getvalue())
        self.assertIn("node", output.getvalue())


if __name__ == "__main__":
    unittest.main()
