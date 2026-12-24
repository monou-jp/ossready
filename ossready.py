#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ossready - 公開前の「うっかり」を見つけるツール

使い方:
    python3 ossready.py                      今のフォルダを調べる
    python3 ossready.py path/to/repo         場所を指定して調べる
    python3 ossready.py --add-word 顧客名     出てはいけない言葉を登録する（リポジトリの外に保存）
    python3 ossready.py --history            過去のコミットの中も調べる
    python3 ossready.py --init               .ossready.json と .gitignore のひな形を用意する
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

__version__ = "1.1.0"
WORDS = Path(os.path.expanduser("~")) / ".ossready" / "words.txt"
WORDS_ENV = "OSSREADY_WORDS"        # CI 向け。1行に1つ（GitHub の Secrets などから渡す）
CONFIG = ".ossready.json"
MAX_READ = 5 * 1024 * 1024
LONG_LINE = 20000
NG, WARN, INFO = "ng", "warn", "info"
MARK = {NG: ("[ NG ]", "31"), WARN: ("[注意]", "33"), INFO: ("[情報]", "36")}
SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "__pycache__", ".tox", ".mypy_cache", ".pytest_cache"}
# 調べる対象のリポジトリにある設定で、外部のコマンドが動かないようにする
GIT = ["git", "-c", "core.quotepath=false", "-c", "core.fsmonitor=false", "-c", "diff.external=", "-c", "core.pager=cat"]

# (種類, 名前のパターン, 説明)
FILES = [
    (NG, (".env", ".env.*", "*.env"), "環境設定ファイル（パスワードなどが入りやすい）"),
    (NG, ("*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "*.kdbx", "*.ovpn", "id_rsa", "id_dsa", "id_ed25519", "id_ecdsa", "*.ppk",
          ".htpasswd", "credentials.json", "*service-account*.json", ".pypirc", ".netrc", ".git-credentials", "*.tfstate", "*.tfstate.backup"), "鍵・認証情報のファイル"),
    (NG, ("*.har",), "通信の記録（Cookie やトークンが入る）"),
    (NG, ("*.db", "*.sqlite", "*.sqlite3", "*.db-wal", "*.db-shm", "*.db-journal", "*.sqlite-journal", "*.mdb", "*.accdb", "*.dump"), "データベース"),
    (NG, ("*.bak", "*.orig", "*~", "*.swp", "*.old"), "控え・一時ファイル"),
    (WARN, ("*.log",), "ログファイル"),
    (WARN, ("*.sql",), "SQL（データの書き出しかもしれない）"),
    (WARN, ("*.xlsx", "*.xls", "*.csv", "*.tsv", "*.docx", "*.doc", "*.pptx", "*.pdf"), "実データや社内文書かもしれないファイル"),
    (WARN, ("*.zip", "*.7z", "*.rar", "*.tar", "*.tar.gz", "*.tgz"), "圧縮ファイル（中身を確認）"),
    (WARN, (".npmrc",), "npm の設定（トークンが入ることがある）"),
    (WARN, (".DS_Store", "Thumbs.db", "desktop.ini", "*.pyc"), "OS や Python が作る不要なファイル"),
]
DIRS = {".idea": "エディタの個人設定", ".vscode": "エディタの個人設定", "__pycache__": "Python が作る不要なファイル", "node_modules": "インストールで作られるフォルダ", "venv": "仮想環境", ".venv": "仮想環境"}
SAFE_ENV = (".env.example", ".env.sample", ".env.template", ".env.dist", "example.env", "sample.env")
CONF_EXT = (".yml", ".yaml", ".ini", ".cfg", ".conf", ".properties", ".env")

