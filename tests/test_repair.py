import unittest
from app import diagnose, render_code, valid_path, RouterError
class RepairTests(unittest.TestCase):
    def test_missing_dependency(self):
        r=diagnose("ModuleNotFoundError: No module named 'fastapi'","requirements.txt","uvicorn==0.30.0\n")
        self.assertTrue(r["eligible"]); self.assertIn("+fastapi",r["diff"])
        self.assertFalse(diagnose("ModuleNotFoundError: No module named 'fastapi'","requirements.txt",r["patched"])["eligible"])
    def test_unknown_package_no_patch(self):
        self.assertFalse(diagnose("ModuleNotFoundError: No module named 'untrusted_pkg'","requirements.txt","")["eligible"])
    def test_npm(self):
        r=diagnose("npm error Unknown command: build",".github/workflows/ci.yml","steps:\n  - run: npm build\n")
        self.assertTrue(r["eligible"]);self.assertIn("npm run build",r["patched"])
    def test_pytest(self):
        r=diagnose("pytest: command not found",".github/workflows/ci.yml","steps:\n  - run: pytest -q\n")
        self.assertIn("python -m pytest -q",r["patched"])
    def test_render_escapes(self):
        self.assertEqual(render_code("x({{repo}})",{"repo":'a"b'}),'x("a\\"b")')
    def test_missing_template_value(self):
        with self.assertRaises(RouterError):render_code("{{unknown}}",{})
    def test_repository_url_normalization(self):
        from app import normalize_repo
        from fastapi import HTTPException
        self.assertEqual(normalize_repo("https://github.com/shivam62028/Quackathon-PipelineMedic/actions"),"shivam62028/Quackathon-PipelineMedic")
        self.assertEqual(normalize_repo("o/r.git"),"o/r")
        with self.assertRaises(HTTPException): normalize_repo("https://example.com/o/r")
    def test_scope(self):
        self.assertFalse(valid_path("../secret"));self.assertTrue(valid_path(".github/workflows/ci.yml"))
if __name__=="__main__":unittest.main()
