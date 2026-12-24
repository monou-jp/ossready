# ossready

> 公開前の「うっかり」を見つけるツール

[![CI](https://github.com/monou-jp/ossready/actions/workflows/ci.yml/badge.svg)](https://github.com/monou-jp/ossready/actions/workflows/ci.yml) [![License: BSD 3-Clause](https://img.shields.io/badge/License-BSD%203--Clause-blue.svg)](LICENSE) ![Python 3.6+](https://img.shields.io/badge/Python-3.6%2B-blue.svg) ![依存なし](https://img.shields.io/badge/dependencies-none-green.svg) ![1ファイル](https://img.shields.io/badge/single--file-yes-green.svg)

受託で作ったシステムや社内ツールを OSS として公開するとき、顧客名・パスワード・自分のパソコンのパス・DB ファイルが残っていないか。消したつもりで Git の履歴に残っていないか。ossready は、公開される範囲のファイルをまとめて調べ、直し方まで示します。

![公開前のリポジトリを調べる](docs/img/ng.png)

画像つきのマニュアル: **https://monou-jp.github.io/ossready/**

## こんなときに

- 案件で作ったシステムを、OSS として公開する
- 顧客名や施設名が、コメント・ファイル名・Word や Excel の中に残っていないか確かめる
- 一度コミットした `.env` やパスワードが、履歴に残っていないか確かめる
- README のリンク切れや、LICENSE の付け忘れを防ぐ
- git push のたび、GitHub Actions で毎回、自動で確認する

## 使い方の流れ

![使い方の流れ](docs/img/flow.svg)

## インストール

必要なのは **Python 3.6 以上** と **Git** だけです。追加のライブラリは使いません。

1ファイルを置くだけ:

```
curl -O https://raw.githubusercontent.com/monou-jp/ossready/main/ossready.py
python3 ossready.py --version
```

コマンドとして入れる（入れたあとは `ossready` だけで呼び出せます）:

```
python -m pip install git+https://github.com/monou-jp/ossready
# または
pipx install git+https://github.com/monou-jp/ossready
```

Windows で `python3` がないときは `python` または `py` に読み替えてください。

### まず試してみる

「うっかり」を仕込んだ見本のリポジトリを一時フォルダに作って調べます。自分のファイルや登録には触れません。

```
git clone https://github.com/monou-jp/ossready
cd ossready
python3 scripts/demo.py                     # 問題だらけの見本
python3 scripts/demo.py --fixed             # 直したあとの見本
python3 scripts/demo.py --fixed --history   # 消したつもりの .env が履歴に残っている
```

## はじめての確認

```
# 1. 出てはいけない言葉（顧客名・施設名・略称など）を登録する。一度だけでよい
python3 ossready.py --add-word 見本病院 --add-word 例示クリニック

# 2. リポジトリを調べる（--history で過去のコミットも）
cd path/to/repo
python3 path/to/ossready.py --history

# 3. 「→」の手順どおりに直す。.gitignore がなければひな形を作れる
python3 path/to/ossready.py --init

# 4. 次からは git push の前に自動で調べる
python3 path/to/ossready.py --install-hook
```

`[ NG ]` は公開前に直すところ、`[注意]` は確認したいところです。

## 調べること

| 種類 | 内容 |
|---|---|
| 登録した言葉 | 全角・半角、大文字・小文字、空白・改行の違いを無視して探す。ファイル名・フォルダ名、Word・Excel・ZIP の中、Shift_JIS・EUC-JP のファイルも見る |
| 認証情報 | 秘密鍵、AWS・GitHub・GitLab・Google・Slack・Stripe・SendGrid・npm・PyPI・Hugging Face などのキーやトークン、Webhook、接続文字列のパスワード、`password = '…'` のような直接の記述（値は伏せて表示） |
| 危ないファイル | `.env`、鍵、DB、控え、`*.har`、`*.tfstate`、`.idea/` など |
| 個人の情報 | `C:\Users\名前` `/home/名前`、メールアドレス、電話番号 |
| 書類 | LICENSE・README・.gitignore の有無、README の見出し、Markdown のリンク切れ、バージョン表記の食い違い、マージの競合の印 |
| 過去のコミット | `--history` で、履歴に残った言葉・認証情報・危ないファイル、コミットのメッセージ、ブランチ・タグの名前、作者のアドレス |
| その他 | 大きなファイル、実データかもしれないファイル、リポジトリの外を指すシンボリックリンク、`--links` で外部リンクの切れ |

### 直したあと、過去のコミットも調べる

![--history の結果](docs/img/history.png)

## コマンド

| コマンド | 内容 |
|---|---|
| `ossready [フォルダ]` | 調べる（既定は今のフォルダ） |
| `ossready --history` | 過去のコミット・メッセージ・ブランチ名も調べる |
| `ossready --links` | Markdown の外部リンクに接続して確かめる |
| `ossready --strict` | 注意だけでも失敗（終了コード 1）にする |
| `ossready --add-word 言葉` | 出てはいけない言葉を登録する |
| `ossready --remove-word 言葉` | 登録した言葉を消す |
| `ossready --list-words` | 登録した言葉を表示する |
| `ossready --words FILE` | 言葉のファイル（1行に1つ）を追加で使う |
| `ossready --init` | `.ossready.json` を作り、`.gitignore` におすすめの除外を加える |
| `ossready --install-hook` | git push の直前に自動で調べる |
| `ossready --format json` | 結果を JSON で出す（`--json` でも可） |
| `ossready --format github` | GitHub Actions の注釈として出す |
| `ossready --max 0` | 結果を省略せずに全部出す（既定は同じ種類・同じファイルで 5 件まで） |

すべての指定は `ossready --help` で確認できます。

**終了コード:** 0 = 問題なし / 1 = 直すところがある（`--strict` では注意も含む） / 2 = 指定や設定の間違い

## 設定

リポジトリの直下に `.ossready.json` を置きます（`--init` で作れます。例: [examples/ossready.json](examples/ossready.json)）。

```json
{
  "allow": ["info@example.co.jp", "03-0000-1111"],
  "ignore": ["tests/fixtures/*", "docs/sample.csv", "vendor/"]
}
```

- `allow`: 公開してよいメールアドレス・電話番号・パスのユーザー名
- `ignore`: 調べないファイル

1行だけ見逃すときは、その行に `ossready: ignore` と書きます。

登録した言葉は、ホームの `.ossready/words.txt` に1行に1つ保存します。顧客名の一覧そのものなので、リポジトリには入れないでください（入っていれば NG を出します）。

## 自動で確認する

### GitHub Actions

出てはいけない言葉は、リポジトリに書かずに Secrets（`OSSREADY_WORDS`、1行に1つ）に登録します。全体の例: [examples/github-actions.yml](examples/github-actions.yml)

```yaml
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: monou-jp/ossready@v1.1.0
        with:
          words: ${{ secrets.OSSREADY_WORDS }}
          history: "true"
```

### pre-commit

```yaml
repos:
  - repo: https://github.com/monou-jp/ossready
    rev: v1.1.0
    hooks:
      - id: ossready
```

`pre-commit install --hook-type pre-push` で、push の前に動きます。

### そのほかの CI

環境変数 `OSSREADY_WORDS` に言葉を入れて、`--format json` や終了コードで判定してください。

## 注意点

- すべての漏れを見つけられるわけではありません。画像に写った文字や PDF の中身は調べません。
- 認証情報の検出は、よくある形だけです。厳密に調べるなら [gitleaks](https://github.com/gitleaks/gitleaks) なども併用してください。
- すでに公開したパスワードや鍵は、消すだけでは足りません。必ず無効にして作り直してください。
- 略称や担当者名など、登録していない言葉は見つけられません。
- 調べた内容を外に送ることはありません（通信するのは `--links` のときだけ）。詳しくは [SECURITY.md](SECURITY.md)。

## ファイルの配置

```
ossready.py              本体（1ファイル）
tests/                   テスト
scripts/demo.py          お試し用の見本を作って調べる
action.yml               GitHub Actions 用
.pre-commit-hooks.yaml   pre-commit 用
examples/                設定の例
docs/                    GitHub Pages（https://monou-jp.github.io/ossready/）
```

## 開発

```
python -m unittest discover -s tests
```

参加の方法は [CONTRIBUTING.md](CONTRIBUTING.md)、変更履歴は [CHANGELOG.md](CHANGELOG.md) を見てください。

## ライセンス

[BSD 3-Clause License](LICENSE)

制作: [門王](https://monou.jp)
