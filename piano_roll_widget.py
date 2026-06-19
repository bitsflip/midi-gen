"""
piano_roll_widget.py
=====================

A DAW-style piano roll built on QGraphicsView/QGraphicsScene.

Components
-----------
PianoKeysWidget        - vertical piano-key sidebar with note names
TimeRulerWidget        - horizontal bar/beat ruler, click-to-seek
PianoRollGraphicsView  - the scrollable/zoomable note grid
PianoRollWidget        - composes the above into one widget

The widget redraws (rebuilds the QGraphicsScene) whenever ``set_data`` is
called, and on zoom changes. For the note counts this app deals with
(tens to low hundreds), full rebuilds are cheap and keep the
scroll-sync logic between the keyboard / ruler / grid simple, since
1 scene unit == 1 pixel at all times (zoom changes the unit size itself
rather than applying a view transform).
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QFont
from PySide6.QtWidgets import (
    QWidget, QGraphicsView, QGraphicsScene, QGraphicsRectItem,
    QGraphicsLineItem, QVBoxLayout, QHBoxLayout, QGridLayout, QToolButton,
    QLabel, QSizePolicy,
)

from math_generators import Note, note_name


# ---------------------------------------------------------------------------
# Visual constants
# ---------------------------------------------------------------------------

DEFAULT_NOTE_HEIGHT = 14
DEFAULT_BEAT_WIDTH = 48
MIN_NOTE_HEIGHT, MAX_NOTE_HEIGHT = 4, 36
MIN_BEAT_WIDTH, MAX_BEAT_WIDTH = 8, 240

PIANO_KEY_WIDTH = 56
RULER_HEIGHT = 26

COLOR_BG = QColor("#1b1c1e")
COLOR_ROW_WHITE = QColor("#232427")
COLOR_ROW_BLACK = QColor("#1a1b1d")
COLOR_GRID_BEAT = QColor("#33353a")
COLOR_GRID_BAR = QColor("#54585f")
COLOR_KEY_WHITE = QColor("#e9e9ea")
COLOR_KEY_BLACK = QColor("#2b2c2f")
COLOR_KEY_BORDER = QColor("#101113")
COLOR_PLAYHEAD = QColor("#ff5f5f")
COLOR_RULER_BG = QColor("#26282c")
COLOR_RULER_TEXT = QColor("#c8c9cc")

LAYER_COLORS = [
    QColor("#4FC3F7"),  # cyan blue
    QColor("#FFB74D"),  # orange
    QColor("#81C784"),  # green
    QColor("#E57373"),  # red
    QColor("#BA68C8"),  # purple
    QColor("#FFD54F"),  # yellow
    QColor("#4DD0E1"),  # teal
    QColor("#A1887F"),  # brown
]


def layer_color(layer: int) -> QColor:
    return LAYER_COLORS[layer % len(LAYER_COLORS)]


def velocity_color(velocity: int) -> QColor:
    """Map MIDI velocity (1-127) to a perceptual blue -> orange -> red
    gradient, used for the 'color by velocity' mode."""
    t = max(0.0, min(1.0, (velocity - 1) / 126.0))
    hue = int(210 - 210 * t)  # 210 (blue) -> 0 (red)
    sat = 160 + int(60 * t)
    val = 200 + int(55 * t)
    return QColor.fromHsv(hue % 360, min(255, sat), min(255, val))


# ---------------------------------------------------------------------------
# Piano keyboard sidebar
# ---------------------------------------------------------------------------

class PianoKeysWidget(QWidget):
    """Vertical piano-key strip that stays in sync with the main grid's
    vertical scroll position and note height."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.note_height = DEFAULT_NOTE_HEIGHT
        self.scroll_offset = 0
        self.setFixedWidth(PIANO_KEY_WIDTH)
        self.setMinimumHeight(0)

    def set_note_height(self, h: int):
        self.note_height = h
        self.update()

    def set_scroll_offset(self, offset: int):
        self.scroll_offset = offset
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), COLOR_BG)

        nh = self.note_height
        if nh <= 0:
            return

        h = self.height()
        first_row = self.scroll_offset // nh
        last_row = (self.scroll_offset + h) // nh + 1

        font = QFont("Segoe UI", max(6, min(9, nh - 4)))
        painter.setFont(font)

        for row in range(int(first_row), int(last_row) + 1):
            pitch = 127 - row
            if pitch < 0 or pitch > 127:
                continue
            y = row * nh - self.scroll_offset
            is_black = (pitch % 12) in (1, 3, 6, 8, 10)
            color = COLOR_KEY_BLACK if is_black else COLOR_KEY_WHITE
            painter.fillRect(0, y, self.width(), nh - 1, color)
            painter.setPen(QPen(COLOR_KEY_BORDER))
            painter.drawLine(0, y + nh - 1, self.width(), y + nh - 1)

            if pitch % 12 == 0:  # label every C
                painter.setPen(QPen(QColor("#202124")))
                painter.drawText(QRectF(4, y, self.width() - 6, nh),
                                 Qt.AlignVCenter | Qt.AlignLeft, note_name(pitch))

        painter.setPen(QPen(COLOR_KEY_BORDER))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, h)


