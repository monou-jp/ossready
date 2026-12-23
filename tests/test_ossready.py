import json, os, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
TOOL = str(Path(__file__).resolve().parents[1] / "ossready.py")
README = "# x\n## 使い方\nabc\n## ライセンス\nBSD\n"

class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.d = Path(self.t.name).resolve() / "repo"; self.h = self.d.parent / "home"; self.d.mkdir(); self.h.mkdir()
        self.env = dict(os.environ, HOME=str(self.h), USERPROFILE=str(self.h), PYTHONIOENCODING="utf-8", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@example.com", GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@example.com")
        self.put("LICENSE", "x"); self.put("README.md", README); self.put(".gitignore", ".env\n")
    def tearDown(self): self.t.cleanup()
    def put(self, n, s):
        p = self.d / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(s if isinstance(s, bytes) else s.encode("utf-8"))
    def go(self, *a):
        r = subprocess.run([sys.executable, TOOL, str(self.d), "--json"] + list(a), stdout=subprocess.PIPE, env=self.env); j = json.loads(r.stdout.decode("utf-8")); self.assertEqual(r.returncode, 0 if j["ok"] else 1); return j, [(i["level"], i["kind"], i["text"]) for i in j["items"]]
    def text(self, *a): return json.dumps(self.go(*a)[1], ensure_ascii=False)
    def git(self, *a): subprocess.run(["git", "-C", str(self.d)] + list(a), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=self.env)
    def word(self, *w): subprocess.run([sys.executable, TOOL] + [x for v in w for x in ("--add-word", v)], stdout=subprocess.DEVNULL, env=self.env)

    def test_clean(self): self.assertEqual(self.go()[1], [])
    def test_files(self):
        for n in (".env", "data.db", "id_rsa", "a.py.bak", ".idea/x.xml", "s.key"): self.put(n, "x")
        self.put(".env.example", "A=1"); t = self.text()
        for n in (".env（", "data.db", "id_rsa", "a.py.bak", ".idea/", "s.key"): self.assertIn(n, t)
        self.assertNotIn(".env.example", t)
    def test_words(self):
        self.word("見本病院", "ABC Clinic"); self.put("a.py", "# 見 本\u3000病院 向け\n# ＡＢＣｃｌｉｎｉｃ\n"); self.put("docs/見本病院.txt", "x"); self.put("s.txt", "見本病院".encode("cp932")); self.put("n.md", "見本\n病院\n")
        with zipfile.ZipFile(str(self.d / "m.docx"), "w") as z: z.writestr("word/document.xml", "<w>見本</w><w>病院</w>")
        j, r = self.go(); hit = {(i["path"], i["line"]) for i in j["items"] if i["kind"] == "登録した言葉"}; self.assertEqual(hit, {("a.py", 1), ("a.py", 2), ("docs/見本病院.txt", 0), ("s.txt", 1), ("n.md", 0), ("m.docx", 0)})
    def test_secrets(self):
        self.put("c.py", "K='AKIA" + "ABCDEFGHIJKLMNOP'\nDB_PASSWORD = 'tR9xk2Lp'\nurl='mysql://root:h8Kd2x@db/x'\n"); self.assertEqual(sum(k == "認証情報" for _, k, _ in self.go()[1]), 3); self.assertNotIn("tR9xk2Lp", self.text())
        self.put("c.py", "password = 'your-password'\nPASSWORD='ここに入力'\npassword=os.environ['X']\nsecret_key = '${SECRET}'\nurl='mysql://user:password@localhost/x'\napi_key='tR9xk2Lp99' # ossready: ignore\n"); self.assertEqual(self.go()[1], [])
    def test_personal(self):
        self.put("a.txt", r"C:\Users\mickey\x" + "\n/home/mickey/y\nme@monou.jp\n079-999-9999\n"); self.assertEqual(sorted(k for _, k, _ in self.go()[1]), ["メールアドレス", "個人のパス", "個人のパス", "電話番号"])
        self.put("a.txt", r"C:\Users\ユーザー名\x" + "\n/home/user/y\na@example.com\n03-1234-5678\nimg@2x.png\n2026-12-23\n"); self.assertEqual(self.go()[1], []); self.put("a.txt", "me@monou.jp\n"); self.put(".ossready.json", '{"allow":["me@monou.jp"]}'); self.assertEqual(self.go()[1], [])
        self.put("a.txt", "x@monou.jp\n"); self.put(".ossready.json", '{"ignore":["a.txt"]}'); self.assertEqual(self.go()[1], [])
    def test_docs(self):
        self.put("README.md", README + "[a](docs/a%20b.md) [n](nai.md#x) ![i](/i.png) [w](https://example.com) [t](#x)\n```\n[c](code.md)\n```\n`[d](d.md)`\n"); self.put("docs/a b.md", "x"); self.assertEqual([x for _, k, x in self.go()[1] if k == "リンク切れ"], ["nai.md#x", "/i.png"])
        self.put("README.md", "# x\n"); self.assertEqual(len([1 for _, k, _ in self.go()[1] if k == "書類"]), 2); (self.d / "LICENSE").unlink(); self.assertIn("LICENSE がない", self.text())
        self.put("pyproject.toml", '[project]\nversion = "1.0"\n'); self.put("m.py", '__version__ = "1.1"\n'); self.assertIn("バージョン", self.text()); self.put("m.py", "<<<<<<< HEAD\n"); self.assertIn("競合", self.text())
    def test_git(self):
        self.git("init"); self.put(".env", "A=1"); self.assertEqual(self.go()[1], [])           # .gitignore 済みは対象外
        self.git("add", "-f", ".env"); self.assertIn(".env（", self.text()); self.git("rm", "--cached", ".env")
        self.word("見本病院"); self.put("a.py", "# 見本病院\n"); self.git("add", "."); self.git("commit", "-m", "1"); self.put("a.py", "# x\n"); self.git("commit", "-am", "2"); self.assertEqual(self.go()[1], []); self.assertIn("過去のコミット", self.text("--history"))
        subprocess.run([sys.executable, TOOL, str(self.d), "--install-hook"], check=True, stdout=subprocess.DEVNULL, env=self.env); bare = self.d.parent / "b.git"; subprocess.run(["git", "init", "--bare", str(bare)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=self.env); self.git("push", str(bare), "HEAD:main")
        self.put("k.key", "x"); self.assertRaises(subprocess.CalledProcessError, self.git, "push", str(bare), "HEAD:main2")
if __name__ == "__main__": unittest.main()
