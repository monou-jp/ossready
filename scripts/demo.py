#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ossready のお試し用。「うっかり」を仕込んだ見本のリポジトリを一時フォルダに作り、ossready で調べます。

    python3 scripts/demo.py            見本を作って調べる
    python3 scripts/demo.py --history  過去のコミットも調べる
    python3 scripts/demo.py --fixed    直したあとの見本を調べる（--history を付けると、履歴に残った .env が見つかる）
    python3 scripts/demo.py --keep     見本のフォルダを消さずに残す（中を見てみたいとき）

ホームの言葉の登録（~/.ossready/words.txt）は変えません。言葉は環境変数 OSSREADY_WORDS で渡します。
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "ossready.py"
WORD = "見本病院"
# このファイル自体が引っかからないように、危ない文字列は分けて書く
PASSWORD = "tR9x" + "k2Lp"
KEY = "AKIA" + "Q3EXAMPLE7MD2K4N"


def put(root, name, text):
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def make(root, fixed):
    env = dict(os.environ, GIT_AUTHOR_NAME="demo", GIT_AUTHOR_EMAIL="demo@example.com", GIT_COMMITTER_NAME="demo", GIT_COMMITTER_EMAIL="demo@example.com")
    git = lambda *a: subprocess.run(["git", "-C", str(root)] + list(a), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    git("init", "-q")
    put(root, "app.py", "print('hello')\n")
    # 1回目のコミットで .env を入れてしまい、あとで消した（--fixed でも履歴には残る）
    put(root, ".env", "DB_PASSWORD=" + PASSWORD + "\n")
    git("add", ".")
    git("commit", "-q", "-m", "first")
    git("rm", "-q", "--cached", ".env")
    os.remove(str(root / ".env"))
    if fixed:
        put(root, "README.md", "# shift-system\n\nシフト表を作るツールです。\n\n## 使い方\n\n```\npython report.py\n```\n\n## ライセンス\n\nMIT\n")
        put(root, "LICENSE", "MIT License\n")
        put(root, ".gitignore", ".env\n*.db\n.idea/\n__pycache__/\n")
        put(root, "report.py", "import os\n# サンプル病院 向けのシフト表\nDB_PASSWORD = os.environ['DB_PASSWORD']\nOUT = 'output/'\n")
    else:
        put(root, "README.md", "# shift-system\n\n![画面](docs/screen.png)\n\nシフト表を作るツールです。\n")
        put(root, "report.py", "# " + WORD + " 向けのシフト表\nOUT = r'C:\\Users\\" + "yamada\\Desktop\\out'\nDB_PASSWORD = '" + PASSWORD + "'\nAWS_KEY = '" + KEY + "'\n")
        put(root, "config.yml", "smtp:\n  user: " + "tanaka" + "@mihon-hp.jp\n  tel: 079-" + "555-0142\n")
        put(root, "app.db", "SQLite format 3\n")
        put(root, ".idea/workspace.xml", "<project/>\n")
    git("add", "-A")
    git("commit", "-q", "-m", "second")


def main():
    args = sys.argv[1:]
    fixed, keep = "--fixed" in args, "--keep" in args
    passthru = [a for a in args if a not in ("--fixed", "--keep")]
    base = Path(tempfile.mkdtemp(prefix="ossready-demo-"))
    root = base / ("shift-ok" if fixed else "shift-system")
    root.mkdir()
    try:
        make(root, fixed)
        env = dict(os.environ, OSSREADY_WORDS=WORD)
        print("$ python3 ossready.py " + " ".join(passthru) + "\n", flush=True)
        return subprocess.call([sys.executable, str(TOOL), str(root)] + passthru, env=env)
    finally:
        if keep:
            print("\n見本のフォルダ: %s" % root)
        else:
            shutil.rmtree(str(base), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
