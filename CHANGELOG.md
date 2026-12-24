# 変更履歴

このプロジェクトは [セマンティック バージョニング](https://semver.org/lang/ja/) に従います。

## [1.1.0] - 2026-12-24

### 追加

- `--history` で、消したつもりの危ないファイル（`.env`・鍵・DB など）がコミットに入っていたかを調べるようにした
- `--history` で、コミットのメッセージと、ブランチ・タグの名前に登録した言葉がないか調べるようにした
- `--history` で、直接書かれたパスワード（`DB_PASSWORD = '...'`）も調べるようにした
- 設定ファイル（`.yml` `.ini` `.properties` `.env` など）の、引用符のない値（`password: abc123`）を調べるようにした
- 認証情報の形を追加: GitLab・npm・PyPI・Hugging Face のトークン、Slack・Discord の Webhook、SendGrid、Google の OAuth シークレット、Azure の接続文字列、AWS の一時キー（ASIA）
- 危ないファイルを追加: `*.har` `*.jks` `*.keystore` `*.kdbx` `*.ovpn` `.git-credentials` `*.tfstate`、注意として `*.sql` `*.zip` など `.npmrc`
- `--format github`: GitHub Actions の注釈として出す
- `action.yml`: `uses: monou-jp/ossready@v1.1.0` で GitHub Actions から使える
- `.pre-commit-hooks.yaml`: pre-commit から使える
- 環境変数 `OSSREADY_WORDS` で、出てはいけない言葉を渡せる（CI 向け）
- `--remove-word`: 登録した言葉を消す
- `--init`: `.ossready.json` を作り、`.gitignore` におすすめの除外を加える
- `scripts/demo.py`: 見本のリポジトリを作って試せる
- JSON の出力に `version` `ng` `warn` を加えた
- Markdown の参照形式のリンク（`[a]: path`）も確かめる

### 直したこと

- 調べる対象のリポジトリの設定（`core.fsmonitor` など）で、外部のコマンドが動かないようにした
- シンボリックリンクの先を読まないようにした。リポジトリの外を指すものは注意として出す
- ファイル名や中身に入った制御文字で、画面が書き換えられないようにした
- 1行が長いファイル（圧縮された JS など）でも、認証情報は調べるようにした
- `https://api.github.com/users/名前` のような URL を、個人のパスと間違えないようにした
- `sub/.idea/` のような深い場所のフォルダを、正しい場所で知らせるようにした
- 同じフォルダ名に登録した言葉があるとき、中のファイルの数だけ出ていたのを1回にした
- `LICENSE-MIT` `LICENSE-APACHE` `UNLICENSE` を LICENSE として認めるようにした
- `.github/README.md` と `docs/README.md` も README として認めるようにした
- `--history` で、今のファイルにも残っているものを二重に出さないようにした
- `.ossready.json` の形の間違い（`"ignore": "a.txt"` など）を、終了コード 2 で知らせるようにした
- `--words` のファイルがないときの終了コードを 2 にした
- `--add-word` で 1 文字の言葉を指定したとき、登録できないことを知らせるようにした
- `--install-hook` で、すでに入っているときはそのまま終わるようにした
- `--links` を並列にして速くした
- 大きな履歴でもメモリを使いすぎないよう、1行ずつ読むようにした

## [1.0.0] - 2026-12-23

- 最初の公開

[1.1.0]: https://github.com/monou-jp/ossready/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/monou-jp/ossready/releases/tag/v1.0.0
