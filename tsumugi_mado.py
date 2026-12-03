#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
つむぎ窓 (Tsumugi-mado)
写真やイラストをつなげて、ゆっくり動くスライドショー動画（MP4）を作るソフト。

必要なもの（Ubuntu）:
    sudo apt install ffmpeg python3-pil fonts-noto-cjk
    PySide6（これまでのアプリと同じもの）

License: MIT
"""

import bisect
import json
import multiprocessing
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, asdict
from datetime import datetime

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from PySide6.QtCore import Qt, QThread, Signal, QSize, QTimer, QUrl, QSettings
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QProgressBar,
    QMenu, QPushButton, QScrollArea, QSlider, QSplitter, QTabWidget, QVBoxLayout, QWidget,
)
try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    HAS_AUDIO = True
except Exception:          # 音を鳴らす部品が無くても、映像のプレビューはできる
    HAS_AUDIO = False

APP_NAME = "つむぎ窓"
VERSION = "0.5.0"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
AUDIO_FILTER = "音声ファイル (*.mp3 *.m4a *.aac *.wav *.ogg *.flac *.opus)"

RESOLUTIONS = [
    ("横長 フルHD（1920×1080）", 1920, 1080),
    ("横長 HD（1280×720）", 1280, 720),
    ("縦長 スマホ向け（1080×1920）", 1080, 1920),
    ("正方形（1080×1080）", 1080, 1080),
]
FPS_CHOICES = [("ふつう（30コマ/秒）", 30), ("映画風（24コマ/秒）", 24), ("なめらか（60コマ/秒）", 60)]
MOTIONS = [
    ("おまかせ", "auto"), ("動かさない", "none"),
    ("ズームイン（近づく）", "zoom_in"), ("ズームアウト（離れる）", "zoom_out"),
    ("左から右へ", "pan_lr"), ("右から左へ", "pan_rl"),
    ("上から下へ", "pan_tb"), ("下から上へ", "pan_bt"),
]
MOTION_LABEL = {k: v for v, k in MOTIONS}
AUTO_CHOICES = ["zoom_in", "pan_lr", "zoom_out", "pan_rl", "zoom_in", "pan_bt"]
BACKGROUNDS = [
    ("ぼかした写真", "blur"), ("黒", "black"), ("白", "white"),
    ("画面いっぱいに拡大（はみ出しは切る）", "fill"),
]
TRANSITIONS = [
    ("クロスフェード（じわっと）", "fade"),
    ("黒をはさむ", "dip_black"),
    ("白をはさむ", "dip_white"),
    ("スライド（左へ押し出す）", "slide_left"),
    ("スライド（右へ押し出す）", "slide_right"),
    ("スライド（上へ押し出す）", "slide_up"),
    ("スライド（下へ押し出す）", "slide_down"),
    ("ワイプ（左から右へ）", "wipe_lr"),
    ("ワイプ（右から左へ）", "wipe_rl"),
    ("円形に広がる", "circle"),
    ("ズームしながら切り替え", "zoom"),
    ("ポンと飛び出してピタッとはまる", "pop_in"),
    ("小さくなって飛んでいく", "shrink_out"),
    ("くるっと回りながら登場", "spin_in"),
    ("上に重ねてスライド（右から）", "cover_left"),
    ("上に重ねてスライド（下から）", "cover_up"),
    ("斜めワイプ", "wipe_diag"),
    ("ブラインド", "blinds"),
    ("ハート形に広がる", "heart"),
    ("ぼかしながら切り替え", "blur"),
    ("モザイク", "pixelate"),
    ("おまかせ（毎回変える）", "auto"),
    ("パッと切り替え", "cut"),
]
TRANSITION_LABEL = {k: v for v, k in TRANSITIONS}
AUTO_TRANSITIONS = ["fade", "pop_in", "slide_left", "circle", "blur", "cover_left", "dip_black",
                    "spin_in", "wipe_diag", "zoom", "shrink_out", "blinds", "fade", "cover_up"]

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf",
    "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
]

CAPTION_POSITIONS = [("下", "bottom"), ("真ん中", "middle"), ("上", "top")]
CAPTION_SIZES = [("小", 0.042), ("中", 0.055), ("大", 0.072)]
CAPTION_STYLES = [
    ("白い文字・黒い帯", "band_dark"),
    ("黒い文字・白い帯", "band_light"),
    ("白い文字・縁取り（帯なし）", "outline_white"),
    ("黄色い文字・縁取り（帯なし）", "outline_yellow"),
]
TITLE_BACKGROUNDS = [("写真をぼかして使う", "photo"), ("黒", "black"), ("白", "white")]
CAPTION_ANIMS = [("いつも表示", "none"), ("ふわっと出る（フェード）", "fade"),
                 ("下からスッと出る", "slide_up"), ("1文字ずつ出る", "typewriter")]
TYPE_SPEED = 12          # 1文字ずつ出るときの速さ（文字/秒）
VOICEVOX_URL = "http://127.0.0.1:50021"
VOICE_LEAD = 0.3         # 画像が出てから話し始めるまで（秒）
VOICE_TAIL = 0.6         # 話し終わってから次へ切り替わるまで（秒）
QUALITIES = [("標準", "normal"), ("高画質（ファイルは大きめ）", "high"), ("軽い（ファイルは小さめ）", "light")]
QUALITY_ARGS = {
    "normal": ["-preset", "veryfast", "-crf", "20"],
    "high": ["-preset", "medium", "-crf", "17"],
    "light": ["-preset", "veryfast", "-crf", "26"],
}
# 行の先頭に来てはいけない文字（禁則）
NO_LINE_START = set("、。，．,.・：；:;!?！？）)］]｝}」』】〉》ーぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々〜…‥")

ZOOM = 1.15      # ズーム・パンの強さ（1.15 = 15%）
QUALITY = 1.5    # 動かしてもぼやけないよう、内部で大きめに描く倍率


# ---------------------------------------------------------------- データ

@dataclass
class Clip:
    path: str
    duration: float = 4.0
    motion: str = "auto"
    caption: str = ""
    kind: str = "image"      # image / title / ending
    transition: str = ""     # この画像のあとの切り替え（空なら全体の設定）
    narration: str = ""      # ナレーション（VOICEVOXで読み上げる文）


@dataclass
class Settings:
    width: int = 1920
    height: int = 1080
    fps: int = 30
    transition: str = "fade"
    transition_sec: float = 1.0
    background: str = "blur"
    fade_edges: bool = True
    bgm: str = ""
    bgm_volume: int = 100
    caption_pos: str = "bottom"
    caption_size: float = 0.055
    caption_style: str = "band_dark"
    quality: str = "normal"
    title_text: str = ""
    ending_text: str = ""
    title_sec: float = 3.0
    title_bg: str = "photo"
    caption_anim: str = "none"
    narration_caption: bool = True
    voice_speaker: int = 3
    voice_char: str = "ずんだもん"
    voice_style: str = "ノーマル"
    voice_speed: float = 1.0
    voice_volume: int = 100
    voice_credit: bool = True

    @classmethod
    def from_dict(cls, d):
        """知らない項目は無視して読み込む（古い・新しいプロジェクトにも対応）。"""
        names = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in (d or {}).items() if k in names})


def find_font():
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", "sans:lang=ja"],
                             capture_output=True, text=True, timeout=5).stdout
        if out and os.path.exists(out):
            return out
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- 描画

def load_image(path, need=None):
    """画像を読み込む。スマホ写真の向き（EXIF）を直し、透明部分は白にする。"""
    im = Image.open(path)
    if need and im.format == "JPEG":
        side = max(need)
        im.draft("RGB", (side, side))   # 大きな写真を速く読む
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg.convert("RGB")
    else:
        im = im.convert("RGB")
    if need:
        side = max(need) * 2
        if max(im.size) > side:
            im.thumbnail((side, side), Image.Resampling.LANCZOS)
    return im


def make_canvas(im, cw, ch, background):
    """画像を出力の縦横比のキャンバスに配置する。"""
    if background == "fill":
        return ImageOps.fit(im, (cw, ch), Image.Resampling.LANCZOS)
    scale = min(cw / im.width, ch / im.height)
    fw, fh = max(1, round(im.width * scale)), max(1, round(im.height * scale))
    fg = im.resize((fw, fh), Image.Resampling.LANCZOS)
    if background == "blur":
        small = ImageOps.fit(im, (max(1, cw // 10), max(1, ch // 10)), Image.Resampling.BILINEAR)
        bg = small.filter(ImageFilter.GaussianBlur(5)).resize((cw, ch), Image.Resampling.BILINEAR)
        bg = Image.blend(bg, Image.new("RGB", (cw, ch), (0, 0, 0)), 0.35)
    elif background == "white":
        bg = Image.new("RGB", (cw, ch), (255, 255, 255))
    else:
        bg = Image.new("RGB", (cw, ch), (0, 0, 0))
    bg.paste(fg, ((cw - fw) // 2, (ch - fh) // 2))
    return bg


def ease(p):
    p = min(max(p, 0.0), 1.0)
    return p * p * (3 - 2 * p)


def motion_rect(motion, p, cw, ch):
    """進み具合 p (0〜1) のときに切り出す範囲（小数OK＝なめらか）。"""
    p = ease(p)
    z, fx, fy = ZOOM, 0.5, 0.5
    if motion == "none":
        z = 1.0
    elif motion == "zoom_in":
        z = 1.0 + (ZOOM - 1.0) * p
    elif motion == "zoom_out":
        z = ZOOM - (ZOOM - 1.0) * p
    elif motion == "pan_lr":
        fx = p
    elif motion == "pan_rl":
        fx = 1 - p
    elif motion == "pan_tb":
        fy = p
    elif motion == "pan_bt":
        fy = 1 - p
    w, h = cw / z, ch / z
    x0, y0 = (cw - w) * fx, (ch - h) * fy
    return (x0, y0, x0 + w, y0 + h)


def _greedy_wrap(para, font, draw, max_w):
    lines, cur = [], ""
    for ch in para:
        if draw.textlength(cur + ch, font=font) > max_w and cur:
            # 句読点などが行頭に来るときは、前の行にくっつける（ぶら下げ）
            if ch in NO_LINE_START:
                cur += ch
                continue
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def wrap_text(text, font, draw, max_w):
    """字幕を折り返す。行の長さがなるべくそろうようにする（1文字だけ残らない）。"""
    lines = []
    for para in text.replace("／", "\n").split("\n"):
        if not para.strip():
            continue
        greedy = _greedy_wrap(para, font, draw, max_w)
        n = len(greedy)
        if n <= 1:
            lines += greedy
            continue
        # 行数を変えずに、幅を少しずつ狭めて行の長さをそろえる
        total = draw.textlength(para, font=font)
        best = greedy
        lo = total / n
        width = max_w
        while width > lo:
            width -= max(4, max_w * 0.02)
            trial = _greedy_wrap(para, font, draw, max(width, lo))
            if len(trial) != n:
                break
            best = trial
        lines += best
    return lines or [""]


def make_caption(text, W, H, font_path, s=None, reveal=None):
    """字幕を作る。返り値は (画像, 貼る位置)。reveal を指定すると、その文字数だけ表示する。"""
    if not text.strip():
        return None
    s = s or Settings()
    size = max(14, int(min(W, H) * s.caption_size))
    try:
        font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lines = wrap_text(text, font, tmp, W * 0.88)
    line_h = int(size * 1.4)
    pad = int(size * 0.5)
    band_h = line_h * len(lines) + pad * 2
    style = s.caption_style
    if style == "band_light":
        ov = Image.new("RGBA", (W, band_h), (255, 255, 255, 170))
        fill, stroke, shadow = (20, 20, 20, 255), None, None
    elif style in ("outline_white", "outline_yellow"):
        ov = Image.new("RGBA", (W, band_h), (0, 0, 0, 0))
        fill = (255, 255, 255, 255) if style == "outline_white" else (255, 225, 60, 255)
        stroke, shadow = (0, 0, 0, 255), None
    else:
        ov = Image.new("RGBA", (W, band_h), (0, 0, 0, 120))
        fill, stroke, shadow = (255, 255, 255, 255), None, (0, 0, 0, 220)
    d = ImageDraw.Draw(ov)
    sw = max(2, size // 12)
    y = pad
    left = reveal
    for line in lines:
        tw = d.textlength(line, font=font)
        x = (W - tw) / 2
        if left is not None:
            if left <= 0:
                break
            line, left = line[:left], left - len(line)
        if shadow:
            d.text((x + 2, y + 2), line, font=font, fill=shadow)
        if stroke:
            d.text((x, y), line, font=font, fill=fill, stroke_width=sw, stroke_fill=stroke)
        else:
            d.text((x, y), line, font=font, fill=fill)
        y += line_h
    margin = int(H * 0.05)
    if s.caption_pos == "top":
        top = margin
    elif s.caption_pos == "middle":
        top = (H - band_h) // 2
    else:
        top = H - band_h - margin
    return ov, (0, top)


class ClipRenderer:
    """1枚の画像を、時間に合わせて動かしながら描く。"""

    def __init__(self, clip, index, W, H, settings, font_path, image=None, quality=QUALITY,
                 caption_delay=0.0):
        self.W, self.H = W, H
        self.s, self.font_path = settings, font_path
        self.duration = clip.duration
        self.caption_delay = caption_delay
        self.anim = settings.caption_anim
        self.cache = {}
        self.cw, self.ch = round(W * quality), round(H * quality)
        im = image if image is not None else load_image(clip.path, (self.cw, self.ch))
        self.canvas = make_canvas(im, self.cw, self.ch, settings.background)
        m = clip.motion
        if m == "auto":
            m = AUTO_CHOICES[index % len(AUTO_CHOICES)]
        self.motion = m
        text = clip.caption
        if not text.strip() and settings.narration_caption and clip.narration.strip():
            text = clip.narration
        self.text = text
        self.caption = make_caption(text, W, H, font_path, settings)

    def _caption_at(self, t):
        """時刻 t（画像が出てからの秒）の字幕。返り値 (画像, 位置) か None。"""
        if not self.caption:
            return None
        if self.anim == "none":
            return self.caption
        t -= self.caption_delay
        if t <= 0:
            return None
        if self.anim == "typewriter":
            n = int(t * TYPE_SPEED) + 1
            if n >= len(self.text):
                return self.caption
            if n not in self.cache:
                self.cache = {k: v for k, v in self.cache.items() if k > n - 3}
                self.cache[n] = make_caption(self.text, self.W, self.H, self.font_path, self.s, reveal=n)
            return self.cache[n]
        a = min(1.0, t / 0.5)
        if a >= 1.0:
            return self.caption
        step = int(a * 16)
        key = ("a", step)
        if key not in self.cache:
            ov, pos = self.caption
            al = ov.getchannel("A").point(lambda v, f=step / 16: int(v * f))
            ov2 = ov.copy()
            ov2.putalpha(al)
            self.cache[key] = ov2
        ov, (x, y) = self.cache[key], self.caption[1]
        if self.anim == "slide_up":
            y += int((1 - ease(a)) * self.H * 0.04)
        return ov, (x, y)

    def frame(self, p):
        rect = motion_rect(self.motion, p, self.cw, self.ch)
        f = self.canvas.transform((self.W, self.H), Image.Transform.EXTENT, rect,
                                  Image.Resampling.BILINEAR)
        cap = self._caption_at(p * self.duration)
        if cap:
            ov, pos = cap
            f.paste(ov, pos, ov)
        return f


class TitleRenderer:
    """タイトル画面・エンディング（文字だけの画面）。ゆっくり少しだけ近づく。"""

    def __init__(self, clip, W, H, s, font_path, image=None):
        self.W, self.H = W, H
        q = 1.08
        cw, ch = round(W * q), round(H * q)
        self.cw, self.ch = cw, ch
        bg = s.title_bg
        if bg == "photo" and (image is not None or clip.path):
            try:
                im = image if image is not None else load_image(clip.path, (cw, ch))
                small = ImageOps.fit(im, (max(1, cw // 6), max(1, ch // 6)), Image.Resampling.BILINEAR)
                base = small.filter(ImageFilter.GaussianBlur(4)).resize((cw, ch), Image.Resampling.BILINEAR)
                base = Image.blend(base, Image.new("RGB", (cw, ch), (0, 0, 0)), 0.5)
            except Exception:
                base = Image.new("RGB", (cw, ch), (0, 0, 0))
            fill, stroke = (255, 255, 255), (0, 0, 0)
        elif bg == "white":
            base = Image.new("RGB", (cw, ch), (255, 255, 255))
            fill, stroke = (30, 30, 30), None
        else:
            base = Image.new("RGB", (cw, ch), (0, 0, 0))
            fill, stroke = (255, 255, 255), None
        size = max(16, int(min(W, H) * 0.085 * q))
        try:
            font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()
        d = ImageDraw.Draw(base)
        lines = wrap_text(clip.caption, font, d, cw * 0.82)
        line_h = int(size * 1.45)
        y = (ch - line_h * len(lines)) / 2 + (line_h - size) / 2
        for line in lines:
            tw = d.textlength(line, font=font)
            x = (cw - tw) / 2
            if stroke:
                d.text((x, y), line, font=font, fill=fill, stroke_width=max(2, size // 14), stroke_fill=stroke)
            else:
                d.text((x, y), line, font=font, fill=fill)
            y += line_h
        self.canvas = base

    def frame(self, p):
        z = 1.0 + 0.06 * ease(p)
        w, h = self.cw / z, self.ch / z
        rect = ((self.cw - w) / 2, (self.ch - h) / 2, (self.cw + w) / 2, (self.ch + h) / 2)
        return self.canvas.transform((self.W, self.H), Image.Transform.EXTENT, rect,
                                     Image.Resampling.BILINEAR)


def make_renderer(clip, index, W, H, s, font_path, image=None, quality=QUALITY, caption_delay=0.0):
    if clip.kind in ("title", "ending"):
        return TitleRenderer(clip, W, H, s, font_path, image=image)
    return ClipRenderer(clip, index, W, H, s, font_path, image=image, quality=quality,
                        caption_delay=caption_delay)


def timeline_clips(clips, s):
    """画像の並びに、タイトル画面とエンディングを足した並びを返す。
    返り値: (並び, 画像の番号の並び)  ※タイトル等は番号 -1"""
    out, idx = [], []
    if s.title_text.strip() and clips:
        out.append(Clip(path=clips[0].path, duration=s.title_sec, caption=s.title_text, kind="title"))
        idx.append(-1)
    for i, c in enumerate(clips):
        out.append(c)
        idx.append(i)
    if s.ending_text.strip() and clips:
        out.append(Clip(path=clips[-1].path, duration=s.title_sec, caption=s.ending_text, kind="ending"))
        idx.append(-1)
    return out, idx


def find_index(t, clips, starts):
    """時刻 t に表示中の最初の番号。"""
    ends = [st + c.duration for st, c in zip(starts, clips)]
    return min(bisect.bisect_right(ends, t), len(clips) - 1)


def transition_kind(s, k):
    """k 番目の切り替え（k 枚目→k+1 枚目）に使う効果。"""
    if s.transition == "auto":
        return AUTO_TRANSITIONS[k % len(AUTO_TRANSITIONS)]
    return s.transition


def boundary_kind(clips, i, s):
    """i 番目から i+1 番目への切り替え方（画像ごとの指定があればそれ）。"""
    c = clips[i]
    if c.kind == "image" and c.transition:
        return c.transition
    return transition_kind(s, i)


def wipe_mask(W, H, e, reverse=False):
    """左から右へ広がる、ふちがぼやけたマスク（白い所に次の画像が出る）。"""
    feather = max(2, W // 12)
    pos = e * (W + feather) - feather
    m = Image.new("L", (W, H), 0)
    if pos > 0:
        m.paste(255, (0, 0, min(W, int(pos)), H))
    g = Image.linear_gradient("L").transpose(Image.Transpose.ROTATE_270).resize((feather, H))
    m.paste(g, (int(pos), 0))
    return ImageOps.mirror(m) if reverse else m


def apply_transition(fa, fb, a, kind):
    """前の画像 fa から次の画像 fb へ、進み具合 a (0〜1) で切り替える。"""
    W, H = fa.size
    a = min(max(a, 0.0), 1.0)
    e = ease(a)
    if kind == "cut":
        return fa if a < 0.5 else fb
    if kind in ("dip_black", "dip_white"):
        solid = Image.new("RGB", (W, H), (0, 0, 0) if kind == "dip_black" else (255, 255, 255))
        if a < 0.5:
            return Image.blend(fa, solid, ease(a * 2))
        return Image.blend(solid, fb, ease((a - 0.5) * 2))
    if kind.startswith("slide_"):
        out = Image.new("RGB", (W, H))
        dx, dy = round(W * e), round(H * e)
        if kind == "slide_left":
            out.paste(fa, (-dx, 0)); out.paste(fb, (W - dx, 0))
        elif kind == "slide_right":
            out.paste(fa, (dx, 0)); out.paste(fb, (dx - W, 0))
        elif kind == "slide_up":
            out.paste(fa, (0, -dy)); out.paste(fb, (0, H - dy))
        else:
            out.paste(fa, (0, dy)); out.paste(fb, (0, dy - H))
        return out
    if kind in ("wipe_lr", "wipe_rl"):
        return Image.composite(fb, fa, wipe_mask(W, H, e, kind == "wipe_rl"))
    if kind == "circle":
        sw, sh = max(2, W // 4), max(2, H // 4)
        m = Image.new("L", (sw, sh), 0)
        r = e * ((sw * sw + sh * sh) ** 0.5 / 2 + 4)
        ImageDraw.Draw(m).ellipse([sw / 2 - r, sh / 2 - r, sw / 2 + r, sh / 2 + r], fill=255)
        m = m.filter(ImageFilter.GaussianBlur(2)).resize((W, H), Image.Resampling.BILINEAR)
        return Image.composite(fb, fa, m)
    if kind == "pop_in":
        return _pop(fa, fb, a, grow=True)
    if kind == "shrink_out":
        return _pop(fb, fa, 1.0 - a, grow=False)
    if kind == "spin_in":
        return _spin_in(fa, fb, a)
    if kind in ("cover_left", "cover_up"):
        out = _dim(fa, 0.35 * e)
        if kind == "cover_left":
            x, y = round(W * (1 - e)), 0
            sh = Image.new("RGB", (max(1, W // 40), H), (0, 0, 0))
            out.paste(Image.blend(out.crop((max(0, x - sh.width), 0, max(1, x), H)).resize(sh.size), sh, 0.5),
                      (x - sh.width, 0))
        else:
            x, y = 0, round(H * (1 - e))
        out.paste(fb, (x, y))
        return out
    if kind == "wipe_diag":
        sw, sh_ = max(2, W // 4), max(2, H // 4)
        m = Image.new("L", (sw, sh_), 0)
        span = sw + sh_
        p0 = e * (span + 20) - 10
        ImageDraw.Draw(m).polygon([(0, 0), (p0, 0), (p0 - sh_, sh_), (0, sh_)], fill=255)
        m = m.filter(ImageFilter.GaussianBlur(2)).resize((W, H), Image.Resampling.BILINEAR)
        return Image.composite(fb, fa, m)
    if kind == "blinds":
        n = 8
        band = H / n
        m = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(m)
        for k in range(n):
            y0 = k * band
            d.rectangle([0, y0, W, y0 + band * e], fill=255)
        return Image.composite(fb, fa, m)
    if kind == "heart":
        sw, sh_ = max(2, W // 4), max(2, H // 4)
        m = Image.new("L", (sw, sh_), 0)
        r = e * max(sw, sh_) * 1.7
        cx, cy = sw / 2, sh_ / 2 + r * 0.15
        if r > 0.5:
            import math
            pts = []
            for k in range(80):
                t = 2 * math.pi * k / 80
                x = 16 * math.sin(t) ** 3
                y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
                pts.append((cx + x * r / 16, cy - y * r / 16))
            ImageDraw.Draw(m).polygon(pts, fill=255)
        m = m.filter(ImageFilter.GaussianBlur(1.5)).resize((W, H), Image.Resampling.BILINEAR)
        return Image.composite(fb, fa, m)
    if kind == "blur":
        k = 1.0 - abs(2 * a - 1)          # 真ん中でいちばんぼける
        sw, sh_ = max(2, W // 4), max(2, H // 4)
        mix = Image.blend(fa, fb, e).resize((sw, sh_), Image.Resampling.BILINEAR)
        if k > 0.01:
            mix = mix.filter(ImageFilter.GaussianBlur(6 * k))
        mix = mix.resize((W, H), Image.Resampling.BILINEAR)
        sharp = fa if a < 0.5 else fb
        return Image.blend(sharp, mix, min(1.0, k * 1.6))
    if kind == "pixelate":
        k = 1.0 - abs(2 * a - 1)
        src = fa if a < 0.5 else fb
        cell = max(1, int(1 + k * min(W, H) / 18))
        if cell <= 1:
            return src
        small = src.resize((max(1, W // cell), max(1, H // cell)), Image.Resampling.BILINEAR)
        return small.resize((W, H), Image.Resampling.NEAREST)
    if kind == "zoom":
        z = 1.0 + 0.35 * e
        w, h = W / z, H / z
        rect = ((W - w) / 2, (H - h) / 2, (W + w) / 2, (H + h) / 2)
        za = fa.transform((W, H), Image.Transform.EXTENT, rect, Image.Resampling.BILINEAR)
        return Image.blend(za, fb, e)
    return Image.blend(fa, fb, a)


def _dim(im, amount):
    if amount <= 0:
        return im.copy()
    return Image.blend(im, Image.new("RGB", im.size, (0, 0, 0)), min(1.0, amount))


def ease_out_back(p, k=1.4):
    """最後に少し行きすぎて、戻ってピタッと止まる動き。"""
    p = min(max(p, 0.0), 1.0) - 1
    return 1 + (k + 1) * p ** 3 + k * p ** 2


def pop_scale(a):
    """小さく出て → 大きくなり → 少し行きすぎて → ピタッと止まる、の大きさ。"""
    import math
    if a < 0.7:
        q = a / 0.7
        q = 4 * q ** 3 if q < 0.5 else 1 - (-2 * q + 2) ** 3 / 2     # ゆっくり→速く→ゆっくり
        return 0.08 + (1.06 - 0.08) * q
    q = (a - 0.7) / 0.3
    return 1.0 + 0.06 * (1 - q) * math.cos(q * math.pi * 1.5)


def _framed(img, w, h, border):
    """白いふち付きの写真（プリント写真のような見た目）を w×h で作る。"""
    pic = img.resize((max(1, w), max(1, h)), Image.Resampling.BILINEAR)
    if border < 1:
        return pic
    out = Image.new("RGB", (w + 2 * border, h + 2 * border), (255, 255, 255))
    out.paste(pic, (border, border))
    return out


def _pop(back, front, a, grow=True):
    """front の写真が画面の真ん中から小さく出てきて、大きくなって画面にピタッとはまる。"""
    W, H = back.size
    a = min(max(a, 0.0), 1.0)
    if a >= 1.0:
        return front.copy()
    if grow:
        sc = pop_scale(a)
    else:
        sc = 0.08 + 0.92 * ease(a)
    out = _dim(back, 0.45 * min(1.0, a * 1.5))
    w, h = max(2, round(W * sc)), max(2, round(H * sc))
    border = round(min(W, H) * 0.02 * max(0.0, 1.0 - max(0.0, a - 0.45) / 0.3)) if grow else \
        round(min(W, H) * 0.02 * max(0.0, 1.0 - a * 1.25))
    pic = _framed(front, w, h, border)
    pw, ph = pic.size
    x, y = (W - pw) // 2, (H - ph) // 2
    # 影
    off = max(2, round(min(W, H) * 0.012 * (1 - a)))
    if off > 2 and sc < 0.98:
        shadow = Image.new("L", (W, H), 0)
        ImageDraw.Draw(shadow).rectangle([x + off, y + off, x + pw + off, y + ph + off], fill=110)
        shadow = shadow.resize((max(1, W // 8), max(1, H // 8))).filter(ImageFilter.GaussianBlur(2)).resize((W, H))
        out = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), out, shadow)
    alpha = min(1.0, a / 0.12) if grow else 1.0
    if alpha < 1.0:
        region = out.crop((max(0, x), max(0, y), min(W, x + pw), min(H, y + ph)))
        pic = pic.crop((max(0, -x), max(0, -y), max(0, -x) + region.width, max(0, -y) + region.height))
        out.paste(Image.blend(region, pic, alpha), (max(0, x), max(0, y)))
    else:
        out.paste(pic, (x, y))
    return out


def _spin_in(back, front, a):
    """front の写真がくるっと回りながら大きくなって登場する。"""
    W, H = back.size
    a = min(max(a, 0.0), 1.0)
    if a >= 1.0:
        return front.copy()
    e = ease(a)
    sc = 0.1 + 0.9 * e
    angle = -360 * (1 - e)
    out = _dim(back, 0.4 * e)
    w, h = max(2, round(W * sc)), max(2, round(H * sc))
    border = round(min(W, H) * 0.02 * max(0.0, 1.0 - a * 1.2))
    pic = _framed(front, w, h, border).convert("RGBA")
    if abs(angle) > 0.2:
        pic = pic.rotate(angle, resample=Image.Resampling.BILINEAR, expand=True)
    x, y = (W - pic.width) // 2, (H - pic.height) // 2
    out.paste(pic, (x, y), pic)
    return out


def compose_frame(t, i, clips, starts, T, get, s):
    """時刻 t の1コマを作る（i は表示中の最初の番号）。"""
    frame = get(i).frame((t - starts[i]) / clips[i].duration)
    j = i + 1
    if T > 0 and j < len(clips) and t >= starts[j]:
        fj = get(j).frame((t - starts[j]) / clips[j].duration)
        frame = apply_transition(frame, fj, (t - starts[j]) / T, boundary_kind(clips, i, s))
    return frame


def build_timeline(clips, s):
    T = 0.0
    if len(clips) > 1 and any(boundary_kind(clips, i, s) != "cut" for i in range(len(clips) - 1)):
        T = min(s.transition_sec, min(c.duration for c in clips) * 0.5)
    starts, t = [], 0.0
    for c in clips:
        starts.append(t)
        t += c.duration - T
    return starts, T, t + T


def make_credit(text, W, H, font_path):
    """右上に小さく出すクレジット。"""
    size = max(10, int(min(W, H) * 0.03))
    try:
        font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    tw = int(d.textlength(text, font=font))
    pad = max(4, size // 3)
    ov = Image.new("RGBA", (tw + pad * 2, size + pad * 2), (0, 0, 0, 110))
    ImageDraw.Draw(ov).text((pad, pad - size * 0.1), text, font=font, fill=(255, 255, 255, 235))
    m = int(min(W, H) * 0.03)
    return ov, (W - ov.width - m, m)


# ---- ナレーション（VOICEVOX）

def voice_cache_dir():
    d = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "tsumugi-mado", "voices")
    os.makedirs(d, exist_ok=True)
    return d


def _http(method, path, params=None, body=None, timeout=60):
    import urllib.parse
    import urllib.request
    url = VOICEVOX_URL + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def voicevox_speakers(timeout=2):
    """VOICEVOXの話者一覧 [(キャラ名, スタイル名, id)]。つながらなければ None。"""
    try:
        data = json.loads(_http("GET", "/speakers", timeout=timeout))
    except Exception:
        return None
    out = []
    for sp in data:
        for st in sp.get("styles", []):
            out.append((sp.get("name", ""), st.get("name", ""), int(st.get("id", 0))))
    return out


def voicevox_synth(text, speaker, speed=1.0):
    """文を読み上げた WAV ファイルの場所を返す（同じ文は作り直さない）。"""
    import hashlib
    key = hashlib.sha1(f"{speaker}|{speed:.2f}|{text}".encode("utf-8")).hexdigest()[:20]
    path = os.path.join(voice_cache_dir(), key + ".wav")
    if os.path.exists(path) and os.path.getsize(path) > 44:
        return path
    try:
        q = json.loads(_http("POST", "/audio_query", {"text": text, "speaker": speaker}))
        q["speedScale"] = float(speed)
        wav = _http("POST", "/synthesis", {"speaker": speaker}, body=q, timeout=120)
    except Exception as e:
        raise RuntimeError(
            "VOICEVOX につながりませんでした。\nVOICEVOX のアプリ（またはエンジン）を起動してから、もう一度ためしてください。"
            f"\n\n（くわしく：{e}）")
    tmp = path + ".part"
    with open(tmp, "wb") as fp:
        fp.write(wav)
    os.replace(tmp, path)
    return path


def wav_length(path):
    import wave
    try:
        with wave.open(path, "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return audio_duration(path) or 0.0


def make_voices(clips, s, progress=None):
    """ナレーションのある画像について {画像の番号: (WAVの場所, 長さ)} を作る。"""
    out = {}
    todo = [(i, c) for i, c in enumerate(clips) if c.narration.strip()]
    for n, (i, c) in enumerate(todo):
        if progress:
            progress(n, len(todo))
        pth = voicevox_synth(c.narration.strip(), s.voice_speaker, s.voice_speed)
        out[i] = (pth, wav_length(pth))
    return out


def mix_audio(clips, s, voices, out_path):
    """BGMとナレーションを混ぜた音声ファイルを作る。声の間はBGMを小さくする。
    音が何もなければ False を返す。"""
    if not s.bgm and not voices:
        return False
    tl = Timeline(clips, s, 16, 16, None)
    args = [shutil.which("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error"]
    filters = []
    idx = 0
    if s.bgm:
        args += ["-stream_loop", "-1", "-i", s.bgm]
        vol = max(0, s.bgm_volume) / 100.0
        fade_st = max(0.0, tl.total - 2.0)
        filters.append(f"[0:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol:.2f},"
                       f"afade=t=in:d=0.5,afade=t=out:st={fade_st:.3f}:d=2[bg]")
        idx = 1
    labels = []
    vv = max(0, s.voice_volume) / 100.0
    for i, (pth, _) in sorted(voices.items()):
        k = tl.index.index(i)
        ms = int(max(0.0, tl.voice_start(k)) * 1000)
        args += ["-i", pth]
        filters.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,"
                       f"adelay={ms}|{ms},volume={vv:.2f}[v{idx}]")
        labels.append(f"[v{idx}]")
        idx += 1
    if labels:
        if len(labels) > 1:
            filters.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=longest[voice]")
        else:
            filters.append(labels[0] + "anull[voice]")
    if s.bgm and labels:
        filters.append("[voice]asplit=2[vo][sc]")
        filters.append("[bg][sc]sidechaincompress=threshold=0.05:ratio=3:attack=20:release=600[bgd]")
        filters.append("[bgd][vo]amix=inputs=2:normalize=0:duration=first[mix]")
        last = "[mix]"
    elif s.bgm:
        last = "[bg]"
    else:
        last = "[voice]"
    filters.append(f"{last}apad[out]")
    args += ["-filter_complex", ";".join(filters), "-map", "[out]", "-t", f"{tl.total:.3f}",
             "-ar", "48000", "-ac", "2", out_path]
    r = subprocess.run(args, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("音声を作るときにエラーが出ました:\n" + r.stderr.decode("utf-8", "replace")[-1500:])
    return True


def narration_needs(clips, s, voices):
    """声が入りきらない画像 {画像の番号: 必要な秒数}。"""
    tl = Timeline(clips, s, 16, 16, None)
    need = {}
    for i, (_, L) in voices.items():
        k = tl.index.index(i)
        t_in = tl.T if k > 0 else 0.0
        t_out = tl.T if k < len(tl.clips) - 1 else 0.0
        req = t_in + VOICE_LEAD + L + VOICE_TAIL + t_out
        if clips[i].duration < req - 0.01:
            need[i] = round(req + 0.05, 1)
    return need


class Timeline:
    """動画全体（タイトル・画像・エンディング）の時間割り。プレビューと書き出しで共通。"""

    def __init__(self, clips, s, W, H, font_path, image_source=None, quality=QUALITY):
        self.s, self.W, self.H, self.font_path = s, W, H, font_path
        self.clips, self.index = timeline_clips(clips, s)
        self.starts, self.T, self.total = build_timeline(self.clips, s) if self.clips else ([], 0.0, 0.0)
        self.edge = min(0.7, self.total / 4) if s.fade_edges else 0.0
        self.image_source = image_source      # プレビュー用：縮小画像を返す関数
        self.quality = quality
        self.cache = {}
        self.black = Image.new("RGB", (W, H), (0, 0, 0))
        self.credit = None
        self.credit_from = self.total
        if s.voice_credit and any(c.narration.strip() for c in clips):
            self.credit = make_credit(f"VOICEVOX:{s.voice_char}", W, H, font_path)
            img_ks = [k for k, i in enumerate(self.index) if i >= 0]
            self.credit_from = self.starts[img_ks[-1]] if img_ks else 0.0

    def get(self, k):
        if k not in self.cache:
            c = self.clips[k]
            img = self.image_source(c.path) if (self.image_source and c.path) else None
            self.cache[k] = make_renderer(c, max(0, self.index[k]), self.W, self.H, self.s,
                                          self.font_path, image=img, quality=self.quality,
                                          caption_delay=self.T if k > 0 else 0.0)
        return self.cache[k]

    def voice_start(self, k):
        """k 番目のナレーションを話し始める時刻。"""
        return self.starts[k] + (self.T if k > 0 else 0.0) + VOICE_LEAD

    def frame(self, t, fps=30):
        t = min(max(t, 0.0), max(0.0, self.total - 1e-6))
        i = find_index(t, self.clips, self.starts)
        for k in [k for k in self.cache if k < i - 1]:
            del self.cache[k]
        frame = compose_frame(t, i, self.clips, self.starts, self.T, self.get, self.s)
        if self.credit and t >= self.credit_from:
            ov, pos = self.credit
            frame.paste(ov, pos, ov)
        if self.edge > 0:
            a = min(1.0, t / self.edge, (self.total - t - 1.0 / fps) / self.edge)
            if a < 1.0:
                frame = Image.blend(self.black, frame, max(0.0, a))
        return frame


# ---- 書き出し（CPUのコアを複数使って区間ごとに並行して作る）

_worker_cancel = None
_worker_counter = None


def _init_worker(cancel, counter):
    global _worker_cancel, _worker_counter
    _worker_cancel, _worker_counter = cancel, counter


def render_segment(clip_dicts, settings_dict, f0, f1, out_path, threads):
    """f0〜f1-1 コマ目を描いて、音なしの動画ファイルにする（別プロセスで動く）。"""
    s = Settings.from_dict(settings_dict)
    clips = [Clip(**d) for d in clip_dicts]
    tl = Timeline(clips, s, s.width, s.height, find_font())
    cmd = [shutil.which("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{s.width}x{s.height}", "-r", str(s.fps), "-i", "-",
           "-an", "-c:v", "libx264"] + QUALITY_ARGS.get(s.quality, QUALITY_ARGS["normal"]) + \
          ["-threads", str(threads), "-pix_fmt", "yuv420p", "-f", "mp4", out_path]
    log = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=log)
    done = 0
    try:
        for f in range(f0, f1):
            if _worker_cancel is not None and _worker_cancel.is_set():
                raise InterruptedError()
            proc.stdin.write(tl.frame(f / s.fps, s.fps).tobytes())
            done += 1
            if done % 5 == 0 and _worker_counter is not None:
                with _worker_counter.get_lock():
                    _worker_counter.value += 5
                done = 0
        proc.stdin.close()
        if proc.wait() != 0:
            log.seek(0)
            raise RuntimeError(log.read().decode("utf-8", "replace")[-1500:])
    except BaseException:
        try:
            proc.stdin.close()
        except Exception:
            pass
        proc.kill()
        proc.wait()
        raise
    finally:
        log.close()
    if done and _worker_counter is not None:
        with _worker_counter.get_lock():
            _worker_counter.value += done
    return out_path


def default_workers():
    n = os.cpu_count() or 2
    return max(1, min(8, n // 2))


def export_video(clips, s, out_path, progress_cb=None, is_cancelled=lambda: False, workers=None):
    """動画を書き出す本体（GUIなしでも使える）。"""
    voices = make_voices(clips, s) if any(c.narration.strip() for c in clips) else {}
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg が見つかりません。\nsudo apt install ffmpeg でインストールしてください。")
    if not clips:
        raise RuntimeError("画像がありません。")
    tclips, _ = timeline_clips(clips, s)
    _, _, total = build_timeline(tclips, s)
    fps = s.fps
    nframes = max(1, int(round(total * fps)))
    workers = workers or default_workers()
    # 短い動画は分けない。1区間は最低2秒分
    nseg = max(1, min(workers * 2, nframes // (fps * 2)))
    bounds = [round(nframes * k / nseg) for k in range(nseg + 1)]
    threads = max(1, (os.cpu_count() or 2) // max(1, min(workers, nseg)))

    tmpdir = tempfile.mkdtemp(prefix="tsumugi_")
    ctx = multiprocessing.get_context("spawn")
    cancel = ctx.Event()
    counter = ctx.Value("i", 0)
    clip_dicts = [asdict(c) for c in clips]
    sd = asdict(s)
    seg_paths = [os.path.join(tmpdir, f"seg{k:03d}.mp4") for k in range(nseg)]
    t0 = time.time()
    try:
        with ProcessPoolExecutor(max_workers=min(workers, nseg), mp_context=ctx,
                                 initializer=_init_worker, initargs=(cancel, counter)) as ex:
            futs = [ex.submit(render_segment, clip_dicts, sd, bounds[k], bounds[k + 1], seg_paths[k], threads)
                    for k in range(nseg)]
            while True:
                if is_cancelled():
                    cancel.set()
                    for fu in futs:
                        fu.cancel()
                    raise InterruptedError()
                finished = all(fu.done() for fu in futs)
                for fu in futs:
                    if fu.done() and not fu.cancelled() and fu.exception() is not None:
                        cancel.set()
                        e = fu.exception()
                        if isinstance(e, InterruptedError):
                            raise e
                        raise RuntimeError(f"動画を作る途中でエラーが出ました:\n{e}")
                if progress_cb:
                    doneF = min(counter.value, nframes)
                    el = time.time() - t0
                    remain = el / doneF * (nframes - doneF) if doneF > 0 else 0.0
                    progress_cb(min(99, int(doneF * 100 / nframes)), remain)
                if finished:
                    break
                time.sleep(0.2)

        # 区間をつなげて、BGMを付ける
        lst = os.path.join(tmpdir, "list.txt")
        with open(lst, "w", encoding="utf-8") as fp:
            for pth in seg_paths:
                fp.write("file '" + pth.replace("'", "'\\''") + "'\n")
        mixed = os.path.join(tmpdir, "audio.wav")
        has_audio = mix_audio(clips, s, voices or {}, mixed)
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst]
        if has_audio:
            cmd += ["-i", mixed, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
        cmd += ["-c:v", "copy", "-t", f"{total:.3f}", "-movflags", "+faststart", out_path]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg でエラーが出ました:\n" + r.stderr.decode("utf-8", "replace")[-1500:])
        if progress_cb:
            progress_cb(100, 0.0)
    except BaseException:
        if os.path.exists(out_path):
            try:
                os.remove(out_path)
            except Exception:
                pass
        raise
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return total


# ---------------------------------------------------------------- GUI 部品

def photo_datetime(path):
    """写真の撮影日時。返り値 (日時, 撮影日時が写真に記録されていたか)。"""
    try:
        with Image.open(path) as im:
            ex = im.getexif()
            v = ex.get_ifd(0x8769).get(36867) or ex.get_ifd(0x8769).get(36868) or ex.get(306)
        if v:
            v = v.strip().replace("\x00", "")
            return datetime.strptime(v[:19], "%Y:%m:%d %H:%M:%S"), True
    except Exception:
        pass
    try:
        return datetime.fromtimestamp(os.path.getmtime(path)), False
    except Exception:
        return datetime(1970, 1, 1), False


WEEKDAYS = "月火水木金土日"
DATE_FORMATS = [
    ("2026年8月12日", lambda d: f"{d.year}年{d.month}月{d.day}日"),
    ("2026年8月12日（水）", lambda d: f"{d.year}年{d.month}月{d.day}日（{WEEKDAYS[d.weekday()]}）"),
    ("2026/8/12", lambda d: f"{d.year}/{d.month}/{d.day}"),
    ("8月12日", lambda d: f"{d.month}月{d.day}日"),
]


_AUDIO_CHECK = """
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices
app = QGuiApplication([])
o = QAudioOutput()
print("OK" if QMediaDevices.audioOutputs() else "NODEV")
"""


def audio_works():
    """音を鳴らせる環境か、別のプロセスで安全に確かめる（失敗してもアプリは落ちない）。"""
    if not HAS_AUDIO:
        return False
    try:
        r = subprocess.run([sys.executable, "-c", _AUDIO_CHECK], capture_output=True, text=True, timeout=10)
        return r.returncode == 0 and "OK" in r.stdout
    except Exception:
        return False


def audio_duration(path):
    """音声ファイルの長さ（秒）。分からなければ None。"""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                              "-of", "default=nw=1:nk=1", path],
                             capture_output=True, text=True, timeout=15).stdout.strip()
        return float(out)
    except Exception:
        return None


def scrolled(widget):
    """中身が収まらないときにスクロールできるようにする。"""
    sa = QScrollArea()
    sa.setWidget(widget)
    sa.setWidgetResizable(True)
    sa.setFrameShape(QScrollArea.Shape.NoFrame)
    return sa


def pil_to_pixmap(im):
    im = im.convert("RGB")
    qimg = QImage(im.tobytes(), im.width, im.height, im.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


def fmt_time(sec):
    sec = int(round(sec))
    return f"{sec // 60}分{sec % 60:02d}秒"


class ExportWorker(QThread):
    progress = Signal(int, float)
    done = Signal(str, float)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, clips, settings, out_path):
        super().__init__()
        self.clips, self.settings, self.out_path = clips, settings, out_path
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            total = export_video(self.clips, self.settings, self.out_path,
                                 lambda p, r: self.progress.emit(p, r), lambda: self._cancel)
            self.done.emit(self.out_path, total)
        except InterruptedError:
            self.cancelled.emit()
        except Exception as e:
            self.failed.emit(str(e))


class ImageList(QListWidget):
    files_dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setIconSize(QSize(112, 70))
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAcceptDrops(True)
        self.setSpacing(2)

    def _external(self, e):
        return e.mimeData().hasUrls() and e.source() is not self

    def dragEnterEvent(self, e):
        if self._external(e):
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if self._external(e):
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if self._external(e):
            self.files_dropped.emit([u.toLocalFile() for u in e.mimeData().urls()])
            e.acceptProposedAction()
        else:
            super().dropEvent(e)


# ---------------------------------------------------------------- メイン画面

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{VERSION}")
        self.resize(1200, 780)
        self.font_path = find_font()
        self.worker = None
        self.preview_images = {}
        self.play_fn = None
        self.play_start = 0.0
        self.play_t0 = self.play_t1 = 0.0
        self.play_full = False
        self.full_tl = None
        self.full_sig = None
        self.player = None
        self.audio_out = None
        self.audio_ok = None
        self.thumb_cache = {}
        self.undo_stack, self.redo_stack = [], []
        self._last_state = None
        self._restoring = False
        self.snap_timer = QTimer(self, singleShot=True, interval=400)
        self.snap_timer.timeout.connect(self._snapshot)
        self.mix_dir = tempfile.mkdtemp(prefix="tsumugi_preview_")
        self.mix_cache = (None, None)

        self.preview_timer = QTimer(self, singleShot=True, interval=150)
        self.preview_timer.timeout.connect(self.update_preview)
        self.play_timer = QTimer(self, interval=50)
        self.play_timer.timeout.connect(self._play_step)

        self.prefs = QSettings("kenjiiida", "tsumugi-mado")
        self.dirty = False
        self.project_path = None
        self.bgm_len = None

        self._build_ui()
        self._build_menu()
        self.on_bgm_changed("")
        self.load_prefs()
        self.update_total()
        self._watch_changes()
        self.set_clean()
        self._reset_history()

    # ---- 画面づくり
    def _build_ui(self):
        split = QSplitter()
        self.setCentralWidget(split)

        # 左：画像リスト
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(QLabel("画像（ドラッグで並べ替え／ファイルやフォルダをここにドロップで追加）"))
        self.list = ImageList()
        self.list.files_dropped.connect(self.add_files)
        self.list.itemSelectionChanged.connect(self.on_selection_changed)
        self.list.model().rowsMoved.connect(lambda *a: (self.schedule_preview(), self.update_total()))
        lv.addWidget(self.list)
        row = QHBoxLayout()
        for text, fn in [("＋ 画像を追加", self.choose_files), ("削除", self.remove_selected),
                         ("↑", lambda: self.move_selected(-1)), ("↓", lambda: self.move_selected(1)),
                         ("名前順", self.sort_by_name), ("撮影日順", self.sort_by_date)]:
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lv.addLayout(row)
        split.addWidget(left)

        # 右：プレビューと設定
        right = QWidget()
        rv = QVBoxLayout(right)
        self.preview = QLabel("画像を追加するとここに表示されます")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(400, 225)
        self.preview.setStyleSheet("background:#111; color:#aaa;")
        rv.addWidget(self.preview, 1)
        prow = QHBoxLayout()
        self.play_btn = QPushButton("▶ 動きを確認")
        self.play_btn.clicked.connect(self.toggle_play)
        self.play_trans_btn = QPushButton("▶ 切り替えを確認")
        self.play_trans_btn.setToolTip("選んだ画像から次の画像への切り替えを再生します")
        self.play_trans_btn.clicked.connect(self.toggle_play_transition)
        prow.addWidget(self.play_btn)
        prow.addWidget(self.play_trans_btn)
        rv.addLayout(prow)
        frow = QHBoxLayout()
        self.full_btn = QPushButton("▶ 全体を再生")
        self.full_btn.setToolTip("タイトルからエンディングまで、BGMといっしょに通して再生します")
        self.full_btn.clicked.connect(self.toggle_full_play)
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setRange(0, 1000)
        self.seek.valueChanged.connect(self.on_seek_changed)
        self.seek.sliderReleased.connect(self.on_seek_released)
        self.time_label = QLabel("0:00 / 0:00")
        self.time_label.setMinimumWidth(96)
        frow.addWidget(self.full_btn)
        frow.addWidget(self.seek, 1)
        frow.addWidget(self.time_label)
        rv.addLayout(frow)

        g1 = QGroupBox("選んだ画像の設定（複数選んで一度に変更もできます）")
        f1 = QFormLayout(g1)
        self.dur = QDoubleSpinBox()
        self.dur.setRange(1.0, 60.0)
        self.dur.setSingleStep(0.5)
        self.dur.setSuffix(" 秒")
        self.dur.setValue(4.0)
        self.dur.valueChanged.connect(self.on_clip_edit)
        self.motion = QComboBox()
        for label, key in MOTIONS:
            self.motion.addItem(label, key)
        self.motion.currentIndexChanged.connect(self.on_clip_edit)
        self.caption = QLineEdit()
        self.caption.setPlaceholderText("字幕（空なら表示しない。「／」で改行）")
        self.caption.textChanged.connect(self.on_clip_edit)
        apply_all = QPushButton("この秒数と動きを全部の画像に適用")
        apply_all.clicked.connect(self.apply_all)
        self.clip_trans = QComboBox()
        self.clip_trans.addItem("全体の設定に合わせる", "")
        for label, key in TRANSITIONS:
            if key != "auto":
                self.clip_trans.addItem(label, key)
        self.clip_trans.setMaxVisibleItems(len(TRANSITIONS) + 1)
        self.clip_trans.setToolTip("この画像から次の画像へ切り替わるときの効果")
        self.clip_trans.currentIndexChanged.connect(self.on_clip_edit)
        self.narration = QLineEdit()
        self.narration.setPlaceholderText("ずんだもんが読み上げるセリフ（空なら読まない）")
        self.narration.textChanged.connect(self.on_clip_edit)
        self.listen_btn = QPushButton("▶ 声を聞く")
        self.listen_btn.clicked.connect(self.play_voice)
        nrow = QHBoxLayout()
        nrow.addWidget(self.narration, 1)
        nrow.addWidget(self.listen_btn)
        f1.addRow("表示する長さ", self.dur)
        f1.addRow("動き", self.motion)
        f1.addRow("次への切り替え", self.clip_trans)
        f1.addRow("字幕", self.caption)
        f1.addRow("ナレーション", nrow)
        f1.addRow(apply_all)
        self.date_btn = QPushButton("📅 撮影日を字幕に入れる")
        dm = QMenu(self.date_btn)
        for label, fn in DATE_FORMATS:
            dm.addAction(f"「{label}」の形で入れる", lambda fn=fn: self.date_captions(fn))
        self.date_btn.setMenu(dm)
        f1.addRow(self.date_btn)
        rv.addWidget(g1)

        tabs = QTabWidget()
        # 動画タブ
        tv = QWidget()
        f2 = QFormLayout(tv)
        self.res = QComboBox()
        for label, w, h in RESOLUTIONS:
            self.res.addItem(label, (w, h))
        self.fps = QComboBox()
        for label, v in FPS_CHOICES:
            self.fps.addItem(label, v)
        self.quality = QComboBox()
        for label, key in QUALITIES:
            self.quality.addItem(label, key)
        self.trans = QComboBox()
        for label, key in TRANSITIONS:
            self.trans.addItem(label, key)
        self.trans_sec = QDoubleSpinBox()
        self.trans_sec.setRange(0.2, 3.0)
        self.trans_sec.setSingleStep(0.1)
        self.trans_sec.setValue(1.0)
        self.trans_sec.setSuffix(" 秒")
        self.bg = QComboBox()
        for label, key in BACKGROUNDS:
            self.bg.addItem(label, key)
        self.fade_edges = QCheckBox("最初と最後を黒からフェード")
        self.fade_edges.setChecked(True)
        f2.addRow("画面サイズ", self.res)
        f2.addRow("なめらかさ", self.fps)
        f2.addRow("画質", self.quality)
        f2.addRow("切り替え方", self.trans)
        f2.addRow("切り替えの長さ", self.trans_sec)
        f2.addRow("余白の背景", self.bg)
        f2.addRow("", self.fade_edges)
        tabs.addTab(scrolled(tv), "動画")

        # 字幕タブ
        tc = QWidget()
        f3 = QFormLayout(tc)
        self.cap_pos = QComboBox()
        for label, key in CAPTION_POSITIONS:
            self.cap_pos.addItem(label, key)
        self.cap_size = QComboBox()
        for label, v in CAPTION_SIZES:
            self.cap_size.addItem(label, v)
        self.cap_size.setCurrentIndex(1)
        self.cap_style = QComboBox()
        for label, key in CAPTION_STYLES:
            self.cap_style.addItem(label, key)
        f3.addRow("位置", self.cap_pos)
        f3.addRow("大きさ", self.cap_size)
        f3.addRow("見た目", self.cap_style)
        self.cap_anim = QComboBox()
        for label, key in CAPTION_ANIMS:
            self.cap_anim.addItem(label, key)
        f3.addRow("出方", self.cap_anim)
        note = QLabel("字幕の文字は、上の「選んだ画像の設定」で画像ごとに入力します。")
        note.setWordWrap(True)
        f3.addRow(note)
        tabs.addTab(scrolled(tc), "字幕")

        # BGMタブ
        tb = QWidget()
        f4 = QFormLayout(tb)
        bgm_row = QHBoxLayout()
        self.bgm = QLineEdit()
        self.bgm.setReadOnly(True)
        self.bgm.setPlaceholderText("なし")
        b1 = QPushButton("選ぶ…")
        b1.clicked.connect(self.choose_bgm)
        b2 = QPushButton("外す")
        b2.clicked.connect(lambda: self.bgm.clear())
        bgm_row.addWidget(self.bgm, 1)
        bgm_row.addWidget(b1)
        bgm_row.addWidget(b2)
        vol_row = QHBoxLayout()
        self.bgm_vol = QSlider(Qt.Orientation.Horizontal)
        self.bgm_vol.setRange(0, 200)
        self.bgm_vol.setSingleStep(5)
        self.bgm_vol.setPageStep(10)
        self.bgm_vol.setValue(100)
        self.bgm_vol_label = QLabel("100%")
        self.bgm_vol_label.setMinimumWidth(48)
        self.bgm_vol.valueChanged.connect(lambda v: self.bgm_vol_label.setText(f"{v}%"))
        vol_row.addWidget(self.bgm_vol, 1)
        vol_row.addWidget(self.bgm_vol_label)
        self.fit_btn = QPushButton("♪ 動画の長さを曲に合わせる")
        self.fit_btn.setToolTip("曲の長さちょうどで終わるように、全部の画像の表示秒数をそろえます")
        self.fit_btn.clicked.connect(self.fit_to_bgm)
        self.bgm_len_label = QLabel("")
        f4.addRow("曲", bgm_row)
        f4.addRow("音量", vol_row)
        f4.addRow(self.fit_btn)
        f4.addRow(self.bgm_len_label)
        self.bgm.textChanged.connect(self.on_bgm_changed)
        tabs.addTab(scrolled(tb), "BGM")

        # タイトルタブ
        tt = QWidget()
        f5 = QFormLayout(tt)
        self.title_text = QLineEdit()
        self.title_text.setPlaceholderText("例：夏の思い出／2026年8月（空なら入れない。「／」で改行）")
        self.ending_text = QLineEdit()
        self.ending_text.setPlaceholderText("例：おわり（空なら入れない）")
        self.title_sec = QDoubleSpinBox()
        self.title_sec.setRange(1.0, 15.0)
        self.title_sec.setSingleStep(0.5)
        self.title_sec.setValue(3.0)
        self.title_sec.setSuffix(" 秒")
        self.title_bg = QComboBox()
        for label, key in TITLE_BACKGROUNDS:
            self.title_bg.addItem(label, key)
        f5.addRow("タイトル", self.title_text)
        f5.addRow("エンディング", self.ending_text)
        f5.addRow("表示する長さ", self.title_sec)
        f5.addRow("背景", self.title_bg)
        tnote = QLabel("「写真をぼかして使う」は、タイトルに最初の写真、エンディングに最後の写真を使います。")
        tnote.setWordWrap(True)
        f5.addRow(tnote)
        self.title_text.textChanged.connect(lambda *_: self.show_title_preview("title"))
        self.ending_text.textChanged.connect(lambda *_: self.show_title_preview("ending"))
        self.title_bg.currentIndexChanged.connect(lambda *_: self.show_title_preview(None))
        for w in (self.title_text, self.ending_text):
            w.textChanged.connect(self.update_total)
        self.title_sec.valueChanged.connect(self.update_total)
        tabs.addTab(scrolled(tt), "タイトル")

        # ナレーションタブ
        tn = QWidget()
        f6 = QFormLayout(tn)
        vrow = QHBoxLayout()
        self.vv_status = QLabel("VOICEVOX：まだ確かめていません")
        self.vv_status.setWordWrap(True)
        vv_check = QPushButton("つながるか確かめる")
        vv_check.clicked.connect(lambda: self.refresh_speakers(quiet=False))
        vrow.addWidget(self.vv_status, 1)
        vrow.addWidget(vv_check)
        self.speaker = QComboBox()
        self.speaker.addItem("ずんだもん（ノーマル）", (3, "ずんだもん", "ノーマル"))
        self.speaker.setMaxVisibleItems(20)
        self.voice_speed = QDoubleSpinBox()
        self.voice_speed.setRange(0.5, 2.0)
        self.voice_speed.setSingleStep(0.1)
        self.voice_speed.setValue(1.0)
        self.voice_speed.setSuffix(" 倍")
        vvol_row = QHBoxLayout()
        self.voice_vol = QSlider(Qt.Orientation.Horizontal)
        self.voice_vol.setRange(0, 200)
        self.voice_vol.setValue(100)
        self.voice_vol_label = QLabel("100%")
        self.voice_vol_label.setMinimumWidth(48)
        self.voice_vol.valueChanged.connect(lambda v: self.voice_vol_label.setText(f"{v}%"))
        vvol_row.addWidget(self.voice_vol, 1)
        vvol_row.addWidget(self.voice_vol_label)
        self.narr_cap = QCheckBox("字幕が空の画像は、セリフを字幕にも出す")
        self.narr_cap.setChecked(True)
        self.voice_credit_cb = QCheckBox("最後の画像に「VOICEVOX:キャラ名」のクレジットを小さく出す")
        self.voice_credit_cb.setChecked(True)
        fitv = QPushButton("🗣 声を作って、表示秒数を声に合わせる")
        fitv.clicked.connect(self.fit_to_voices)
        f6.addRow(vrow)
        f6.addRow("話者", self.speaker)
        f6.addRow("話す速さ", self.voice_speed)
        f6.addRow("声の音量", vvol_row)
        f6.addRow(self.narr_cap)
        f6.addRow(self.voice_credit_cb)
        f6.addRow(fitv)
        nnote = QLabel("先に VOICEVOX を起動しておいてください。セリフは画像ごとに「ナレーション」へ入れます。"
                       "声の間は BGM が自動で少し小さくなります。VOICEVOX の声を使った動画にはクレジット表記が必要です。")
        nnote.setWordWrap(True)
        f6.addRow(nnote)
        for w in (self.narr_cap, self.voice_credit_cb):
            w.toggled.connect(self.schedule_preview)
        self.speaker.currentIndexChanged.connect(self.schedule_preview)
        tabs.addTab(scrolled(tn), "ナレーション")
        self.speakers_loaded = False
        tabs.currentChanged.connect(
            lambda i: (not self.speakers_loaded and tabs.tabText(i) == "ナレーション")
            and self.refresh_speakers(quiet=True))
        rv.addWidget(tabs)

        for w in (self.res, self.bg, self.cap_pos, self.cap_size, self.cap_style):
            w.currentIndexChanged.connect(self.schedule_preview)
        self.tabs = tabs
        tabs.setMinimumHeight(280)
        self.trans.currentIndexChanged.connect(self.update_total)
        self.trans.setMaxVisibleItems(len(TRANSITIONS))
        self.trans_sec.valueChanged.connect(self.update_total)

        self.total_label = QLabel()
        rv.addWidget(self.total_label)
        er = QHBoxLayout()
        self.export_btn = QPushButton("🎬 動画を書き出す")
        self.export_btn.setMinimumHeight(40)
        self.export_btn.clicked.connect(self.export)
        self.cancel_btn = QPushButton("中止")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_export)
        er.addWidget(self.export_btn, 1)
        er.addWidget(self.cancel_btn)
        rv.addLayout(er)
        self.progress = QProgressBar()
        self.progress.setValue(0)
        rv.addWidget(self.progress)
        self.status = QLabel("")
        rv.addWidget(self.status)

        split.addWidget(right)
        split.setSizes([480, 720])
        self.editors = [self.dur, self.motion, self.caption, self.clip_trans, self.narration, self.listen_btn]
        self.set_editors_enabled(False)

    def _build_menu(self):
        m = self.menuBar().addMenu("ファイル")
        for text, fn, key in [("新しく作る", self.new_project, "Ctrl+N"),
                              ("画像を追加…", self.choose_files, "Ctrl+O"),
                              ("プロジェクトを開く…", self.open_project, "Ctrl+Shift+O"),
                              ("プロジェクトを保存", self.save_project, "Ctrl+S"),
                              ("名前を付けて保存…", self.save_project_as, "Ctrl+Shift+S"),
                              ("動画を書き出す…", self.export, "Ctrl+E"),
                              ("終了", self.close, "Ctrl+Q")]:
            a = QAction(text, self)
            a.setShortcut(key)
            a.triggered.connect(fn)
            m.addAction(a)
        em = self.menuBar().addMenu("編集")
        self.undo_act = QAction("元に戻す", self)
        self.undo_act.setShortcuts(["Ctrl+Z"])
        self.undo_act.triggered.connect(self.undo)
        self.redo_act = QAction("やり直す", self)
        self.redo_act.setShortcuts(["Ctrl+Y", "Ctrl+Shift+Z"])
        self.redo_act.triggered.connect(self.redo)
        em.addAction(self.undo_act)
        em.addAction(self.redo_act)
        self._update_undo_actions()
        h = self.menuBar().addMenu("ヘルプ")
        a = QAction("このソフトについて", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, APP_NAME,
            f"<b>{APP_NAME}</b> v{VERSION}<br>写真やイラストからスライドショー動画を作ります。<br>"
            "動画の書き出しには ffmpeg を使っています。<br>License: MIT"))
        h.addAction(a)

    # ---- 画像リスト
    def _item_text(self, c):
        name = os.path.basename(c.path)
        sub = f"{c.duration:g}秒・{MOTION_LABEL.get(c.motion, c.motion)}"
        if c.transition:
            sub += f"・→{TRANSITION_LABEL.get(c.transition, c.transition)[:10]}"
        if c.caption:
            sub += f"・「{c.caption[:12]}」"
        if c.narration.strip():
            sub += f"・🗣{c.narration.strip()[:10]}"
        return f"{name}\n{sub}"

    def _thumb(self, path):
        if path in self.thumb_cache:
            return self.thumb_cache[path]
        try:
            im = load_image(path, (120, 120))
            im.thumbnail((224, 140))
            icon = QIcon(pil_to_pixmap(im))
        except Exception:
            icon = QIcon()
        self.thumb_cache[path] = icon
        return icon

    def _add_clip(self, c):
        it = QListWidgetItem(self._thumb(c.path), self._item_text(c))
        it.setData(Qt.ItemDataRole.UserRole, asdict(c))
        it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
        self.list.addItem(it)

    def add_files(self, paths):
        files = []
        for p in paths:
            if os.path.isdir(p):
                for n in sorted(os.listdir(p)):
                    files.append(os.path.join(p, n))
            else:
                files.append(p)
        files = [f for f in files if os.path.splitext(f)[1].lower() in IMAGE_EXTS]
        if not files:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for f in files:
                self._add_clip(Clip(path=f, duration=self.dur.value()))
                QApplication.processEvents()
        finally:
            QApplication.restoreOverrideCursor()
        if not self.list.selectedItems():
            self.list.setCurrentRow(0)
        self.update_total()

    def choose_files(self):
        exts = " ".join(f"*{e}" for e in sorted(IMAGE_EXTS))
        start = self.prefs.value("last_image_dir", os.path.expanduser("~/Pictures"))
        files, _ = QFileDialog.getOpenFileNames(self, "画像を選ぶ", start,
                                                f"画像 ({exts} {exts.upper()})")
        if files:
            self.prefs.setValue("last_image_dir", os.path.dirname(files[0]))
        self.add_files(files)

    def remove_selected(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self.update_total()
        self.schedule_preview()

    def move_selected(self, d):
        row = self.list.currentRow()
        new = row + d
        if row < 0 or not (0 <= new < self.list.count()):
            return
        it = self.list.takeItem(row)
        self.list.insertItem(new, it)
        self.list.setCurrentRow(new)

    def sort_by_name(self):
        clips = sorted(self.clips(), key=lambda c: os.path.basename(c.path).lower())
        self.list.clear()
        for c in clips:
            self._add_clip(c)
        self.update_total()

    def sort_by_date(self):
        clips = self.clips()
        if not clips:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            dated = [(photo_datetime(c.path), k, c) for k, c in enumerate(clips)]
        finally:
            QApplication.restoreOverrideCursor()
        dated.sort(key=lambda x: (x[0][0], x[1]))
        self.list.clear()
        for _, _, c in dated:
            self._add_clip(c)
        self.list.setCurrentRow(0)
        self.update_total()
        no_exif = sum(1 for (dt, ok), _, _ in dated if not ok)
        msg = "撮影日の順に並べました。"
        if no_exif:
            msg += f"\n（{no_exif} 枚は撮影日が記録されていなかったので、ファイルの日付を使いました）"
        self.status.setText(msg.replace("\n", " "))

    def date_captions(self, fmt):
        n = self.list.count()
        if n == 0:
            QMessageBox.information(self, APP_NAME, "先に画像を追加してください。")
            return
        items = [self.list.item(i) for i in range(n)]
        has_caption = [it for it in items if it.data(Qt.ItemDataRole.UserRole).get("caption", "").strip()]
        overwrite = True
        if has_caption:
            box = QMessageBox(self)
            box.setWindowTitle(APP_NAME)
            box.setText(f"{len(has_caption)} 枚には、すでに字幕があります。どうしますか？")
            b_empty = box.addButton("字幕が空の画像だけに入れる", QMessageBox.ButtonRole.AcceptRole)
            b_all = box.addButton("すべて日付に置き換える", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is b_empty:
                overwrite = False
            elif box.clickedButton() is not b_all:
                return
        no_exif = 0
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for it in items:
                d = it.data(Qt.ItemDataRole.UserRole)
                if d.get("caption", "").strip() and not overwrite:
                    continue
                dt, ok = photo_datetime(d["path"])
                no_exif += 0 if ok else 1
                d["caption"] = fmt(dt)
                it.setData(Qt.ItemDataRole.UserRole, d)
                it.setText(self._item_text(Clip(**d)))
        finally:
            QApplication.restoreOverrideCursor()
        self.on_selection_changed()
        if no_exif:
            QMessageBox.information(self, APP_NAME,
                                    f"{no_exif} 枚は撮影日が記録されていなかったので、ファイルの日付を入れました。")

    def clips(self):
        return [Clip(**self.list.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.list.count())]

    def settings(self):
        w, h = self.res.currentData()
        return Settings(width=w, height=h, fps=self.fps.currentData(),
                        transition=self.trans.currentData(), transition_sec=self.trans_sec.value(),
                        background=self.bg.currentData(), fade_edges=self.fade_edges.isChecked(),
                        bgm=self.bgm.text(), bgm_volume=self.bgm_vol.value(),
                        caption_pos=self.cap_pos.currentData(), caption_size=self.cap_size.currentData(),
                        caption_style=self.cap_style.currentData(), quality=self.quality.currentData(),
                        title_text=self.title_text.text(), ending_text=self.ending_text.text(),
                        title_sec=self.title_sec.value(), title_bg=self.title_bg.currentData(),
                        caption_anim=self.cap_anim.currentData(),
                        narration_caption=self.narr_cap.isChecked(),
                        voice_speaker=self.speaker.currentData()[0], voice_char=self.speaker.currentData()[1],
                        voice_style=self.speaker.currentData()[2], voice_speed=round(self.voice_speed.value(), 2),
                        voice_volume=self.voice_vol.value(), voice_credit=self.voice_credit_cb.isChecked())

    def apply_settings(self, s):
        """Settings の内容を画面に反映する。"""
        for combo, val in [(self.res, (s.width, s.height)), (self.fps, s.fps),
                           (self.trans, s.transition), (self.bg, s.background),
                           (self.cap_pos, s.caption_pos), (self.cap_size, s.caption_size),
                           (self.cap_style, s.caption_style), (self.quality, s.quality),
                           (self.title_bg, s.title_bg), (self.cap_anim, s.caption_anim)]:
            i = combo.findData(val)
            if i >= 0:
                combo.setCurrentIndex(i)
        self.trans_sec.setValue(s.transition_sec)
        self.fade_edges.setChecked(s.fade_edges)
        self.bgm.setText(s.bgm if s.bgm and os.path.exists(s.bgm) else "")
        self.bgm_vol.setValue(int(s.bgm_volume))
        self.title_text.setText(s.title_text)
        self.ending_text.setText(s.ending_text)
        self.title_sec.setValue(s.title_sec)
        self.narr_cap.setChecked(s.narration_caption)
        self.voice_credit_cb.setChecked(s.voice_credit)
        self.voice_speed.setValue(s.voice_speed)
        self.voice_vol.setValue(int(s.voice_volume))
        k = next((i for i in range(self.speaker.count()) if self.speaker.itemData(i)[0] == s.voice_speaker), -1)
        if k < 0:
            self.speaker.addItem(f"{s.voice_char}（{s.voice_style}）", (s.voice_speaker, s.voice_char, s.voice_style))
            k = self.speaker.count() - 1
        self.speaker.setCurrentIndex(k)

    # ---- 画像ごとの設定
    def set_editors_enabled(self, on):
        for w in self.editors:
            w.setEnabled(on)

    def on_selection_changed(self):
        items = self.list.selectedItems()
        self.set_editors_enabled(bool(items))
        if items:
            c = Clip(**items[0].data(Qt.ItemDataRole.UserRole))
            for w in self.editors:
                w.blockSignals(True)
            self.dur.setValue(c.duration)
            self.motion.setCurrentIndex(max(0, self.motion.findData(c.motion)))
            self.caption.setText(c.caption)
            self.clip_trans.setCurrentIndex(max(0, self.clip_trans.findData(c.transition)))
            self.narration.setText(c.narration)
            for w in self.editors:
                w.blockSignals(False)
        self.stop_play()
        self.schedule_preview()

    def on_clip_edit(self, *_):
        sender = self.sender()
        for it in self.list.selectedItems():
            d = it.data(Qt.ItemDataRole.UserRole)
            if sender is self.dur:
                d["duration"] = self.dur.value()
            elif sender is self.motion:
                d["motion"] = self.motion.currentData()
            elif sender is self.caption:
                d["caption"] = self.caption.text()
            elif sender is self.clip_trans:
                d["transition"] = self.clip_trans.currentData()
            elif sender is self.narration:
                d["narration"] = self.narration.text()
            it.setData(Qt.ItemDataRole.UserRole, d)
            it.setText(self._item_text(Clip(**d)))
        self.update_total()
        self.schedule_preview()

    def apply_all(self):
        for i in range(self.list.count()):
            it = self.list.item(i)
            d = it.data(Qt.ItemDataRole.UserRole)
            d["duration"] = self.dur.value()
            d["motion"] = self.motion.currentData()
            it.setData(Qt.ItemDataRole.UserRole, d)
            it.setText(self._item_text(Clip(**d)))
        self.update_total()

    def update_total(self, *_):
        clips = self.clips()
        if not clips:
            self.total_label.setText("動画の長さ：—")
            self.time_label.setText("0:00 / 0:00")
            return
        tclips, _ = timeline_clips(clips, self.settings())
        _, _, total = build_timeline(tclips, self.settings())
        self.total_label.setText(f"動画の長さ：{fmt_time(total)}（画像 {len(clips)} 枚）")
        if not self.play_timer.isActive():
            t = self.seek.value() / 1000.0 * total
            self.time_label.setText(f"{int(t)//60}:{int(t)%60:02d} / {int(total)//60}:{int(total)%60:02d}")

    def choose_bgm(self):
        start = self.prefs.value("last_bgm_dir", os.path.expanduser("~/Music"))
        f, _ = QFileDialog.getOpenFileName(self, "BGMを選ぶ", start, AUDIO_FILTER)
        if f:
            self.prefs.setValue("last_bgm_dir", os.path.dirname(f))
            self.bgm.setText(f)

    def on_bgm_changed(self, path):
        self.bgm_len = audio_duration(path) if path else None
        self.fit_btn.setEnabled(bool(path))
        if not path:
            self.bgm_len_label.setText("")
        elif self.bgm_len:
            self.bgm_len_label.setText(f"曲の長さ：{fmt_time(self.bgm_len)}")
        else:
            self.bgm_len_label.setText("曲の長さが分かりませんでした")

    def fit_to_bgm(self):
        """曲の長さちょうどで動画が終わるよう、全部の画像の秒数をそろえる。"""
        n = self.list.count()
        if n == 0:
            QMessageBox.information(self, APP_NAME, "先に画像を追加してください。")
            return
        L = self.bgm_len or (audio_duration(self.bgm.text()) if self.bgm.text() else None)
        if not L:
            QMessageBox.information(self, APP_NAME, "曲の長さが分かりませんでした。")
            return
        s = self.settings()
        base = self.clips()

        def total_for(D):
            cl = [Clip(**{**asdict(c), "duration": D}) for c in base]
            tc, _ = timeline_clips(cl, s)
            return build_timeline(tc, s)[2]

        lo, hi = 1.0, 60.0
        if total_for(lo) >= L:
            D, clamped = lo, total_for(lo) > L + 0.05
        elif total_for(hi) <= L:
            D, clamped = hi, total_for(hi) < L - 0.05
        else:
            for _ in range(50):
                mid = (lo + hi) / 2
                if total_for(mid) < L:
                    lo = mid
                else:
                    hi = mid
            D, clamped = (lo + hi) / 2, False
        D = round(D, 2)
        for i in range(n):
            it = self.list.item(i)
            d = it.data(Qt.ItemDataRole.UserRole)
            d["duration"] = D
            it.setData(Qt.ItemDataRole.UserRole, d)
            it.setText(self._item_text(Clip(**d)))
        self.on_selection_changed()
        self.update_total()
        tc, _ = timeline_clips(self.clips(), self.settings())
        _, _, total = build_timeline(tc, self.settings())
        msg = f"1枚あたり {D:g} 秒にしました。\n動画の長さ：{fmt_time(total)}（曲：{fmt_time(L)}）"
        if clamped:
            msg += "\n\n1枚の長さは1〜60秒までなので、曲の長さとぴったりにはなりませんでした。\n画像の枚数を増やすか減らしてみてください。"
        QMessageBox.information(self, APP_NAME, msg)

    # ---- 変更の記録（保存し忘れ防止）
    def _watch_changes(self):
        m = self.list.model()
        for sig in (m.rowsInserted, m.rowsRemoved, m.rowsMoved, m.dataChanged):
            sig.connect(self.mark_dirty)
        for w in (self.res, self.fps, self.quality, self.trans, self.bg,
                  self.cap_pos, self.cap_size, self.cap_style):
            w.currentIndexChanged.connect(self.mark_dirty)
        self.trans_sec.valueChanged.connect(self.mark_dirty)
        self.fade_edges.toggled.connect(self.mark_dirty)
        self.bgm.textChanged.connect(self.mark_dirty)
        self.bgm_vol.valueChanged.connect(self.mark_dirty)
        self.title_text.textChanged.connect(self.mark_dirty)
        self.ending_text.textChanged.connect(self.mark_dirty)
        self.title_sec.valueChanged.connect(self.mark_dirty)
        self.title_bg.currentIndexChanged.connect(self.mark_dirty)
        for w in (self.cap_anim, self.speaker):
            w.currentIndexChanged.connect(self.mark_dirty)
        for w in (self.narr_cap, self.voice_credit_cb):
            w.toggled.connect(self.mark_dirty)
        self.voice_speed.valueChanged.connect(self.mark_dirty)
        self.voice_vol.valueChanged.connect(self.mark_dirty)
        # 元に戻す用：変化があったら少し待ってから記録
        for sig in (m.rowsInserted, m.rowsRemoved, m.rowsMoved, m.dataChanged):
            sig.connect(self._schedule_snapshot)
        for w in (self.res, self.fps, self.quality, self.trans, self.bg, self.cap_pos, self.cap_size,
                  self.cap_style, self.title_bg, self.cap_anim, self.speaker):
            w.currentIndexChanged.connect(self._schedule_snapshot)
        for w in (self.trans_sec, self.bgm_vol, self.title_sec, self.voice_speed, self.voice_vol):
            w.valueChanged.connect(self._schedule_snapshot)
        for w in (self.fade_edges, self.narr_cap, self.voice_credit_cb):
            w.toggled.connect(self._schedule_snapshot)
        for w in (self.bgm, self.title_text, self.ending_text):
            w.textChanged.connect(self._schedule_snapshot)

    # ---- 元に戻す・やり直す
    def _state(self):
        clips = [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]
        return json.dumps({"clips": clips, "settings": asdict(self.settings())},
                          ensure_ascii=False, sort_keys=True)

    def _schedule_snapshot(self, *_):
        if not self._restoring:
            self.snap_timer.start()

    def _snapshot(self):
        cur = self._state()
        if self._last_state is None:
            self._last_state = cur
            return
        if cur != self._last_state:
            self.undo_stack.append(self._last_state)
            del self.undo_stack[:-100]
            self._last_state = cur
            self.redo_stack.clear()
        self._update_undo_actions()

    def _reset_history(self):
        self.snap_timer.stop()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._last_state = self._state()
        self._update_undo_actions()

    def _update_undo_actions(self):
        if hasattr(self, "undo_act"):
            self.undo_act.setEnabled(bool(self.undo_stack))
            self.redo_act.setEnabled(bool(self.redo_stack))

    def _flush_snapshot(self):
        if self.snap_timer.isActive():
            self.snap_timer.stop()
            self._snapshot()

    def undo(self):
        self._flush_snapshot()
        if not self.undo_stack:
            return
        self.redo_stack.append(self._last_state)
        self._restore(self.undo_stack.pop())
        self.status.setText("元に戻しました")

    def redo(self):
        self._flush_snapshot()
        if not self.redo_stack:
            return
        self.undo_stack.append(self._last_state)
        self._restore(self.redo_stack.pop())
        self.status.setText("やり直しました")

    def _restore(self, st):
        self._restoring = True
        self.stop_play()
        try:
            d = json.loads(st)
            row = max(0, self.list.currentRow())
            names = set(Clip.__dataclass_fields__)
            self.list.clear()
            for c in d.get("clips", []):
                self._add_clip(Clip(**{k: v for k, v in c.items() if k in names}))
            self.apply_settings(Settings.from_dict(d.get("settings", {})))
            if self.list.count():
                self.list.setCurrentRow(min(row, self.list.count() - 1))
            self.update_total()
            self.schedule_preview()
        finally:
            self._restoring = False
            self.snap_timer.stop()
        self._last_state = st
        self.mark_dirty()
        self._update_undo_actions()

    def mark_dirty(self, *_):
        if not self.dirty:
            self.dirty = True
            self.update_title()

    def set_clean(self):
        self.dirty = False
        self.update_title()

    def update_title(self):
        name = os.path.basename(self.project_path) if self.project_path else "無題"
        mark = " *" if self.dirty else ""
        self.setWindowTitle(f"{name}{mark} — {APP_NAME} v{VERSION}")

    def maybe_save(self):
        """変更があれば保存するか聞く。続けてよければ True。"""
        if not self.dirty or self.list.count() == 0:
            return True
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("プロジェクトが保存されていません。保存しますか？")
        save = box.addButton("保存する", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("保存しない", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is save:
            return self.save_project()
        return box.clickedButton() is discard

    # ---- 前回の設定を覚える
    def load_prefs(self):
        raw = self.prefs.value("settings", "")
        if raw:
            try:
                s = Settings.from_dict(json.loads(raw))
                s.bgm = ""          # 曲は毎回選ぶ
                s.title_text = s.ending_text = ""
                self.apply_settings(s)
            except Exception:
                pass
        geo = self.prefs.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

    def save_prefs(self):
        d = asdict(self.settings())
        d["bgm"] = ""
        d["title_text"] = d["ending_text"] = ""
        self.prefs.setValue("settings", json.dumps(d, ensure_ascii=False))
        self.prefs.setValue("geometry", self.saveGeometry())

    # ---- プレビュー
    def schedule_preview(self, *_):
        self.preview_timer.start()

    def _selected_row(self):
        items = self.list.selectedItems()
        return self.list.row(items[0]) if items else self.list.currentRow()

    def _preview_size(self, s):
        lw, lh = max(160, self.preview.width() - 4), max(90, self.preview.height() - 4)
        sc = min(lw / s.width, lh / s.height)
        return max(2, int(s.width * sc)), max(2, int(s.height * sc))

    def _preview_image(self, path):
        if path not in self.preview_images:
            if len(self.preview_images) > 40:
                self.preview_images.clear()
            self.preview_images[path] = load_image(path, (1200, 1200))
        return self.preview_images[path]

    def _renderer_for(self, row, s):
        c = Clip(**self.list.item(row).data(Qt.ItemDataRole.UserRole))
        pw, ph = self._preview_size(s)
        return ClipRenderer(c, row, pw, ph, s, self.font_path,
                            image=self._preview_image(c.path), quality=1.2), c

    def _full_timeline(self):
        """プレビュー用の動画全体（小さいサイズ）。内容が変わったときだけ作り直す。"""
        s = self.settings()
        clips = self.clips()
        pw, ph = self._preview_size(s)
        sig = json.dumps([asdict(s), [asdict(c) for c in clips], pw, ph], ensure_ascii=False)
        if self.full_tl is None or self.full_sig != sig:
            self.full_tl = Timeline(clips, s, pw, ph, self.font_path,
                                    image_source=self._preview_image, quality=1.2) if clips else None
            self.full_sig = sig
        return self.full_tl

    def update_preview(self):
        row = self._selected_row()
        if row < 0:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("画像を追加するとここに表示されます")
            self._update_time_label(0.0)
            return
        try:
            r, _ = self._renderer_for(row, self.settings())
        except Exception as e:
            self.preview.setText(f"読み込めませんでした：\n{e}")
            return
        self.preview.setPixmap(pil_to_pixmap(r.frame(0.5)))
        if not self.play_timer.isActive():
            self._update_time_label(self._seek_time())

    def show_title_preview(self, kind):
        """タイトル・エンディングの見た目をプレビューに出す。"""
        if self.play_timer.isActive() or self.list.count() == 0:
            return
        s = self.settings()
        if kind is None:
            kind = "title" if s.title_text.strip() else ("ending" if s.ending_text.strip() else None)
        if kind is None or not (s.title_text if kind == "title" else s.ending_text).strip():
            self.schedule_preview()
            return
        tl = self._full_timeline()
        for k, c in enumerate(tl.clips):
            if c.kind == kind:
                self.preview.setPixmap(pil_to_pixmap(tl.get(k).frame(0.5)))
                return

    def toggle_play(self):
        """選んだ画像の動きを再生する。"""
        if self.play_timer.isActive():
            self.stop_play()
            return
        row = self._selected_row()
        if row < 0:
            return
        try:
            r, c = self._renderer_for(row, self.settings())
        except Exception:
            return
        self._start_play(lambda t: r.frame(t / c.duration), 0.0, c.duration, self.play_btn)

    def toggle_play_transition(self):
        """選んだ画像から次の画像への切り替えを再生する。"""
        if self.play_timer.isActive():
            self.stop_play()
            return
        n = self.list.count()
        row = self._selected_row()
        if n < 2 or row < 0:
            QMessageBox.information(self, APP_NAME, "切り替えを確認するには、画像を2枚以上追加してください。")
            return
        i = min(row, n - 2)
        tl = self._full_timeline()
        k = tl.index.index(i)
        if tl.T <= 0:
            t0, t1 = max(0.0, tl.starts[k + 1] - 1.0), min(tl.total, tl.starts[k + 1] + 1.0)
        else:
            t0, t1 = max(0.0, tl.starts[k + 1] - 1.0), min(tl.total, tl.starts[k + 1] + tl.T + 1.0)
        self._start_play(lambda t: tl.frame(t, 30), t0, t1, self.play_trans_btn)

    # ---- 全体の再生
    def _seek_time(self):
        tl = self.full_tl
        return (self.seek.value() / 1000.0) * tl.total if tl else 0.0

    def _update_time_label(self, t):
        tl = self.full_tl
        total = tl.total if tl else 0.0
        if tl is None and self.list.count():
            tc, _ = timeline_clips(self.clips(), self.settings())
            total = build_timeline(tc, self.settings())[2]
        self.time_label.setText(f"{int(t)//60}:{int(t)%60:02d} / {int(total)//60}:{int(total)%60:02d}")

    def toggle_full_play(self):
        if self.play_timer.isActive():
            self.stop_play()
            return
        if self.list.count() == 0:
            return
        tl = self._full_timeline()
        t0 = self._seek_time()
        if t0 >= tl.total - 0.05:
            t0 = 0.0
        self._start_play(lambda t: tl.frame(t, 30), t0, tl.total, self.full_btn, full=True)

    def on_seek_changed(self, v):
        if self.play_timer.isActive() and not self.seek.isSliderDown():
            return
        if self.list.count() == 0:
            return
        tl = self._full_timeline()
        t = v / 1000.0 * tl.total
        self._update_time_label(t)
        if not self.play_timer.isActive():
            self.preview.setPixmap(pil_to_pixmap(tl.frame(t, 30)))

    def on_seek_released(self):
        if self.play_timer.isActive() and self.play_full:
            t = self._seek_time()
            self.play_t0, self.play_start = t, time.time()
            self._audio_start(t)

    def _ensure_player(self):
        """音を鳴らす準備。鳴らせない環境なら False。"""
        if not HAS_AUDIO:
            return False
        if self.audio_ok is None:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self.audio_ok = audio_works()
            finally:
                QApplication.restoreOverrideCursor()
        if not self.audio_ok:
            self.status.setText("この環境では音を鳴らせないため、プレビューは音なしです（書き出す動画には音が入ります）")
            return False
        if self.player is None:
            try:
                self.audio_out = QAudioOutput(self)
                self.player = QMediaPlayer(self)
                self.player.setAudioOutput(self.audio_out)
            except Exception:
                self.audio_ok = False
                return False
        return True

    def _make_voices_busy(self, clips, s):
        """VOICEVOXで声を作る（作っている間は状況を表示）。"""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            def prog(n, total):
                self.status.setText(f"ずんだもんの声を作っています… {n + 1}/{total}")
                QApplication.processEvents()
            v = make_voices(clips, s, prog)
            self.status.setText("")
            return v
        finally:
            QApplication.restoreOverrideCursor()

    def _preview_audio(self):
        """全体プレビューで流す音。(ファイル, くり返すか)。無ければ (None, False)。"""
        clips, s = self.clips(), self.settings()
        if any(c.narration.strip() for c in clips):
            sig = json.dumps([asdict(s), [asdict(c) for c in clips]], ensure_ascii=False)
            if self.mix_cache[0] == sig and os.path.exists(self.mix_cache[1]):
                return self.mix_cache[1], False
            try:
                voices = self._make_voices_busy(clips, s)
                out = os.path.join(self.mix_dir, f"mix{int(time.time() * 1000)}.wav")
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                try:
                    mix_audio(clips, s, voices, out)
                finally:
                    QApplication.restoreOverrideCursor()
                self.mix_cache = (sig, out)
                return out, False
            except Exception as e:
                self.status.setText("声を作れなかったので、BGMだけで再生します（VOICEVOXは起動していますか？）")
                print(e, file=sys.stderr)
        if s.bgm:
            return s.bgm, True
        return None, False

    def _audio_start(self, t):
        clips = self.clips()
        if not self.bgm.text() and not any(c.narration.strip() for c in clips):
            return
        if not self._ensure_player():
            return
        path, loop = self._preview_audio()
        if not path:
            return
        try:
            self.player.setLoops(QMediaPlayer.Loops.Infinite if loop else QMediaPlayer.Loops.Once)
            if self.player.source() != QUrl.fromLocalFile(path):
                self.player.setSource(QUrl.fromLocalFile(path))
            self.audio_out.setVolume(min(1.0, self.bgm_vol.value() / 100.0) if loop else 1.0)
            L = (self.bgm_len or 0) if loop else 0
            pos = (t % L) if L else t
            self.player.setPosition(int(pos * 1000))
            self.player.play()
        except Exception:
            pass

    def play_voice(self):
        """選んだ画像のセリフを読み上げて聞く。"""
        text = self.narration.text().strip()
        if not text:
            QMessageBox.information(self, APP_NAME, "「ナレーション」にセリフを入れてください。")
            return
        s = self.settings()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            path = voicevox_synth(text, s.voice_speaker, s.voice_speed)
        except RuntimeError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        QApplication.restoreOverrideCursor()
        self.stop_play()
        if not self._ensure_player():
            return
        self.player.setLoops(QMediaPlayer.Loops.Once)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.audio_out.setVolume(min(1.0, s.voice_volume / 100.0))
        self.player.setPosition(0)
        self.player.play()

    def refresh_speakers(self, quiet=True):
        sp = voicevox_speakers()
        if sp is None:
            self.vv_status.setText("VOICEVOX：つながりません（VOICEVOX を起動してから「つながるか確かめる」を押してください）")
            if not quiet:
                QMessageBox.information(self, APP_NAME, "VOICEVOX につながりませんでした。\nVOICEVOX のアプリを起動してから、もう一度ためしてください。")
            return
        cur = self.speaker.currentData()
        self.speaker.blockSignals(True)
        self.speaker.clear()
        for char, style, sid in sp:
            self.speaker.addItem(f"{char}（{style}）", (sid, char, style))
        k = next((i for i in range(self.speaker.count()) if self.speaker.itemData(i)[0] == cur[0]), 0)
        self.speaker.setCurrentIndex(k)
        self.speaker.blockSignals(False)
        self.speakers_loaded = True
        self.vv_status.setText(f"VOICEVOX：つながりました（声 {len(sp)} 種類）")

    def _apply_needs(self, need):
        for i, D in need.items():
            it = self.list.item(i)
            d = it.data(Qt.ItemDataRole.UserRole)
            d["duration"] = min(60.0, D)
            it.setData(Qt.ItemDataRole.UserRole, d)
            it.setText(self._item_text(Clip(**d)))
        self.on_selection_changed()
        self.update_total()

    def _fit_voices(self, voices):
        """声が入りきらない画像の秒数をのばす。のばした枚数を返す。"""
        changed = set()
        for _ in range(4):           # 切り替えの長さが変わることがあるので数回くり返す
            need = narration_needs(self.clips(), self.settings(), voices)
            if not need:
                break
            changed |= set(need)
            self._apply_needs(need)
        return len(changed)

    def fit_to_voices(self):
        clips = self.clips()
        if not any(c.narration.strip() for c in clips):
            QMessageBox.information(self, APP_NAME, "セリフ（ナレーション）が入っている画像がありません。")
            return
        try:
            voices = self._make_voices_busy(clips, self.settings())
        except RuntimeError as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        n = self._fit_voices(voices)
        if n:
            QMessageBox.information(self, APP_NAME, f"{n} 枚の表示秒数を、声の長さに合わせてのばしました。")
        else:
            QMessageBox.information(self, APP_NAME, "すべての画像で、声が表示時間の中に入っています。")

    def _audio_stop(self):
        if self.player is not None:
            try:
                self.player.pause()
            except Exception:
                pass

    def _start_play(self, fn, t0, t1, btn, full=False):
        self.play_fn, self.play_t0, self.play_t1 = fn, t0, t1
        self.play_full = full
        self.play_start = time.time()
        btn.setText("■ 止める")
        if full:
            self._audio_start(t0)
        self.play_timer.start()

    def _play_step(self):
        t = self.play_t0 + (time.time() - self.play_start)
        if t >= self.play_t1:
            self.preview.setPixmap(pil_to_pixmap(self.play_fn(self.play_t1 - 1e-3)))
            if self.play_full:
                self.seek.blockSignals(True)
                self.seek.setValue(1000)
                self.seek.blockSignals(False)
                self._update_time_label(self.play_t1)
            self.stop_play()
            return
        self.preview.setPixmap(pil_to_pixmap(self.play_fn(t)))
        if self.play_full and self.full_tl and not self.seek.isSliderDown():
            self.seek.blockSignals(True)
            self.seek.setValue(int(t / self.full_tl.total * 1000))
            self.seek.blockSignals(False)
            self._update_time_label(t)

    def stop_play(self):
        self.play_timer.stop()
        self._audio_stop()
        self.play_full = False
        self.play_btn.setText("▶ 動きを確認")
        self.play_trans_btn.setText("▶ 切り替えを確認")
        self.full_btn.setText("▶ 全体を再生")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.schedule_preview()

    # ---- 書き出し
    def export(self):
        if self.worker:
            return
        clips = self.clips()
        if not clips:
            QMessageBox.information(self, APP_NAME, "先に画像を追加してください。")
            return
        if not shutil.which("ffmpeg"):
            QMessageBox.warning(self, APP_NAME, "ffmpeg が見つかりません。\n端末で次を実行してください：\n\nsudo apt install ffmpeg")
            return
        if any(c.narration.strip() for c in clips):
            try:
                voices = self._make_voices_busy(clips, self.settings())
            except RuntimeError as e:
                QMessageBox.warning(self, APP_NAME, str(e))
                return
            need = narration_needs(clips, self.settings(), voices)
            if need:
                box = QMessageBox(self)
                box.setWindowTitle(APP_NAME)
                box.setText(f"声が画像の表示時間に入りきらない画像が {len(need)} 枚あります。\n表示秒数を声に合わせてのばしますか？")
                b_fit = box.addButton("のばしてから書き出す", QMessageBox.ButtonRole.AcceptRole)
                b_keep = box.addButton("このまま書き出す", QMessageBox.ButtonRole.DestructiveRole)
                box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() is b_fit:
                    self._fit_voices(voices)
                    clips = self.clips()
                elif box.clickedButton() is not b_keep:
                    return
        folder = self.prefs.value("last_video_dir", os.path.expanduser("~/Videos"))
        if not os.path.isdir(folder):
            folder = os.path.expanduser("~")
        name = time.strftime("tsumugi_%Y%m%d_%H%M%S.mp4")
        out, _ = QFileDialog.getSaveFileName(self, "保存先", os.path.join(folder, name), "MP4動画 (*.mp4)")
        if not out:
            return
        if not out.lower().endswith(".mp4"):
            out += ".mp4"
        self.prefs.setValue("last_video_dir", os.path.dirname(out))
        self.save_prefs()
        self.stop_play()
        self.worker = ExportWorker(clips, self.settings(), out)
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_failed)
        self.worker.cancelled.connect(self.on_cancelled)
        self.worker.finished.connect(self.on_worker_finished)
        self.export_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress.setValue(0)
        self.status.setText("書き出し中…")
        self.worker.start()

    def cancel_export(self):
        if self.worker:
            self.worker.cancel()
            self.status.setText("中止しています…")

    def on_progress(self, pct, remain):
        self.progress.setValue(pct)
        self.status.setText(f"書き出し中… {pct}%（残り およそ {fmt_time(remain)}）")

    def on_done(self, path, total):
        self.progress.setValue(100)
        self.status.setText(f"できました：{path}")
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setText(f"動画ができました（{fmt_time(total)}）。\n{path}")
        play = box.addButton("再生する", QMessageBox.ButtonRole.AcceptRole)
        folder = box.addButton("フォルダを開く", QMessageBox.ButtonRole.ActionRole)
        box.addButton("閉じる", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is play:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        elif box.clickedButton() is folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def on_failed(self, msg):
        self.status.setText("失敗しました")
        QMessageBox.warning(self, APP_NAME, f"書き出しに失敗しました。\n\n{msg}")

    def on_cancelled(self):
        self.progress.setValue(0)
        self.status.setText("中止しました")

    def on_worker_finished(self):
        self.worker = None
        self.export_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

    # ---- プロジェクト保存
    def _write_project(self, f):
        data = {"app": APP_NAME, "version": VERSION,
                "settings": asdict(self.settings()), "clips": [asdict(c) for c in self.clips()]}
        try:
            with open(f, "w", encoding="utf-8") as fp:
                json.dump(data, fp, ensure_ascii=False, indent=2)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"保存できませんでした：\n{e}")
            return False
        self.project_path = f
        self.prefs.setValue("last_project_dir", os.path.dirname(f))
        self.set_clean()
        self.status.setText(f"保存しました：{f}")
        return True

    def save_project(self):
        if self.project_path:
            return self._write_project(self.project_path)
        return self.save_project_as()

    def save_project_as(self):
        folder = self.prefs.value("last_project_dir", os.path.expanduser("~"))
        name = os.path.basename(self.project_path) if self.project_path else "tsumugi_project.json"
        f, _ = QFileDialog.getSaveFileName(self, "プロジェクトを保存", os.path.join(folder, name),
                                           "つむぎ窓プロジェクト (*.json)")
        if not f:
            return False
        if not f.lower().endswith(".json"):
            f += ".json"
        return self._write_project(f)

    def new_project(self):
        if not self.maybe_save():
            return
        self.stop_play()
        self.list.clear()
        self.project_path = None
        self.update_total()
        self.update_preview()
        self.set_clean()
        self._reset_history()

    def open_project(self):
        if not self.maybe_save():
            return
        folder = self.prefs.value("last_project_dir", os.path.expanduser("~"))
        f, _ = QFileDialog.getOpenFileName(self, "プロジェクトを開く", folder,
                                           "つむぎ窓プロジェクト (*.json)")
        if f:
            self.load_project(f)

    def load_project(self, f):
        try:
            with open(f, encoding="utf-8") as fp:
                data = json.load(fp)
            s = Settings.from_dict(data.get("settings", {}))
            names = set(Clip.__dataclass_fields__)
            clips = [Clip(**{k: v for k, v in c.items() if k in names}) for c in data.get("clips", [])]
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"開けませんでした：\n{e}")
            return
        self.stop_play()
        missing = [c.path for c in clips if not os.path.exists(c.path)]
        clips = [c for c in clips if os.path.exists(c.path)]
        self.list.clear()
        for c in clips:
            self._add_clip(c)
        self.apply_settings(s)
        if clips:
            self.list.setCurrentRow(0)
        self.update_total()
        self.project_path = f
        self.prefs.setValue("last_project_dir", os.path.dirname(f))
        self.set_clean()
        self._reset_history()
        if missing:
            QMessageBox.information(self, APP_NAME, "見つからない画像がありました：\n" + "\n".join(missing[:10]))

    def closeEvent(self, e):
        if self.worker:
            if QMessageBox.question(self, APP_NAME, "書き出し中です。中止して終了しますか？") != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
            self.worker.cancel()
            self.worker.wait(5000)
        if not self.maybe_save():
            e.ignore()
            return
        self.save_prefs()
        shutil.rmtree(self.mix_dir, ignore_errors=True)
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("tsumugi-mado")
    here = os.path.dirname(os.path.abspath(__file__))
    icon = QIcon()
    for s in (48, 64, 128, 256):
        for p in (os.path.join(here, "icons", f"tsumugi-mado-{s}.png"),
                  f"/usr/share/icons/hicolor/{s}x{s}/apps/tsumugi-mado.png"):
            if os.path.exists(p):
                icon.addFile(p, QSize(s, s))
                break
    app.setWindowIcon(QIcon.fromTheme("tsumugi-mado", icon))
    w = MainWindow()
    w.show()
    args = sys.argv[1:]
    projects = [a for a in args if a.lower().endswith(".json")]
    if projects:
        w.load_project(projects[0])
    elif args:
        w.add_files(args)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
