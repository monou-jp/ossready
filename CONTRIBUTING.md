# 開発に参加するには

不具合の報告・提案・プルリクエストを歓迎します。

## 大事なこと

- **本物の顧客名・パスワード・鍵を Issue やテストに書かないでください。** 「見本病院」「例示クリニック」のような例の名前と、`example.com` などの例のアドレスを使ってください。
- テストに認証情報の形を書くときは、`"AKIA" + "ABCDEFGHIJKLMNOP"` のように分けて書くと、ほかのツールに本物と間違えられません。

## 方針

- `ossready.py` は **1ファイル・標準ライブラリだけ** で動くようにしています。`curl` で1ファイルを取ってくるだけで使えることを大事にしています。
- Python 3.6 でも動くように書いています（f 文字列の `=` や `:=` などは使いません）。
- 画面の文章は、専門用語を避けた短い日本語にしています。
- 見落とし（偽陰性）より、誤検出（偽陽性）が多すぎて使われなくなるほうを避けたい、という考えで検出を決めています。

## 手元で試す

```
git clone https://github.com/monou-jp/ossready
cd ossready
python -m unittest discover -s tests   # テスト
python scripts/demo.py --history       # 見本のリポジトリで動かす
python ossready.py --strict            # このリポジトリ自体を調べる
```

## ファイルの配置

| 場所 | 内容 |
|---|---|
| `ossready.py` | 本体（1ファイル） |
| `tests/` | テスト（`unittest`） |
| `scripts/demo.py` | お試し用の見本を作って調べる |
| `action.yml` | GitHub Actions 用 |
| `.pre-commit-hooks.yaml` | pre-commit 用 |
| `examples/` | 設定の例 |
| `docs/` | GitHub Pages のページ |

## リリースの手順

1. `ossready.py` の `__version__` と `pyproject.toml` の `version` をそろえる（ずれていると ossready 自身が NG を出します）
2. `CHANGELOG.md` を書く
3. `git tag v1.x.y && git push --tags`