SECRETS = [
    ("秘密鍵", r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
    ("AWS のアクセスキー", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub のトークン", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("GitLab のトークン", r"\bglpat-[0-9A-Za-z_-]{20,}"),
    ("Google の API キー", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("Google の OAuth シークレット", r"\bGOCSPX-[0-9A-Za-z_-]{28}"),
    ("Slack のトークン", r"\bxox[abprs]-[0-9A-Za-z-]{10,}"),
    ("Slack の Webhook", r"https://hooks\.slack\.com/services/T[0-9A-Z]+/B[0-9A-Z]+/[0-9A-Za-z]+"),
    ("Discord の Webhook", r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]{20,}"),
    ("Stripe の本番キー", r"\b[sr]k_live_[0-9A-Za-z]{16,}"),
    ("SendGrid の API キー", r"\bSG\.[\w-]{22}\.[\w-]{43}\b"),
    ("npm のトークン", r"\bnpm_[A-Za-z0-9]{36}\b"),
    ("PyPI のトークン", r"\bpypi-AgEIcHlwaS5vcmc[0-9A-Za-z_-]{50,}"),
    ("Hugging Face のトークン", r"\bhf_[A-Za-z0-9]{34,}\b"),
    ("Azure の接続文字列", r"AccountKey=[A-Za-z0-9+/]{80,}={0,2}"),
    ("API キー", r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{24,}"),
    ("接続情報に書かれたパスワード", r"\b(?:mysql|postgres(?:ql)?|mongodb(?:\+srv)?|redis|amqp|ftp|smtp|https?)(?:\+\w+)?://[^\s:/@'\"{}$<>]+:(?!\*|x{3}|pass(?:word)?@|[{$<%])[^\s:/@'\"{}$<>]{3,}@"),
]
SECRETS = [(n, re.compile(p)) for n, p in SECRETS]
_KEY = r"[\w.-]*(?:passw(?:or)?d|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)[\w.-]*"
ASSIGN = re.compile(r"""(?i)\b(%s)["']?\s*[:=]\s*(["'])([^"'\s]{6,})\2""" % _KEY)
ASSIGN_BARE = re.compile(r"""(?i)^\s*(?:export\s+)?(%s)\s*[:=]\s*([^\s"'#;]{6,})\s*$""" % _KEY)       # 設定ファイルの、引用符のない値
KEY_OK = re.compile(r"(?i)(?:label|placeholder|name|type|id|for|field|class|algorithm|algo|length|len|policy|file|path|env|var|hint|prompt|regex|pattern|rule|min|max|ttl|timeout|expires?|header|url)$")
DUMMY = re.compile(r"(?i)^(?:x+|\*+|\.+|password|passw0rd|pass(?:word)?\d*|changeme|change[-_]me.*|your.*|example.*|dummy.*|test.*|sample.*|secret|todo.*|none|null|postgres|mysql|root|admin.*|1234.*|<.*>|\$\{?.*|\{.*\}|%.*%|.*(?:ここ|パスワード|入力|変更).*)$")
HOME = re.compile(r"(?i)(?:(?<![\w])[a-z]:[\\/]+users[\\/]+|(?:(?<=file://)|(?<![\w.~:/-]))/(?:home|Users)/)([^\\/\s\"'<>:*?|`)\],;、。（）「」.][^\\/\s\"'<>:*?|`)\],;、。（）「」]*)")
HOME_OK = {"user", "users", "username", "username1", "you", "yourname", "your-name", "your_name", "name", "名前", "ユーザー名", "xxx", "xxxx", "foo", "public", "runner", "app", "ubuntu", "admin", "shared", "default", "me", "...", "…", "vagrant", "node", "{user}", "$user", "%username%"}
MAIL = re.compile(r"(?<![\w.+/-])[A-Za-z0-9][\w.+-]*@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?![\w@])")
MAIL_OK = re.compile(r"(?i)@(?:[\w-]+\.)*(?:example(?:\.(?:com|net|org|jp|co\.jp))?|test|invalid|localhost|users\.noreply\.github\.com|noreply\.\w+\.com)$|^(?:noreply|no-reply|git)@|\.(?:png|jpe?g|svg|gif|webp|js|css)$")
TEL = re.compile(r"(?<![\d.-])0\d{1,4}-\d{1,4}-\d{3,4}(?![\d-])")
TEL_OK = re.compile(r"0000|1234|5678|^0(?:120|570)-000")
CONFLICT = re.compile(r"^(?:<{7} |>{7} )", re.M)
CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\x9b]")
GITIGNORE = ["# ossready が勧める除外", ".env", ".env.*", "!.env.example", "*.pem", "*.key", "*.db", "*.sqlite3", "*.log", "*.bak",
             "__pycache__/", "*.pyc", "venv/", ".venv/", "node_modules/", ".idea/", ".vscode/", ".DS_Store", "Thumbs.db"]


def norm(s):
    """全角・半角、大文字・小文字、空白の違いを無視して比べるための形"""
    return re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", s)).casefold()


def hide(s):
    return "%s（%d 文字）" % (s[:4] + "…" if len(s) > 12 else "…", len(s))


def clean(s):
    """調べた先のファイル名や中身に入っている制御文字で、画面が書き換えられないようにする"""
    return CTRL.sub(lambda m: "\\x%02x" % ord(m.group(0)), str(s))


def git(root, *args):
    try:
        p = subprocess.Popen(GIT + ["-C", str(root)] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, _ = p.communicate()
        return out if p.returncode == 0 else None
    except OSError:
        return None


def git_lines(root, *args):
    """大きな履歴でもメモリに載せきらないよう、1行ずつ読む"""
    try:
        p = subprocess.Popen(GIT + ["-C", str(root)] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return
    try:
        for l in p.stdout:
            yield l.decode("utf-8", "replace").rstrip("\r\n")
    finally:
        p.stdout.close()
        p.wait()


def read_words(f):
    return [l.strip() for l in f.read_text(encoding="utf-8-sig").splitlines() if l.strip() and not l.strip().startswith("#")]


def load_words(extra, env=True):
    words = read_words(WORDS) if WORDS.is_file() else []
    for x in extra:
        if not Path(x).is_file():
            raise ValueError("言葉のファイルがありません: %s" % x)
        words += read_words(Path(x))
    if env:
        words += [l.strip() for l in os.environ.get(WORDS_ENV, "").splitlines() if l.strip() and not l.strip().startswith("#")]
    out = {}
    for w in words:
        if len(norm(w)) >= 2:           # 1文字だと何にでも当たる
            out.setdefault(norm(w), w)
    return out


def load_config(root):
    cf = Path(root) / CONFIG
    if not cf.is_file():
        return {}
    conf = json.loads(cf.read_text(encoding="utf-8-sig"))
    if not isinstance(conf, dict):
        raise ValueError("一番外側は { } にしてください")
    for k in ("allow", "ignore"):
        v = conf.get(k, [])
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise ValueError("%s は文字列の配列にしてください（例: [\"a\", \"b\"]）" % k)
    return conf


class Checker(object):
    def __init__(self, root, words, conf):
        self.root, self.words, self.conf, self.items = Path(root).resolve(), words, conf, []
        self.allow = {norm(a) for a in conf.get("allow", [])}
        self.seen_dirs = set()

    def add(self, level, kind, text, path="", line=0, fix=""):
        self.items.append({"level": level, "kind": kind, "text": clean(text), "path": clean(path), "line": line, "fix": fix})

    def ignored(self, rel):
        return any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(rel, g.rstrip("/") + "/*") for g in self.conf.get("ignore", []))

    def files(self):
        """公開される範囲のファイル。Git なら、管理中のもの＋まだ追加していないもの（.gitignore 済みは除く）"""
        out = None
        if git(self.root, "rev-parse", "--is-inside-work-tree") is not None:
            out = git(self.root, "ls-files", "-z", "-c", "-o", "--exclude-standard", "--deduplicate") or git(self.root, "ls-files", "-z", "-c", "-o", "--exclude-standard")
        if out is not None:
            rels = sorted({x.decode("utf-8", "replace") for x in out.split(b"\0") if x})
            return [r for r in rels if ((self.root / r).is_file() or (self.root / r).is_symlink()) and not self.ignored(r)], True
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
        for i, p in enumerate(parts[:-1]):
            d = "/".join(parts[:i + 1])
            if d in self.seen_dirs:
                if p in DIRS:
                    return
                continue
            self.seen_dirs.add(d)
            self.check_words(p, d, 0, "フォルダ名に")
            if p in DIRS:
                self.add(NG if p == ".idea" else WARN, "不要なファイル", "%s/（%s）" % (d, DIRS[p]), d, fix=".gitignore に %s/ を書き、git rm -r --cached %s で外す" % (p, d))
                return
        if name.lower() not in SAFE_ENV:
            for level, pats, why in FILES:
                if any(fnmatch.fnmatch(name.lower(), x) for x in pats):
                    self.add(level, "ファイル", "%s（%s）" % (rel, why), rel, fix="必要なければ .gitignore に加え、git rm --cached で外す")
                    break
        self.check_words(name, rel, 0, "ファイル名に")

    def check_words(self, text, rel, line, where=""):
        n = norm(text)
        for k, w in self.words.items():
            if k in n:
                self.add(NG, "登録した言葉", "%s「%s」がある" % (where, w), rel, line, "別の名前に置き換える")

    # ---------------------------------------------------------------- 中身
    def secret(self, l, bare=False):
        """認証情報らしいものを1つ返す: (説明, 隠した値)"""
        for name, pat in SECRETS:
            m = pat.search(l)
            if m:
                return "%s らしい文字列: %s" % (name, hide(m.group(0))), "すぐに無効化して作り直し、環境変数などに移す"
        if len(l) > LONG_LINE:
            return None
        for rx, g in ((ASSIGN, 3), (ASSIGN_BARE, 2)) if bare else ((ASSIGN, 3),):
            m = rx.search(l)
            if m and not DUMMY.match(m.group(g)) and not KEY_OK.search(m.group(1)):
                return "%s に値が直接書かれている: %s" % (m.group(1), hide(m.group(g))), "環境変数や、公開しない設定ファイルに移す"
        return None

    def check_line(self, l, rel, no, bare=False):
        if "ossready: ignore" in l:
            return
        s = self.secret(l, bare)
        if s:
            self.add(NG, "認証情報", s[0], rel, no, s[1])
        if len(l) > LONG_LINE:        # 圧縮された JS などは、認証情報だけ調べる
            return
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

    def check_link(self, rel):
        """シンボリックリンクは中身を読まない。リポジトリの外を指していれば知らせる"""
        p = self.root / rel
        try:
            t = Path(os.path.realpath(str(p)))
        except OSError:
            return
        if t != self.root and self.root not in t.parents:
            self.add(WARN, "リンク", "%s がリポジトリの外を指している" % rel, rel, fix="公開先では開けません。実際のファイルを置くか、リンクを外す")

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
            self.check_zip(raw, rel)
            return
        if b"\0" in raw[:8000]:
            return
        for enc in ("utf-8-sig", "cp932", "euc_jp"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                text = ""
        m = CONFLICT.search(text)
        if m:
            self.add(NG, "書きかけ", "マージの競合の印（<<<<<<<）が残っている", rel, text[:m.start()].count("\n") + 1, "競合を解消する")
        bare = rel.lower().endswith(CONF_EXT) or rel.rsplit("/", 1)[-1].lower().startswith(".env")
        whole = self.words and any(k in norm(text) for k in self.words)
        hit = len(self.items)
        for no, l in enumerate(text.splitlines(), 1):
            self.check_line(l, rel, no, bare)
            if whole and "ossready: ignore" not in l:
                self.check_words(l, rel, no)
        if whole and "ossready: ignore" not in text and not any(i["kind"] == "登録した言葉" for i in self.items[hit:]):
            self.check_words(text, rel, 0, "行をまたいで")

    def check_zip(self, raw, rel):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                total = 0
                for i in z.infolist():
                    total += i.file_size
                    if total > MAX_READ * 4:            # 展開すると巨大になるものは途中でやめる
                        self.add(WARN, "大きなファイル", "%s は展開すると大きいため、途中までしか調べていない" % rel, rel)
                        break
                    if i.filename.lower().endswith((".xml", ".txt", ".csv", ".md", ".html", ".json", ".rels")):
                        self.check_words(re.sub(r"<[^>]+>", "", z.read(i).decode("utf-8", "ignore")), rel, 0, "中身に")
                    else:
                        self.check_words(i.filename, rel, 0, "中のファイル名に")
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, ValueError):
            pass

    # ---------------------------------------------------------------- 書類
    def check_docs(self, files):
        top = {f.lower(): f for f in files if "/" not in f}
        if not any(re.match(r"(?:un)?(?:licen[sc]e|copying)(?:[._-]|$)", f) for f in top):
            self.add(NG, "書類", "LICENSE がない", fix="ライセンスがないと、ほかの人は使ってよいか判断できません")
        if ".gitignore" not in top:
            self.add(WARN, "書類", ".gitignore がない", fix="__pycache__/ や .env、.idea/ を書いておく（--init でひな形を作れます）")
        lower = {f.lower(): f for f in files}
        name = next((top[f] for f in sorted(top) if re.match(r"readme(\.|$)", f)), None) \
            or next((lower[f] for f in sorted(lower) if re.match(r"(?:\.github|docs)/readme(\.|$)", f)), None)
        if not name:
            self.add(NG, "書類", "README がない", fix="何をするものか、使い方、動く環境を書く")
        else:
            text = (self.root / name).read_text(encoding="utf-8", errors="replace")
            for word, pat in (("使い方", r"使い方|使用方法|クイックスタート|実行|インストール|usage|quick ?start|getting started|install"), ("ライセンス", r"ライセンス|licen[sc]e")):
                if not re.search(r"(?im)^#+.*(?:%s)" % pat, text):
                    self.add(WARN, "書類", "%s に「%s」の見出しがない" % (name, word), name)
        for f in files:
            if f.lower().endswith((".md", ".markdown")):
                self.check_links(f)
        self.check_version(files)

    def links(self, f):
        try:
            text = (self.root / f).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        blank = lambda m: re.sub(r"[^\n]", " ", m.group(0))           # コード例の中は対象外。行番号は保つ
        text = re.sub(r"(?m)^ {0,3}(```|~~~)[\s\S]*?^ {0,3}\1", blank, text)
        text = re.sub(r"`[^`\n]*`", blank, text)
        for m in re.finditer(r"(?m)\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^)]*)?\)|(?:src|href)=[\"']([^\"']+)|^ {0,3}\[[^\]\n]+\]:\s*<?([^\s>]+)", text):
            yield m.group(1) or m.group(2) or m.group(3), text[:m.start()].count("\n") + 1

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
        from concurrent.futures import ThreadPoolExecutor
        urls = {}
        for f in files:
            if f.lower().endswith((".md", ".markdown")):
                for u, no in self.links(f):
                    if re.match(r"https?://", u):
                        urls.setdefault(u.split("#")[0], (f, no))

        def visit(u):
            try:
                urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (ossready)"}), timeout=15).close()
            except urllib.error.HTTPError as e:
                return e.code, None
            except (OSError, ValueError) as e:
                return None, getattr(e, "reason", e)
            return 200, None

        with ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(visit, sorted(urls)))
        for u, (code, err) in zip(sorted(urls), results):
            f, no = urls[u]
            if code in (404, 410):
                self.add(NG, "リンク切れ", "%s（%d）" % (u, code), f, no)
            elif code and code >= 500:
                self.add(WARN, "リンク", "%s が %d を返す" % (u, code), f, no)
            elif err is not None:
                self.add(WARN, "リンク", "%s に接続できない（%s）" % (u, err), f, no)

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
    def check_history(self, now):
        if git(self.root, "rev-parse", "--verify", "-q", "HEAD") is None:
            self.add(WARN, "履歴", "Git の履歴を読めない（コミットがないか、Git のリポジトリではない）")
            return
        seen = set()

        def hit(text, key, f, commit, fix, kind="過去のコミット"):
            if (key, f) not in seen and not self.ignored(f):
                seen.add((key, f))
                self.add(NG, kind, "%s（%s）" % (text, commit), f, fix=fix)

        gone = "今のファイルから消しても履歴に残ります。履歴を書き換えるか、新しいリポジトリで公開する"
        current = {}

        def still(f, line):
            """今のファイルにも同じ行があれば、今のファイルの結果として出ているので履歴では出さない"""
            if f not in current:
                try:
                    current[f] = set((self.root / f).read_text(encoding="utf-8", errors="replace").splitlines()) if f in now and not (self.root / f).is_symlink() else set()
                except OSError:
                    current[f] = set()
            return line in current[f]

        # 追加された行
        commit, f, now = "", "", set(now)
        for l in git_lines(self.root, "log", "--all", "-p", "-U0", "--no-color", "--no-ext-diff", "--no-textconv", "--format=%x01%h %ad", "--date=short"):
            if l.startswith("\x01"):
                commit = l[1:]
            elif l.startswith("+++ ") or l.startswith("--- "):
                f = l[6:] if l[4:6] in ("a/", "b/") else f
            elif l.startswith("+") and "ossready: ignore" not in l and not still(f, l[1:]):
                n = norm(l[1:])
                for k, w in self.words.items():
                    if k in n:
                        hit("登録した言葉「%s」" % w, w, f, commit, gone)
                s = self.secret(l[1:], f.lower().endswith(CONF_EXT))
                if s:
                    hit(s[0], s[0], f, commit, "すぐに無効化して作り直す。" + gone)
        # 追加されたファイル（いまは無いもの）
        commit = ""
        for l in git_lines(self.root, "log", "--all", "--diff-filter=A", "--name-only", "--no-renames", "--format=%x01%h %ad", "--date=short"):
            if l.startswith("\x01"):
                commit = l[1:]
            elif l and l not in now:
                name = l.rsplit("/", 1)[-1].lower()
                for k, w in self.words.items():
                    if k in norm(l):
                        hit("ファイル名に登録した言葉「%s」" % w, w, l, commit, gone)
                if name not in SAFE_ENV:
                    for level, pats, why in FILES:
                        if level == NG and any(fnmatch.fnmatch(name, x) for x in pats):
                            hit("%s が入っていた: %s" % (l, why), "file", l, commit, gone)
                            break
        # コミットのメッセージ、ブランチ・タグの名前
        commit = ""
        for l in git_lines(self.root, "log", "--all", "--format=%x01%h %ad%n%B", "--date=short"):
            if l.startswith("\x01"):
                commit = l[1:]
            elif l:
                for k, w in self.words.items():
                    if k in norm(l):
                        hit("メッセージに登録した言葉「%s」" % w, "msg " + w, "", commit, "git rebase などでメッセージを直すか、新しいリポジトリで公開する", "コミットのメッセージ")
        for l in git_lines(self.root, "for-each-ref", "--format=%(refname:short)"):
            for k, w in self.words.items():
                if k in norm(l):
                    hit("「%s」に登録した言葉「%s」" % (l, w), "ref " + l, "", "ブランチ・タグ", "名前を変えるか、公開しない", "ブランチ・タグ")
        people = set(git_lines(self.root, "log", "--all", "--format=%an <%ae>%n%cn <%ce>"))
        for m in sorted(x for x in people if x):
            if not MAIL_OK.search(m[m.rfind("<") + 1:].rstrip(">")):
                self.add(INFO, "コミットの作者", m, fix="公開されます。隠すなら GitHub の noreply アドレスを使う")

    def run(self, history=False, web=False):
        files, is_git = self.files()
        for f in files:
            self.check_name(f)
            if (self.root / f).is_symlink():
                self.check_link(f)
            else:
                self.check_file(f)
        self.check_docs(files)
        if web:
            self.check_web_links(files)
        if history:
            self.check_history(files)
        if WORDS.is_file():
            w = WORDS.resolve()
            if self.root == w.parent or self.root in w.parents:
                self.add(NG, "登録した言葉", "言葉のファイルがリポジトリの中にある", str(w.relative_to(self.root)).replace(os.sep, "/"), fix="ホームの .ossready/words.txt はリポジトリの外に置く")
        self.items.sort(key=lambda i: (NG, WARN, INFO).index(i["level"]))
        return len(files), is_git


def install_hook(root):
    out = git(root, "rev-parse", "--git-path", "hooks")
    if out is None:
        raise ValueError("Git のリポジトリではありません")
    p = Path(root) / out.decode().strip() / "pre-push"
    if p.exists():
        if b"ossready" in p.read_bytes():
            print("[ OK ] すでに入っています: %s" % p)
            return
        raise ValueError("すでに pre-push があります。次の1行を手で書き足してください: %s\n  %s %s \"$(git rev-parse --show-toplevel)\"" % (p, sys.executable, Path(__file__).resolve()))
    if not p.parent.is_dir():
        p.parent.mkdir(parents=True)
    q = lambda s: "'" + str(s).replace("\\", "/").replace("'", "'\\''") + "'"
    p.write_bytes(("#!/bin/sh\n# ossready: 公開前の確認。飛ばすときは git push --no-verify\nexec %s %s \"$(git rev-parse --show-toplevel)\"\n" % (q(sys.executable), q(Path(__file__).resolve()))).encode("utf-8"))
    os.chmod(str(p), 0o755)
    print("[ OK ] git push の前に自動で調べます: %s" % p)


def init(root):
    root = Path(root)
    cf = root / CONFIG
    if cf.exists():
        print("[ -- ] %s はすでにあります" % CONFIG)
    else:
        cf.write_text(json.dumps({"allow": [], "ignore": []}, indent=2) + "\n", encoding="utf-8")
        print("[ OK ] %s を作りました（allow: 公開してよいメールアドレスなど / ignore: 調べないファイル）" % CONFIG)
    gi = root / ".gitignore"
    old = gi.read_text(encoding="utf-8-sig", errors="replace") if gi.is_file() else ""
    have = {l.strip() for l in old.splitlines()}
    add = [l for l in GITIGNORE[1:] if l not in have]
    if add:
        with open(str(gi), "a", encoding="utf-8") as f:
            f.write(("" if not old or old.endswith("\n") else "\n") + ("\n" if old else "") + "\n".join([GITIGNORE[0]] + add) + "\n")
        print("[ OK ] .gitignore に %d 行加えました: %s" % (len(add), " ".join(add)))
    else:
        print("[ -- ] .gitignore はそろっています")


def edit_words(add, remove):
    if not WORDS.parent.is_dir():
        WORDS.parent.mkdir(parents=True)
        try:
            os.chmod(str(WORDS.parent), 0o700)
        except OSError:
            pass
    old = load_words([], env=False)
    msgs = []
    if remove:
        gone = {norm(w) for w in remove}
        keep = [l for l in (WORDS.read_text(encoding="utf-8-sig").splitlines() if WORDS.is_file() else []) if norm(l) not in gone]
        WORDS.write_text("".join(l + "\n" for l in keep), encoding="utf-8")
        msgs.append("%d 個消しました" % len([g for g in gone if g in old]))
    if add:
        short = [w for w in add if len(norm(w)) < 2]
        new, keys = [], set(load_words([], env=False))
        for w in add:
            if len(norm(w)) >= 2 and norm(w) not in keys:
                keys.add(norm(w))
                new.append(w.strip())
        with open(str(WORDS), "a", encoding="utf-8") as f:
            f.write("".join(w + "\n" for w in new))
        msgs.append("%d 個登録しました" % len(new))
        if short:
            msgs.append("1文字の言葉は登録できません: " + " ".join(short))
    try:
        os.chmod(str(WORDS), 0o600)
    except OSError:
        pass
    print("[ OK ] %s（合計 %d 個）: %s" % ("、".join(msgs), len(load_words([], env=False)), WORDS))


def gh_escape(s, prop=False):
    s = str(s).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return s.replace(":", "%3A").replace(",", "%2C") if prop else s


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ossready", description="公開前の「うっかり」を見つけます",
                                 epilog="終了コード: 0 = 問題なし / 1 = 直すところがある / 2 = 指定の間違い。詳しくは https://monou-jp.github.io/ossready/")
    ap.add_argument("dir", nargs="?", default=".", help="調べるフォルダ（既定: 今のフォルダ）")
    g = ap.add_argument_group("言葉の登録")
    g.add_argument("--add-word", action="append", metavar="言葉", help="出てはいけない言葉（顧客名など）を登録する")
    g.add_argument("--remove-word", action="append", metavar="言葉", help="登録した言葉を消す")
    g.add_argument("--list-words", action="store_true", help="登録した言葉を表示する")
    g.add_argument("--words", action="append", default=[], metavar="FILE", help="追加で使う言葉のファイル（1行に1つ）。環境変数 %s でも渡せる" % WORDS_ENV)
    g = ap.add_argument_group("調べ方")
    g.add_argument("--history", action="store_true", help="過去のコミット・メッセージ・ブランチ名も調べる")
    g.add_argument("--links", action="store_true", help="Markdown の外部リンクに接続して確かめる")
    g.add_argument("--strict", action="store_true", help="注意だけでも失敗（終了コード 1）にする")
    g = ap.add_argument_group("出力")
    g.add_argument("--format", choices=("text", "json", "github"), default="text", help="text（既定） / json / github（GitHub Actions の注釈）")
    g.add_argument("--json", action="store_true", help="--format json と同じ")
    g.add_argument("--max", type=int, default=5, metavar="N", help="同じ種類・同じファイルの表示を N 件までにする（既定 5、0 で全部）")
    g.add_argument("--no-color", action="store_true", help="色を付けない（環境変数 NO_COLOR でも可）")
    g = ap.add_argument_group("準備")
    g.add_argument("--init", action="store_true", help=".ossready.json を作り、.gitignore におすすめの除外を加える")
    g.add_argument("--install-hook", action="store_true", help="git push の直前に自動で調べる設定を入れる")
    ap.add_argument("--version", action="version", version="ossready " + __version__)
    a = ap.parse_args(argv)
    if a.json:
        a.format = "json"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    err = lambda s: print("ossready: " + s, file=sys.stderr) or 2
    try:
        if a.add_word or a.remove_word:
            edit_words(a.add_word, a.remove_word)
            return 0
        if a.list_words:
            print("\n".join(load_words(a.words).values()) or "登録した言葉はありません")
            return 0
        if not os.path.isdir(a.dir):
            return err("フォルダがありません: " + a.dir)
        if a.init:
            init(a.dir)
            return 0
        if a.install_hook:
            install_hook(a.dir)
            return 0
        words = load_words(a.words)
        try:
            conf = load_config(a.dir)
        except ValueError as e:
            return err("%s を読めません: %s" % (CONFIG, e))
    except (ValueError, OSError) as e:
        return err(str(e))
    c = Checker(a.dir, words, conf)
    n, is_git = c.run(a.history, a.links)
    ng, wn = [sum(i["level"] == k for i in c.items) for k in (NG, WARN)]
    code = 1 if ng or (a.strict and wn) else 0
    if a.format == "json":
        print(json.dumps({"ok": not code, "version": __version__, "files": n, "ng": ng, "warn": wn, "items": c.items}, ensure_ascii=False, indent=2))
        return code
    if a.format == "github":
        kinds = {NG: "error", WARN: "warning", INFO: "notice"}
        for i in c.items:
            props = ["title=" + gh_escape("ossready: " + i["kind"], True)]
            if i["path"]:
                props.insert(0, "file=" + gh_escape(i["path"], True))
                if i["line"]:
                    props.insert(1, "line=%d" % i["line"])
            print("::%s %s::%s" % (kinds[i["level"]], ",".join(props), gh_escape(i["text"] + ("（" + i["fix"] + "）" if i["fix"] else ""))))
        print("ossready: %d ファイル / 直すところ %d 件 / 確認したいところ %d 件" % (n, ng, wn))
        return code
    if os.name == "nt":
        os.system("")
    color = (sys.stdout.isatty() and not a.no_color and not os.environ.get("NO_COLOR")) or bool(os.environ.get("FORCE_COLOR"))
    paint = lambda s, k: "\033[%sm%s\033[0m" % (k, s) if color else s
    print("%s  %s（%d ファイル%s）\n" % (paint("ossready", "1"), clean(c.root.name), n, "" if is_git else "、Git 管理外"))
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
