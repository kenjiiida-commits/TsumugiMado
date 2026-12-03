#!/bin/bash
# つむぎ窓の DEB パッケージを作る:  bash packaging/build_deb.sh
set -e
cd "$(dirname "$0")/.."
VERSION=$(grep -E '^VERSION = ' tsumugi_mado.py | cut -d'"' -f2)
PKG=tsumugi-mado
ROOT=build/${PKG}_${VERSION}_all
rm -rf "$ROOT"
mkdir -p "$ROOT/DEBIAN" "$ROOT/usr/bin" "$ROOT/usr/share/$PKG" \
         "$ROOT/usr/share/applications" "$ROOT/usr/share/doc/$PKG"

install -m 644 tsumugi_mado.py "$ROOT/usr/share/$PKG/"
for s in 48 64 128 256; do
  mkdir -p "$ROOT/usr/share/icons/hicolor/${s}x${s}/apps"
  install -m 644 icons/tsumugi-mado-$s.png "$ROOT/usr/share/icons/hicolor/${s}x${s}/apps/$PKG.png"
done
install -m 644 packaging/$PKG.desktop "$ROOT/usr/share/applications/"
install -m 644 LICENSE "$ROOT/usr/share/doc/$PKG/copyright"

cat > "$ROOT/usr/bin/$PKG" <<'SH'
#!/bin/sh
exec python3 /usr/share/tsumugi-mado/tsumugi_mado.py "$@"
SH
chmod 755 "$ROOT/usr/bin/$PKG"

SIZE=$(du -sk "$ROOT/usr" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<CTRL
Package: $PKG
Version: $VERSION
Section: video
Priority: optional
Architecture: all
Installed-Size: $SIZE
Depends: python3 (>= 3.10), python3-pil, python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets, python3-pyside6.qtmultimedia, ffmpeg
Recommends: fonts-noto-cjk
Maintainer: Kenji Iida <kenjiiida-commits@users.noreply.github.com>
Homepage: https://github.com/kenjiiida-commits/TsumugiMado
Description: Make slideshow videos from photos and illustrations
 Tsumugi-mado arranges your photos and illustrations into an MP4
 slideshow video with gentle zoom and pan motion, more than twenty
 transition effects (chosen for the whole video or per image),
 animated captions, title and ending screens, background music and
 narration read aloud by VOICEVOX (the VOICEVOX app must be running).
 You can preview the whole video with sound before exporting, sort
 photos by the date they were taken, undo and redo edits, and export
 faster by using several CPU cores. The user interface is in Japanese.
CTRL

cat > "$ROOT/DEBIAN/postinst" <<'SH'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
SH
cp "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/postrm"
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/postrm"

dpkg-deb --root-owner-group --build "$ROOT" "build/${PKG}_${VERSION}_all.deb"
echo "できました: build/${PKG}_${VERSION}_all.deb"
