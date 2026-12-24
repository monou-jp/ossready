# セキュリティについて

## 脆弱性の報告

ossready 自体の脆弱性を見つけたときは、公開の Issue ではなく、GitHub の
[Private vulnerability reporting](https://github.com/monou-jp/ossready/security/advisories/new)
から知らせてください。

## ossready が守っていること

- **調べた内容を外に送りません。** 通信するのは `--links` を付けたときに、Markdown に書かれたリンク先へ接続するときだけです。
- **見つけた認証情報は伏せて表示します。** 画面・JSON・GitHub Actions の注釈のどれにも、値そのものは出しません（先頭の数文字と長さだけ）。
- **登録した言葉はリポジトリの外（ホームの `.ossready/words.txt`）に置きます。** リポジトリの中にあれば NG として知らせます。
- **調べる対象の設定で、外部のコマンドを動かしません。** Git の `core.fsmonitor`・外部 diff・textconv を無効にして呼び出します。
- **シンボリックリンクの先は読みません。**
- **ファイル名や中身に入った制御文字は、そのまま画面に出しません。**

## ossready ができないこと

- すべての漏れを見つけることはできません。画像に写った文字、PDF の中身、暗号化されたファイルは調べません。
- 認証情報は、よくある形だけを調べます。厳密に調べるなら [gitleaks](https://github.com/gitleaks/gitleaks) なども併用してください。
- **すでに公開してしまったパスワードや鍵は、消すだけでは足りません。** 必ず無効にして作り直してください。
