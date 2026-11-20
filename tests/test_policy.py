import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_policy.py"


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        (self.repo / "scripts").mkdir()
        shutil.copy(SCRIPT, self.repo / "scripts/check_policy.py")
        (self.repo / "initial.py").write_text("value = 1\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "Initial baseline")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True, stderr=subprocess.PIPE)

    def check(self):
        return subprocess.run(
            [sys.executable, "scripts/check_policy.py", "--base", self.base],
            cwd=self.repo, text=True, capture_output=True, env=os.environ.copy(),
        )

    def write(self, name, content):
        (self.repo / name).write_text(content, encoding="utf-8")

    def test_python_comment_and_docstring_fail_but_ui_string_passes(self):
        self.write("new.py", 'label = "中文"\n')
        self.assertEqual(self.check().returncode, 0)
        self.write("new.py", 'label = "中文"\n# 中文\n')
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("comment", result.stderr)
        self.write("new.py", 'def example():\n    """中文"""\n')
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("docstring", result.stderr)
        self.write("new.py", "def broken(:\n")
        self.assertNotEqual(self.check().returncode, 0)

    def test_document_pair_and_links_are_required(self):
        self.write("guide.md", "English\n")
        self.assertIn("missing paired document", self.check().stderr)
        self.write("guide.zh-CN.md", "中文\n")
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing visible link", result.stderr)
        self.write("guide.md", "[中文](guide.zh-CN.md)\n")
        self.write("guide.zh-CN.md", "[English](guide.md)\n")
        self.assertEqual(self.check().returncode, 0)

    def test_commit_subject_and_body(self):
        self.assertIn("Checking 0 commit(s)", self.check().stdout)
        self.write("initial.py", "value = 2\n")
        self.git("add", "initial.py")
        self.git("commit", "-qm", "English subject", "-m", "English body")
        self.assertEqual(self.check().returncode, 0)
        self.git("commit", "--allow-empty", "-qm", "English subject", "-m", "中文正文")
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("commit message", result.stderr)
        self.git("commit", "--allow-empty", "-qm", "中文标题")
        self.assertIn("commit message", self.check().stderr)


if __name__ == "__main__":
    unittest.main()