# ---------------------------------------------------------------------------
# Time ruler
# ---------------------------------------------------------------------------

class TimeRulerWidget(QWidget):
    """Horizontal bar/beat ruler. Click to seek playback."""

    seekRequested = Signal(float)  # position in beats

    def __init__(self, parent=None):
        super().__init__(parent)
        self.beat_width = DEFAULT_BEAT_WIDTH
        self.scroll_offset = 0
        self.beats_per_bar = 4.0
        self.total_beats = 0.0
        self.setFixedHeight(RULER_HEIGHT)
        self.setCursor(Qt.PointingHandCursor)

    def set_beat_width(self, w: int):
        self.beat_width = w
        self.update()

    def set_scroll_offset(self, offset: int):
        self.scroll_offset = offset
        self.update()

    def set_time_info(self, beats_per_bar: float, total_beats: float):
        self.beats_per_bar = max(0.25, beats_per_bar)
        self.total_beats = total_beats
        self.update()

    def mousePressEvent(self, event):
        x = event.position().x() if hasattr(event, "position") else event.x()
        beat = (x + self.scroll_offset) / max(1, self.beat_width)
        self.seekRequested.emit(max(0.0, beat))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), COLOR_RULER_BG)

        bw = self.beat_width
        if bw <= 0:
            return
        w = self.width()
        h = self.height()

        first_beat = int(self.scroll_offset // bw) - 1
        last_beat = int((self.scroll_offset + w) // bw) + 1

        font = QFont("Segoe UI", 8)
        painter.setFont(font)

        for beat in range(max(0, first_beat), last_beat + 1):
            x = beat * bw - self.scroll_offset
            bar_num = beat / self.beats_per_bar
            is_bar_start = abs(bar_num - round(bar_num)) < 1e-6

            if is_bar_start:
                painter.setPen(QPen(COLOR_GRID_BAR, 1))
                painter.drawLine(x, 0, x, h)
                painter.setPen(QPen(COLOR_RULER_TEXT))
                painter.drawText(QRectF(x + 4, 0, bw, h),
                                 Qt.AlignVCenter | Qt.AlignLeft,
                                 str(int(round(bar_num)) + 1))
            else:
                painter.setPen(QPen(COLOR_GRID_BEAT, 1))
                painter.drawLine(x, h - 8, x, h)


# ---------------------------------------------------------------------------
# Main grid view
# ---------------------------------------------------------------------------

class PianoRollGraphicsView(QGraphicsView):
    """The scrollable note grid. Ctrl+wheel zooms horizontally,
    Ctrl+Shift+wheel zooms vertically."""

    zoomXRequested = Signal(int)   # +1 / -1
    zoomYRequested = Signal(int)
    scrolled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHint(QPainter.Antialiasing, False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.horizontalScrollBar().valueChanged.connect(lambda _v: self.scrolled.emit())
        self.verticalScrollBar().valueChanged.connect(lambda _v: self.scrolled.emit())

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            delta = 1 if event.angleDelta().y() > 0 else -1
            if event.modifiers() & Qt.ShiftModifier:
                self.zoomYRequested.emit(delta)
            else:
                self.zoomXRequested.emit(delta)
            event.accept()
        else:
            super().wheelEvent(event)


# ---------------------------------------------------------------------------
# Composite piano roll widget
# ---------------------------------------------------------------------------

class PianoRollWidget(QWidget):
    """Top-level piano roll: keyboard sidebar + ruler + zoomable grid."""

    seekRequested = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.note_height = DEFAULT_NOTE_HEIGHT
        self.beat_width = DEFAULT_BEAT_WIDTH
        self.notes: List[Note] = []
        self.total_beats: float = 16.0
        self.beats_per_bar: float = 4.0
        self.color_mode: str = "velocity"  # 'velocity' | 'layer'
        self.bpm: float = 120.0

        self.scene = QGraphicsScene(self)
        self.view = PianoRollGraphicsView(self)
        self.view.setScene(self.scene)

        self.keys = PianoKeysWidget(self)
        self.ruler = TimeRulerWidget(self)

        self.playhead_item: Optional[QGraphicsLineItem] = None

        self._build_layout()
        self._connect_signals()
        self._rebuild_scene()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _build_layout(self):
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(4)

        title = QLabel("PIANO ROLL")
        title.setStyleSheet("color:#9aa0a8; font-weight:600; letter-spacing:1px;")
        toolbar.addWidget(title)
        toolbar.addStretch(1)

        for label, slot in (
            ("H-", lambda: self.zoom_x(-1)),
            ("H+", lambda: self.zoom_x(1)),
            ("V-", lambda: self.zoom_y(-1)),
            ("V+", lambda: self.zoom_y(1)),
        ):
            btn = QToolButton()
            btn.setText(label)
            btn.setFixedSize(28, 22)
            btn.clicked.connect(slot)
            toolbar.addWidget(btn)

        hint = QLabel("Ctrl+Scroll: zoom H \u00b7 Ctrl+Shift+Scroll: zoom V")
        hint.setStyleSheet("color:#5f6570; font-size:10px;")
        toolbar.addWidget(hint)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)

        corner = QWidget()
        corner.setFixedSize(PIANO_KEY_WIDTH, RULER_HEIGHT)
        corner.setStyleSheet(f"background-color: {COLOR_RULER_BG.name()};")

        grid.addWidget(corner, 0, 0)
        grid.addWidget(self.ruler, 0, 1)
        grid.addWidget(self.keys, 1, 0)
        grid.addWidget(self.view, 1, 1)
        grid.setRowStretch(1, 1)
        grid.setColumnStretch(1, 1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)
        outer.addLayout(toolbar)
        outer.addLayout(grid)

    def _connect_signals(self):
        self.view.scrolled.connect(self._sync_scroll)
        self.view.zoomXRequested.connect(self.zoom_x)
        self.view.zoomYRequested.connect(self.zoom_y)
        self.ruler.seekRequested.connect(self.seekRequested.emit)

    def _sync_scroll(self):
        self.keys.set_scroll_offset(self.view.verticalScrollBar().value())
        self.ruler.set_scroll_offset(self.view.horizontalScrollBar().value())

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_data(self, notes: List[Note], total_beats: float,
                  time_sig: Tuple[int, int], bpm: float = 120.0,
                  color_mode: Optional[str] = None):
        self.notes = list(notes)
        self.total_beats = max(1.0, total_beats)
        num, den = time_sig
        self.beats_per_bar = max(0.25, num * 4.0 / den)
        self.bpm = bpm
        if color_mode is not None:
            self.color_mode = color_mode
        self._rebuild_scene()

    def set_color_mode(self, mode: str):
        self.color_mode = mode
        self._rebuild_scene()

    def zoom_x(self, direction: int):
        step = max(2, int(self.beat_width * 0.18))
        self.beat_width = int(max(MIN_BEAT_WIDTH, min(MAX_BEAT_WIDTH,
                                                        self.beat_width + direction * step)))
        self.ruler.set_beat_width(self.beat_width)
        self._rebuild_scene()

    def zoom_y(self, direction: int):
        self.note_height = int(max(MIN_NOTE_HEIGHT, min(MAX_NOTE_HEIGHT,
                                                          self.note_height + direction * 2)))
        self.keys.set_note_height(self.note_height)
        self._rebuild_scene()

    def set_playhead(self, beats: float, follow: bool = False):
        x = beats * self.beat_width
        if self.playhead_item is not None:
            self.playhead_item.setLine(x, 0, x, self.scene.sceneRect().height())
        if follow:
            self.view.centerOn(x, self.view.mapToScene(self.view.viewport().rect().center()).y())
            self._sync_scroll()

    # ------------------------------------------------------------------
    # Scene construction
    # ------------------------------------------------------------------

    def _rebuild_scene(self):
        self.scene.clear()
        self.playhead_item = None

        nh = self.note_height
        bw = self.beat_width

        # Add a little horizontal padding so the last bar isn't flush
        # against the edge.
        display_beats = max(self.total_beats, self.beats_per_bar) + self.beats_per_bar
        width = display_beats * bw
        height = 128 * nh

        self.scene.setSceneRect(0, 0, width, height)

        # --- Row backgrounds (white/black key shading) ---
        for pitch in range(0, 128):
            row = 127 - pitch
            y = row * nh
            is_black = (pitch % 12) in (1, 3, 6, 8, 10)
            color = COLOR_ROW_BLACK if is_black else COLOR_ROW_WHITE
            rect = QGraphicsRectItem(0, y, width, nh)
            rect.setBrush(QBrush(color))
            rect.setPen(QPen(Qt.NoPen))
            rect.setZValue(-30)
            self.scene.addItem(rect)

            if pitch % 12 == 0:  # octave separator under C
                line = QGraphicsLineItem(0, y + nh, width, y + nh)
                line.setPen(QPen(COLOR_GRID_BAR, 1))
                line.setZValue(-10)
                self.scene.addItem(line)

        # --- Vertical grid lines (beats / bars) ---
        n_beat_lines = int(display_beats) + 1
        for b in range(n_beat_lines):
            x = b * bw
            is_bar = abs((b / self.beats_per_bar) - round(b / self.beats_per_bar)) < 1e-6
            pen = QPen(COLOR_GRID_BAR if is_bar else COLOR_GRID_BEAT, 1)
            line = QGraphicsLineItem(x, 0, x, height)
            line.setPen(pen)
            line.setZValue(-10)
            self.scene.addItem(line)

        # --- Notes ---
        for note in self.notes:
            x = note.start * bw
            y = (127 - note.pitch) * nh
            w = max(2.0, note.sounding_duration * bw - 1)
            h = max(2.0, nh - 1)

            if self.color_mode == "layer":
                color = layer_color(note.layer)
            else:
                color = velocity_color(note.velocity)

            item = QGraphicsRectItem(x, y, w, h)
            item.setBrush(QBrush(color))
            item.setPen(QPen(QColor(0, 0, 0, 140), 1))
            item.setZValue(10)
            item.setToolTip(
                f"{note_name(note.pitch)}  vel {note.velocity}  "
                f"start {note.start:.3f}  dur {note.duration:.3f}")
            self.scene.addItem(item)

        # --- Playhead ---
        self.playhead_item = QGraphicsLineItem(0, 0, 0, height)
        pen = QPen(COLOR_PLAYHEAD, 2)
        self.playhead_item.setPen(pen)
        self.playhead_item.setZValue(100)
        self.scene.addItem(self.playhead_item)

        self.ruler.set_time_info(self.beats_per_bar, self.total_beats)
        self.ruler.set_beat_width(bw)
        self.keys.set_note_height(nh)

        # Scroll to a sensible default vertical position (centered on the
        # generated notes, or middle C if empty).
        if self.notes:
            avg_pitch = sum(n.pitch for n in self.notes) / len(self.notes)
        else:
            avg_pitch = 60
        target_row = 127 - avg_pitch
        self.view.centerOn(width / 4, target_row * nh)
        self._sync_scroll()
