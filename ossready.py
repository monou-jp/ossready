#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ossready - 公開前の「うっかり」を見つけるツール

使い方:
    python3 ossready.py                      今のフォルダを調べる
    python3 ossready.py path/to/repo         場所を指定して調べる
    python3 ossready.py --add-word 顧客名     出てはいけない言葉を登録する（リポジトリの外に保存）
    python3 ossready.py --history            過去のコミットの中も調べる
    python3 ossready.py --install-hook       git push の直前に自動で調べるようにする
"""
import argparse
import fnmatch
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path

__version__ = "1.0.0"
WORDS = Path(os.path.expanduser("~")) / ".ossready" / "words.txt"
CONFIG = ".ossready.json"
MAX_READ = 5 * 1024 * 1024
NG, WARN, INFO = "ng", "warn", "info"
MARK = {NG: ("[ NG ]", "31"), WARN: ("[注意]", "33"), INFO: ("[情報]", "36")}
SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "__pycache__", ".tox", ".mypy_cache", ".pytest_cache"}

# (種類, 名前のパターン, 説明)
FILES = [
    (NG, (".env", ".env.*", "*.env"), "環境設定ファイル（パスワードなどが入りやすい）"),
    (NG, ("*.pem", "*.key", "*.p12", "*.pfx", "id_rsa", "id_ed25519", "id_ecdsa", "*.ppk", ".htpasswd", "credentials.json", "*service-account*.json", ".pypirc", ".netrc"), "鍵・認証情報のファイル"),
    (NG, ("*.db", "*.sqlite", "*.sqlite3", "*.db-wal", "*.db-shm", "*.mdb", "*.accdb", "*.dump"), "データベース"),
    (NG, ("*.bak", "*.orig", "*~", "*.swp", "*.old"), "控え・一時ファイル"),
    (WARN, ("*.log",), "ログファイル"),
    (WARN, ("*.xlsx", "*.xls", "*.csv", "*.tsv", "*.docx", "*.pdf"), "実データや社内文書かもしれないファイル"),
    (WARN, (".DS_Store", "Thumbs.db", "desktop.ini", "*.pyc"), "OS や Python が作る不要なファイル"),
]
DIRS = {".idea": "エディタの個人設定", ".vscode": "エディタの個人設定", "__pycache__": "Python が作る不要なファイル", "node_modules": "インストールで作られるフォルダ", "venv": "仮想環境", ".venv": "仮想環境"}
SAFE_ENV = (".env.example", ".env.sample", ".env.template", ".env.dist", "example.env", "sample.env")

SECRETS = [
    ("秘密鍵", r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
    ("AWS のアクセスキー", r"\bAKIA[0-9A-Z]{16}\b"),
    ("GitHub のトークン", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("Google の API キー", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("Slack のトークン", r"\bxox[abprs]-[0-9A-Za-z-]{10,}"),
    ("Stripe の本番キー", r"\b[sr]k_live_[0-9A-Za-z]{16,}"),
    ("API キー", r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{24,}"),
    ("接続情報に書かれたパスワード", r"\b(?:mysql|postgres(?:ql)?|mongodb(?:\+srv)?|redis|amqp|ftp|smtp|https?)(?:\+\w+)?://[^\s:/@'\"{}$<>]+:(?!\*|x{3}|pass(?:word)?@|[{$<%])[^\s:/@'\"{}$<>]{3,}@"),
]
ASSIGN = re.compile(r"""(?i)\b([\w.-]*(?:passw(?:or)?d|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)[\w-]*)["']?\s*[:=]\s*(["'])([^"'\s]{6,})\2""")
DUMMY = re.compile(r"(?i)^(?:x+|\*+|\.+|password|passw0rd|changeme|change[-_]me.*|your.*|example.*|dummy.*|test.*|sample.*|secret|todo.*|none|null|<.*>|\$\{?.*|\{.*\}|%.*%|.*(?:ここ|パスワード|入力|変更).*)$")
HOME = re.compile(r"(?i)(?:[a-z]:[\\/]+users[\\/]+|/home/|/Users/)([^\\/\s\"'<>:*?|`)\],;、。（）「」.][^\\/\s\"'<>:*?|`)\],;、。（）「」]*)")
HOME_OK = {"user", "users", "username", "username1", "you", "yourname", "your-name", "your_name", "name", "名前", "ユーザー名", "xxx", "xxxx", "foo", "public", "runner", "app", "ubuntu", "admin", "shared", "default", "me", "...", "…", "vagrant", "node", "{user}", "$user", "%username%"}
MAIL = re.compile(r"(?<![\w.+/-])[A-Za-z0-9][\w.+-]*@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?![\w@])")
MAIL_OK = re.compile(r"(?i)@(?:[\w-]+\.)*(?:example(?:\.(?:com|net|org|jp|co\.jp))?|test|invalid|localhost|users\.noreply\.github\.com|noreply\.\w+\.com)$|^(?:noreply|no-reply|git)@|\.(?:png|jpe?g|svg|gif|webp|js|css)$")
TEL = re.compile(r"(?<![\d.-])0\d{1,4}-\d{1,4}-\d{3,4}(?![\d-])")
TEL_OK = re.compile(r"0000|1234|5678|^0(?:120|570)-000")
CONFLICT = re.compile(r"^(?:<{7} |>{7} )", re.M)


def norm(s):
    """全角・半角、大文字・小文字、空白の違いを無視して比べるための形"""
    return re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", s)).casefold()


def hide(s):
    return "%s（%d 文字）" % (s[:4] + "…" if len(s) > 12 else "…", len(s))


def git(root, *args):
    try:
        p = subprocess.Popen(["git", "-c", "core.quotepath=false", "-C", str(root)] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, _ = p.communicate()
        return out if p.returncode == 0 else None
    except OSError:
        return None


def load_words(extra):
    words = []
    for f in [WORDS] + [Path(x) for x in extra]:
        if f.is_file():
            for l in f.read_text(encoding="utf-8-sig").splitlines():
                l = l.strip()
                if l and not l.startswith("#"):
                    words.append(l)
        elif f is not WORDS:
            raise SystemExit("ossready: 言葉のファイルがありません: %s" % f)
    out = {}
    for w in words:
        if len(norm(w)) >= 2:           # 1文字だと何にでも当たる
            out.setdefault(norm(w), w)
    return out


class Checker(object):
    def __init__(self, root, words, conf):
        self.root, self.words, self.conf, self.items = Path(root).resolve(), words, conf, []
        self.allow = {norm(a) for a in conf.get("allow", [])}

    def add(self, level, kind, text, path="", line=0, fix=""):
        self.items.append({"level": level, "kind": kind, "text": text, "path": path, "line": line, "fix": fix})

    def ignored(self, rel):
        return any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(rel, g.rstrip("/") + "/*") for g in self.conf.get("ignore", []))

    def files(self):
        """公開される範囲のファイル。Git なら、管理中のもの＋まだ追加していないもの（.gitignore 済みは除く）"""
        out = git(self.root, "ls-files", "-z", "-c", "-o", "--exclude-standard", "--deduplicate") or git(self.root, "ls-files", "-z", "-c", "-o", "--exclude-standard")
        if out is not None:
            rels = sorted({x.decode("utf-8", "replace") for x in out.split(b"\0") if x})
            return [r for r in rels if (self.root / r).is_file() and not self.ignored(r)], True
        rels = []
        for d, ds, fs in os.walk(str(self.root)):
            for x in list(ds):
                if x in SKIP_DIRS:
                    ds.remove(x)
                    if x in DIRS:
                        rel = os.path.relpath(os.path.join(d, x), str(self.root)).replace(os.sep, "/")
                        self.add(WARN, "不要なファイル", "%s（%s）" % (rel + "/", DIRS[x]), rel, fix="公開するものから外す")
            rels += [os.path.relpath(os.path.join(d, f), str(self.root)).replace(os.sep, "/") for f in fs]
        return sorted(r for r in rels if not self.ignored(r)), False

    # ---------------------------------------------------------------- 名前
    def check_name(self, rel):
        parts, name = rel.split("/"), rel.rsplit("/", 1)[-1]
        for p in parts[:-1]:
            if p in DIRS:
                if not any(i["path"] == p for i in self.items):
                    self.add(NG if p == ".idea" else WARN, "不要なファイル", "%s/（%s）" % (p, DIRS[p]), p, fix=".gitignore に %s/ を書き、git rm -r --cached %s で外す" % (p, p))
                return
        if name.lower() not in SAFE_ENV:
            for level, pats, why in FILES:
                if any(fnmatch.fnmatch(name.lower(), x) for x in pats):
                    self.add(level, "ファイル", "%s（%s）" % (rel, why), rel, fix="必要なければ .gitignore に加え、git rm --cached で外す")
                    break
        self.check_words(rel, rel, 0, "ファイル名に")

    def check_words(self, text, rel, line, where=""):
        n = norm(text)
        for k, w in self.words.items():
            if k in n:
                self.add(NG, "登録した言葉", "%s「%s」がある" % (where, w), rel, line, "別の名前に置き換える")

    # ---------------------------------------------------------------- 中身
    def check_line(self, l, rel, no):
        if "ossready: ignore" in l or len(l) > 20000:
            return
        for name, pat in SECRETS:
            m = re.search(pat, l)
            if m:
                self.add(NG, "認証情報", "%s らしい文字列: %s" % (name, hide(m.group(0))), rel, no, "すぐに無効化して作り直し、環境変数などに移す")
                break
        else:
            m = ASSIGN.search(l)
            if m and not DUMMY.match(m.group(3)) and not re.search(r"(?i)(?:label|placeholder|name|type|id|for|field|class)$", m.group(1)):
                self.add(NG, "認証情報", "%s に値が直接書かれている: %s" % (m.group(1), hide(m.group(3))), rel, no, "環境変数や、公開しない設定ファイルに移す")
        for m in HOME.finditer(l):
            u = m.group(1)
            if u.lower() not in HOME_OK and not re.match(r"[<\[{$%*]", u) and norm(u) not in self.allow:
                self.add(WARN, "個人のパス", m.group(0), rel, no, "自分のパソコンの場所が入っています。相対パスや例の名前にする")
        for m in MAIL.finditer(l):
            if not MAIL_OK.search(m.group(0)) and norm(m.group(0)) not in self.allow:
                self.add(WARN, "メールアドレス", m.group(0), rel, no, "公開してよければ %s の allow に加える。例なら example.com にする" % CONFIG)
        for m in TEL.finditer(l):
            if 10 <= len(re.sub(r"\D", "", m.group(0))) <= 11 and not TEL_OK.search(m.group(0)) and norm(m.group(0)) not in self.allow:
                self.add(WARN, "電話番号", m.group(0), rel, no, "公開してよければ allow に加える。例なら 03-0000-0000 のようにする")

    def check_file(self, rel):
        p = self.root / rel
        try:
            n = p.stat().st_size
            if n > MAX_READ:
                self.add(WARN, "大きなファイル", "%s（%.1f MB）" % (rel, n / 1048576.0), rel, fix="リポジトリに必要か確認する。配布物なら Releases に置く")
                return
            raw = p.read_bytes()
        except OSError:
            return
        if raw[:4] == b"PK\x03\x04":            # docx・xlsx・zip の中の文字も、登録した言葉だけは調べる
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    total = 0
                    for i in z.infolist():
                        total += i.file_size
                        if total > MAX_READ * 4:
                            break
                        self.check_words(re.sub(r"<[^>]+>", "", z.read(i).decode("utf-8", "ignore")) if i.filename.endswith((".xml", ".txt", ".csv", ".md", ".html")) else i.filename, rel, 0, "中身に")
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError):
                pass
            return
        if b"\0" in raw[:8000]:
            return
        for enc in ("utf-8-sig", "cp932", "euc_jp"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                text = ""
        if CONFLICT.search(text):
            self.add(NG, "書きかけ", "マージの競合の印（<<<<<<<）が残っている", rel, text[:CONFLICT.search(text).start()].count("\n") + 1, "競合を解消する")
        whole = self.words and any(k in norm(text) for k in self.words)
        hit = len(self.items)
        for no, l in enumerate(text.splitlines(), 1):
            self.check_line(l, rel, no)
            if whole and "ossready: ignore" not in l:
                self.check_words(l, rel, no)
        if whole and "ossready: ignore" not in text and not any(i["kind"] == "登録した言葉" for i in self.items[hit:]):
            self.check_words(text, rel, 0, "行をまたいで")

    # ---------------------------------------------------------------- 書類
    def check_docs(self, files):
        top = {f.lower(): f for f in files if "/" not in f}
        if not any(re.match(r"(licen[sc]e|copying)(\.|$)", f) for f in top):
            self.add(NG, "書類", "LICENSE がない", fix="ライセンスがないと、ほかの人は使ってよいか判断できません")
        if ".gitignore" not in top:
            self.add(WARN, "書類", ".gitignore がない", fix="__pycache__/ や .env、.idea/ を書いておく")
        name = next((top[f] for f in top if re.match(r"readme(\.|$)", f)), None)
        if not name:
            self.add(NG, "書類", "README がない", fix="何をするものか、使い方、動く環境を書く")
        else:
            text = (self.root / name).read_text(encoding="utf-8", errors="replace")
            for word, pat in (("使い方", r"使い方|使用方法|クイックスタート|実行|usage|quick ?start|getting started"), ("ライセンス", r"ライセンス|licen[sc]e")):
                if not re.search(r"(?im)^#+.*(?:%s)" % pat, text):
                    self.add(WARN, "書類", "%s に「%s」の見出しがない" % (name, word), name)
        for f in files:
            if f.lower().endswith((".md", ".markdown")):
                self.check_links(f)
        self.check_version(files)

    def links(self, f):
        text = (self.root / f).read_text(encoding="utf-8", errors="replace")
        blank = lambda m: re.sub(r"[^\n]", " ", m.group(0))           # コード例の中は対象外。行番号は保つ
        text = re.sub(r"(?m)^ {0,3}(```|~~~)[\s\S]*?^ {0,3}\1", blank, text)
        text = re.sub(r"`[^`\n]*`", blank, text)
        for m in re.finditer(r"\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^)]*)?\)|(?:src|href)=[\"']([^\"']+)", text):
            yield m.group(1) or m.group(2), text[:m.start()].count("\n") + 1

    def check_links(self, f):
        from urllib.parse import unquote
        for url, no in self.links(f):
            if re.match(r"(?i)[a-z][a-z0-9+.-]*:|//|#", url):
                continue
            t = unquote(url.split("#")[0].split("?")[0])
            p = (self.root / t.lstrip("/")) if t.startswith("/") else (self.root / f).parent / t
            if t and not p.exists():
                self.add(NG, "リンク切れ", url, f, no, "ファイルの場所と、大文字・小文字を確認する")

    def check_web_links(self, files):
        import urllib.error
        import urllib.request
        urls = {}
        for f in files:
            if f.lower().endswith((".md", ".markdown")):
                for u, no in self.links(f):
                    if re.match(r"https?://", u):
                        urls.setdefault(u.split("#")[0], (f, no))
        for u, (f, no) in sorted(urls.items()):
            try:
                urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (ossready)"}), timeout=15).close()
            except urllib.error.HTTPError as e:
                if e.code in (404, 410):
                    self.add(NG, "リンク切れ", "%s（%d）" % (u, e.code), f, no)
                elif e.code >= 500:
                    self.add(WARN, "リンク", "%s が %d を返す" % (u, e.code), f, no)
            except (OSError, ValueError) as e:
                self.add(WARN, "リンク", "%s に接続できない（%s）" % (u, getattr(e, "reason", e)), f, no)

    def check_version(self, files):
        found = {}
        for f in files:
            if f.count("/") > 2 or not f.endswith((".py", ".toml", ".json", ".cfg")):
                continue
            base = f.rsplit("/", 1)[-1]
            pat = {"pyproject.toml": r'(?m)^version\s*=\s*["\']([^"\']+)', "package.json": r'"version"\s*:\s*"([^"]+)', "setup.cfg": r"(?m)^version\s*=\s*([\w.]+)", "setup.py": r"\bversion\s*=\s*[\"']([^\"']+)"}.get(base)
            if not pat and f.endswith(".py"):
                pat = r"(?m)^__version__\s*=\s*[\"']([^\"']+)"
            if pat and f.count("/") <= (2 if f.endswith(".py") and base != "setup.py" else 0):
                m = re.search(pat, (self.root / f).read_text(encoding="utf-8", errors="replace"))
                if m:
                    found[f] = m.group(1)
        if len(set(found.values())) > 1:
            self.add(NG, "書類", "バージョンの表記がそろっていない: " + "、".join("%s=%s" % x for x in sorted(found.items())))

    # ---------------------------------------------------------------- 履歴
    def check_history(self):
        out = git(self.root, "log", "--all", "-p", "-U0", "--no-color", "--no-ext-diff", "--format=%x01%h %ad", "--date=short")
        if out is None:
            self.add(WARN, "履歴", "Git の履歴を読めない")
            return
        commit, f, seen = "", "", set()
        for l in out.decode("utf-8", "replace").splitlines():
            if l.startswith("\x01"):
                commit = l[1:]
            elif l.startswith("+++ ") or l.startswith("--- "):
                f = l[6:] if l[4:6] in ("a/", "b/") else f
            elif l.startswith("+"):
                n, got = norm(l[1:]), []
                got += [("登録した言葉「%s」" % w, w) for k, w in self.words.items() if k in n]
                got += [("%s らしい文字列 %s" % (name, hide(m.group(0))), m.group(0)) for name, m in ((x, re.search(p, l)) for x, p in SECRETS) if m]
                for text, key in got:
                    if (key, f) not in seen and "ossready: ignore" not in l and not self.ignored(f):
                        seen.add((key, f))
                        self.add(NG, "過去のコミット", "%s（%s）" % (text, commit), f, fix="今のファイルから消しても履歴に残ります。履歴を書き換えるか、新しいリポジトリで公開する")
        for m in sorted(set((git(self.root, "log", "--all", "--format=%an <%ae>") or b"").decode("utf-8", "replace").splitlines())):
            if not MAIL_OK.search(m.rstrip(">")):
                self.add(INFO, "コミットの作者", m, fix="公開されます。隠すなら GitHub の noreply アドレスを使う")

    def run(self, history=False, web=False):
        files, is_git = self.files()
        for f in files:
            self.check_name(f)
            self.check_file(f)
        self.check_docs(files)
        if web:
            self.check_web_links(files)
        if history:
            self.check_history()
        for x in self.root.iterdir():
            if x.is_file() and WORDS.is_file() and x.resolve() == WORDS.resolve():
                self.add(NG, "登録した言葉", "言葉のファイルがリポジトリの中にある", x.name)
        self.items.sort(key=lambda i: (NG, WARN, INFO).index(i["level"]))
        return len(files), is_git


def install_hook(root):
    out = git(root, "rev-parse", "--git-path", "hooks")
    if out is None:
        raise SystemExit("ossready: Git のリポジトリではありません")
    p = Path(root) / out.decode().strip() / "pre-push"
    if p.exists():
        raise SystemExit("ossready: すでに pre-push があります。手で書き足してください: %s" % p)
    if not p.parent.is_dir():
        p.parent.mkdir(parents=True)
    q = lambda s: "'" + str(s).replace("\\", "/").replace("'", "'\\''") + "'"
    p.write_bytes(("#!/bin/sh\n# ossready: 公開前の確認。飛ばすときは git push --no-verify\nexec %s %s \"$(git rev-parse --show-toplevel)\"\n" % (q(sys.executable), q(Path(__file__).resolve()))).encode("utf-8"))
    os.chmod(str(p), 0o755)
    print("[ OK ] git push の前に自動で調べます: %s" % p)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ossready", description="公開前の「うっかり」を見つけます")
    ap.add_argument("dir", nargs="?", default=".", help="調べるフォルダ（既定: 今のフォルダ）")
    ap.add_argument("--add-word", action="append", metavar="言葉", help="出てはいけない言葉（顧客名など）を登録する")
    ap.add_argument("--list-words", action="store_true", help="登録した言葉を表示する")
    ap.add_argument("--words", action="append", default=[], metavar="FILE", help="追加で使う言葉のファイル（1行に1つ）")
    ap.add_argument("--history", action="store_true", help="過去のコミットの中も調べる")
    ap.add_argument("--links", action="store_true", help="Markdown の外部リンクに接続して確かめる")
    ap.add_argument("--strict", action="store_true", help="注意だけでも失敗（終了コード 1）にする")
    ap.add_argument("--install-hook", action="store_true", help="git push の直前に自動で調べる設定を入れる")
    ap.add_argument("--json", action="store_true", help="結果を JSON で出す")
    ap.add_argument("--max", type=int, default=5, metavar="N", help="同じ種類・同じファイルの表示を N 件までにする（既定 5、0 で全部）")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--version", action="version", version="ossready " + __version__)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if a.add_word:
        if not WORDS.parent.is_dir():
            WORDS.parent.mkdir(parents=True)
        old = load_words([])
        new = [w.strip() for w in a.add_word if len(norm(w)) >= 2 and norm(w) not in old]
        with open(str(WORDS), "a", encoding="utf-8") as f:
            f.write("".join(w + "\n" for w in new))
        os.chmod(str(WORDS), 0o600)
        print("[ OK ] %d 個登録しました（合計 %d 個）: %s" % (len(new), len(load_words([])), WORDS))
        return 0
    if a.list_words:
        print("\n".join(load_words(a.words).values()) or "登録した言葉はありません")
        return 0
    if not os.path.isdir(a.dir):
        print("ossready: フォルダがありません: " + a.dir, file=sys.stderr)
        return 2
    if a.install_hook:
        install_hook(a.dir)
        return 0
    conf = {}
    cf = Path(a.dir) / CONFIG
    if cf.is_file():
        try:
            conf = json.loads(cf.read_text(encoding="utf-8"))
            if not isinstance(conf, dict):
                raise ValueError("一番外側は { } にしてください")
        except ValueError as e:
            print("ossready: %s を読めません: %s" % (CONFIG, e), file=sys.stderr)
            return 2
    words = load_words(a.words)
    c = Checker(a.dir, words, conf)
    n, is_git = c.run(a.history, a.links)
    ng, wn = [sum(i["level"] == k for i in c.items) for k in (NG, WARN)]
    code = 1 if ng or (a.strict and wn) else 0
    if a.json:
        print(json.dumps({"ok": not code, "files": n, "items": c.items}, ensure_ascii=False, indent=2))
        return code
    if os.name == "nt":
        os.system("")
    color = (sys.stdout.isatty() and not a.no_color and not os.environ.get("NO_COLOR")) or bool(os.environ.get("FORCE_COLOR"))
    paint = lambda s, k: "\033[%sm%s\033[0m" % (k, s) if color else s
    print("%s  %s（%d ファイル%s）\n" % (paint("ossready", "1"), c.root.name, n, "" if is_git else "、Git 管理外"))
    count, tips = {}, set()
    for i in c.items:
        key = (i["kind"], i["path"])
        count[key] = count.get(key, 0) + 1
        if a.max and count[key] > a.max:
            continue
        mark, col = MARK[i["level"]]
        where = ("  " + i["path"] + (":%d" % i["line"] if i["line"] else "")) if i["path"] and i["path"] not in i["text"] else ""
        print("%s %s: %s%s" % (paint(mark, col), i["kind"], i["text"], paint(where, "2")))
        if i["fix"] and i["fix"] not in tips:
            tips.add(i["fix"])
            print("        → " + i["fix"])
    for (kind, path), k in count.items():
        if a.max and k > a.max:
            print("        ほか %d 件（%s、%s）" % (k - a.max, kind, path))
    if not words:
        print("%s 出てはいけない言葉が登録されていません。--add-word で顧客名などを登録できます" % paint("[情報]", "36"))
    print("")
    print(paint("公開前に直すところが %d 件、確認したいところが %d 件あります。" % (ng, wn), "31") if ng else paint("確認したいところが %d 件あります。" % wn, "33") if wn else paint("問題は見つかりませんでした。", "32"))
    if is_git and not a.history:
        print("過去のコミットは調べていません。調べるには --history を付けてください。")
    return code


if __name__ == "__main__":
    sys.exit(main())
