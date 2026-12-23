# ossready

> 公開前の「うっかり」を見つけるツール

[![License: BSD 3-Clause](https://img.shields.io/badge/License-BSD%203--Clause-blue.svg)](LICENSE) ![Python 3.6+](https://img.shields.io/badge/Python-3.6%2B-blue.svg) ![依存なし](https://img.shields.io/badge/dependencies-none-green.svg) ![1ファイル](https://img.shields.io/badge/single--file-yes-green.svg)

受託で作ったものを OSS として公開するとき、顧客名・自分のパソコンのパス・DB ファイル・パスワードが残っていないか。ossready は、公開される範囲のファイルをまとめて調べます。

![公開前のリポジトリを調べる](docs/img/ng.png)

画像つきのマニュアル: [https://monou-jp.github.io/ossready/](https://monou-jp.github.io/ossready/)

## こんなときに

- 案件で作ったシステムを、OSS として公開する
- 顧客名や施設名が、コメントやファイル名に残っていないか確かめる
- README のリンク切れや、LICENSE の付け忘れを防ぐ
- git push のたびに自動で確認する

## 使い方の流れ

![使い方の流れ](docs/img/flow.svg)

## 用意するもの

- Python 3.6 以上
- `ossready.py` の1ファイルだけ（追加のライブラリは不要）

```
curl -O https://raw.githubusercontent.com/monou-jp/ossready/main/ossready.py
```

コマンドとして入れることもできます。入れたあとは `ossready` だけで呼び出せます。

```
python -m pip install git+https://github.com/monou-jp/ossready
```

## 機能

| 機能 | 内容 |
|---|---|
| 登録した言葉 | 全角・半角、大文字・小文字、空白の違いを無視して探す。Word・Excel・ZIP の中も見る |
| 危ないファイル | .env、鍵、DB、控え、エディタの設定 |
| 認証情報 | 秘密鍵、各社のアクセスキー、直接書かれたパスワード |
| 個人の情報 | C:\Users\名前、メールアドレス、電話番号 |
| 書類 | LICENSE・README・.gitignore の有無、リンク切れ、バージョン表記の食い違い |
| 過去のコミット | 消したつもりで履歴に残っているものと、作者のメールアドレス |
| push 前の自動確認 | 問題があれば git push を止める |

## コマンド

| コマンド | 内容 |
|---|---|
| `python3 ossready.py --add-word 見本病院 --add-word 例示クリニック` | 出てはいけない言葉を登録する |
| `python3 ossready.py` | 今のフォルダを調べる |
| `python3 ossready.py path/to/repo --history` | 過去のコミットの中も調べる |
| `python3 ossready.py --links` | Markdown の外部リンクに接続して確かめる |
| `python3 ossready.py --install-hook` | git push の前に自動で調べる |
| `python3 ossready.py --strict --json` | CI 向け。注意だけでも失敗にする |

すべての指定は `python ossready.py --help` で確認できます。

## 画面の例

### 直したあと

![直したあと](docs/img/ok.png)

## 除外の設定

リポジトリの直下に `.ossready.json` を置きます。

```json
{
  "allow": ["info@example.co.jp", "03-0000-1111"],
  "ignore": ["tests/fixtures/*", "docs/sample.csv"]
}
```

1行だけ見逃すときは、その行に `ossready: ignore` と書きます。

登録した言葉は、ホームの `.ossready/words.txt` に保存します。顧客名の一覧そのものなので、リポジトリには入れないでください。

## 注意点

- すべての漏れを見つけられるわけではありません。画像に写った文字や PDF の中身は調べません。
- 認証情報の検出は、よくある形だけです。厳密に調べるなら gitleaks などの専用ツールも併用してください。
- すでに公開したパスワードや鍵は、消すだけでは足りません。必ず無効にして作り直してください。
- 略称や担当者名など、登録していない言葉は見つけられません。

## 終了コード

0 = 問題なし / 1 = 直すところがある（`--strict` では注意も含む） / 2 = 指定の間違い

## テスト

```
python -m unittest discover -s tests
```

## ライセンス

[BSD 3-Clause License](LICENSE)

制作: [門王](https://monou.jp)
