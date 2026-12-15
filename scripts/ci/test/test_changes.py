"""Test di scripts/ci/changes.py su un repository git temporaneo (mai il repo vivo)."""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import changes  # noqa: E402


class IsDocsOnlyTests(unittest.TestCase):
    def test_docs_and_markdown(self):
        self.assertTrue(changes.is_docs_only(["docs/deployment.md", "CLAUDE.md", "satosa/CLAUDE.md",
                                              "docs/screenshots/x.png"]))

    def test_code_or_config(self):
        for f in ["satosa/plugins/i18n.py", "publiccode.yml", "docker-compose.yaml",
                  ".github/workflows/ci.yml", "config-api/app/templates/x.html.j2", "docs.py", "README.mdx"]:
            self.assertFalse(changes.is_docs_only(["docs/a.md", f]), f)

    def test_empty_means_run_everything(self):
        self.assertFalse(changes.is_docs_only([]))


class NeedsCodeTests(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@t"}
        self.env = {**os.environ, **env}
        self.git("init", "-q")
        pathlib.Path("app.py").write_text("x = 1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", *args], check=True, capture_output=True, text=True, env=self.env).stdout

    def commit(self, path, text):
        p = pathlib.Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        self.git("add", ".")
        self.git("commit", "-qm", path)

    def test_docs_only_skips(self):
        self.commit("docs/x.md", "doc\n")
        self.assertFalse(changes.needs_code(self.base))

    def test_code_runs(self):
        self.commit("app.py", "x = 2\n")
        self.assertTrue(changes.needs_code(self.base))

    def test_code_moved_into_docs_runs(self):
        pathlib.Path("docs").mkdir()
        self.git("mv", "app.py", "docs/app.md")
        self.git("commit", "-qm", "move")
        self.assertTrue(changes.needs_code(self.base))

    def test_missing_or_bad_base_runs(self):
        self.assertTrue(changes.needs_code(None))
        self.assertTrue(changes.needs_code("0" * 40))


if __name__ == "__main__":
    unittest.main()
