# つむぎ窓（Tsumugi-mado）

写真やイラストを並べて、**ゆっくり動くスライドショー動画（MP4）** を作る Ubuntu 用ソフトです。

![画面](docs/screenshot.png)

## できること

- 画像をドラッグ＆ドロップで追加（フォルダごとでもOK）、ドラッグで並べ替え
- 画像ごとに「表示する長さ」「動き」「字幕」を設定
  - 動き：おまかせ／動かさない／ズームイン／ズームアウト／左右・上下へ移動
- 「▶ 動きを確認」で、書き出す前に動きを試せます
- 画面サイズ：横長フルHD・HD、縦長（スマホ向け）、正方形
- 切り替え方（12種類＋おまかせ）：クロスフェード、黒をはさむ、白をはさむ、スライド（上下左右）、ワイプ（左右）、円形に広がる、ズームしながら切り替え、パッと切り替え
- 「▶ 切り替えを確認」で、選んだ画像から次の画像への切り替えを書き出す前に試せます
- 余白の背景：ぼかした写真／黒／白／画面いっぱいに拡大
- 字幕の位置（下・真ん中・上）、大きさ（小・中・大）、見た目（帯あり・縁取り）を選べます。長い字幕は行の長さがそろうように折り返します
- BGM：音量調整、「♪ 動画の長さを曲に合わせる」ボタン（短い曲は繰り返し、最後は自動でフェードアウト）
- 画質：標準・高画質・軽い
- スマホ写真の向きを自動で補正、透明なPNGは白背景で表示
- プロジェクト（並び順や設定）の保存と読み込み。保存しないで閉じようとすると確認します
- 前回の設定（画面サイズや切り替え方など）を次に起動したときも覚えています

## インストール（DEB パッケージ）

[Releases](https://github.com/kenjiiida-commits/TsumugiMado/releases) から `tsumugi-mado_x.x.x_all.deb` をダウンロードして、端末で次を実行します。

```bash
sudo apt install ./tsumugi-mado_0.2.0_all.deb
```

必要なもの（ffmpeg、PySide6 など）も一緒に入ります。インストール後はアプリメニューの「つむぎ窓」から起動できます。

> Ubuntu 25.04 以降を想定しています（`python3-pyside6` が apt で入るバージョン）。

アンインストール：

```bash
sudo apt remove tsumugi-mado
```

## DEB を使わずに動かす

```bash
sudo apt install ffmpeg python3-pil python3-pyside6.qtwidgets fonts-noto-cjk
python3 tsumugi_mado.py
```

## DEB を自分で作る

```bash
bash packaging/build_deb.sh
```

`build/` フォルダに DEB ができます。

## しくみ

画像の動き（ズーム・移動）やクロスフェード、字幕は Pillow で1コマずつ描き、
[FFmpeg](https://ffmpeg.org/) に渡して H.264 の MP4 に書き出しています。

## ライセンス

MIT License（[LICENSE](LICENSE)）  
作者：飯田顕治
