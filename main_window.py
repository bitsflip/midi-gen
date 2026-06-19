"""Main window for Math MIDI Studio.

A dark, DAW-style PySide6 interface that lets the user build one or more
"layers", each driven by a mathematical generator (sine, fibonacci,
L-system, etc.), maps the generated values onto pitch/velocity/rhythm via
``math_generators``, previews the result in a piano roll + raw function
plot, plays it back through ``playback.PlaybackEngine``, exports it to a
``.mid`` file via ``midi_builder``, and saves/loads the whole configuration
as a JSON preset.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from typing import Dict, List, Optional, Tuple

import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

import math_generators as mg
import midi_builder as mb
from piano_roll_widget import PianoRollWidget, layer_color
from playback import PlaybackEngine


# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------

BG_DARKEST = "#141517"
BG_DARK = "#1b1c1e"
BG_PANEL = "#202124"
BG_PANEL_ALT = "#26282c"
BG_CONTROL = "#2c2e33"
BORDER = "#3a3c42"
BORDER_LIGHT = "#54585f"
TEXT = "#e9e9ea"
TEXT_DIM = "#9a9da3"
ACCENT = "#4FC3F7"
ACCENT_DIM = "#2f7a96"
WARN = "#FFB74D"
DANGER = "#ff5f5f"
OK = "#81C784"

DARK_STYLESHEET = f"""
QWidget {{
    background-color: {BG_DARK};
    color: {TEXT};
    font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif;
    font-size: 12px;
}}

QMainWindow, QToolBar, QStatusBar {{
    background-color: {BG_DARKEST};
}}

QToolBar {{
    border: none;
    padding: 4px;
    spacing: 6px;
}}

QStatusBar {{
    border-top: 1px solid {BORDER};
    color: {TEXT_DIM};
}}

#TitleLabel {{
    color: {ACCENT};
    font-weight: 600;
    font-size: 13px;
    padding: 0 8px;
}}

QScrollArea {{
    background-color: {BG_PANEL};
    border: none;
}}

QGroupBox {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 6px;
    margin-top: 10px;
    padding: 10px 8px 8px 8px;
    font-weight: 600;
    color: {TEXT_DIM};
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: {ACCENT};
}}

#LayerWidget {{
    background-color: {BG_PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 6px;
}}

#LayerWidget QGroupBox {{
    background-color: {BG_PANEL_ALT};
}}

QLabel {{
    color: {TEXT_DIM};
}}

QLabel#AudioStatusLabel {{
    color: {TEXT_DIM};
    padding-left: 6px;
}}

QPushButton, QToolButton {{
    background-color: {BG_CONTROL};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 4px;
    padding: 5px 12px;
    color: {TEXT};
}}

QPushButton:hover, QToolButton:hover {{
    background-color: {ACCENT_DIM};
    border-color: {ACCENT};
}}

QPushButton:pressed, QToolButton:pressed {{
    background-color: {ACCENT};
    color: {BG_DARKEST};
}}

QToolButton:checked {{
    background-color: {ACCENT_DIM};
    border-color: {ACCENT};
}}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: {BG_CONTROL};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 4px;
    padding: 3px 6px;
    color: {TEXT};
    selection-background-color: {ACCENT_DIM};
}}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border-color: {ACCENT};
}}

QComboBox::drop-down {{
    border: none;
    width: 18px;
}}

QComboBox QAbstractItemView {{
    background-color: {BG_CONTROL};
    border: 1px solid {BORDER_LIGHT};
    selection-background-color: {ACCENT_DIM};
}}

QCheckBox {{
    color: {TEXT};
    spacing: 6px;
}}

QCheckBox::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {BORDER_LIGHT};
    border-radius: 3px;
    background-color: {BG_CONTROL};
}}

QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
}}

QSlider::groove:horizontal {{
    height: 4px;
    background: {BORDER};
    border-radius: 2px;
}}

QSlider::handle:horizontal {{
    background: {ACCENT};
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 6px;
}}

QSlider::sub-page:horizontal {{
    background: {ACCENT_DIM};
    border-radius: 2px;
}}

QScrollBar:vertical {{
    background: {BG_PANEL};
    width: 12px;
    margin: 0px;
}}

QScrollBar::handle:vertical {{
    background: {BORDER_LIGHT};
    border-radius: 5px;
    min-height: 24px;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QProgressBar {{
    border: 1px solid {BORDER_LIGHT};
    border-radius: 4px;
    background-color: {BG_CONTROL};
    text-align: center;
    color: {TEXT_DIM};
}}

QProgressBar::chunk {{
    background-color: {ACCENT};
    border-radius: 3px;
}}

#TransportBar {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 6px;
}}
"""


# ---------------------------------------------------------------------------
# Per-source-type parameter specifications
#
# Each entry: (key, label, kind, minimum, maximum, step, decimals, suffix)
# kind is one of "float", "int", "text".
# ---------------------------------------------------------------------------

_TRIG_SPEC = [
    ("frequency", "Frequency", "float", 0.05, 32.0, 0.05, 2, ""),
    ("amplitude", "Amplitude", "float", 0.0, 1.0, 0.01, 2, ""),
    ("phase", "Phase", "float", 0.0, 6.2832, 0.01, 3, " rad"),
    ("offset", "Offset", "float", -1.0, 1.0, 0.01, 2, ""),
]

PARAM_SPECS: Dict[str, List[Tuple]] = {
    "sine": _TRIG_SPEC,
    "cosine": _TRIG_SPEC,
    "custom": [
        ("expression", "f(x) =", "text", None, None, None, None, ""),
        ("x_min", "X min", "float", -50.0, 50.0, 0.01, 3, ""),
        ("x_max", "X max", "float", -50.0, 50.0, 0.01, 3, ""),
    ],
    "fibonacci": [
        ("modulo", "Modulo", "int", 2, 256, 1, None, ""),
        ("start_a", "Start A", "int", 0, 100, 1, None, ""),
        ("start_b", "Start B", "int", 0, 100, 1, None, ""),
    ],
    "primes": [
        ("modulo", "Modulo", "int", 2, 256, 1, None, ""),
        ("start_index", "Start Index", "int", 0, 1000, 1, None, ""),
    ],
    "collatz": [
        ("start_n", "Start N", "int", 2, 1000000, 1, None, ""),
    ],
    "logistic": [
        ("r", "Growth Rate (r)", "float", 0.0, 4.0, 0.001, 3, ""),
        ("x0", "Seed (x0)", "float", 0.0001, 0.9999, 0.0001, 4, ""),
        ("discard", "Discard (transient)", "int", 0, 2000, 1, None, ""),
    ],
    "lsystem": [
        ("axiom", "Axiom", "text", None, None, None, None, ""),
        ("rules", "Rules", "text", None, None, None, None, ""),
        ("iterations", "Iterations", "int", 1, 7, 1, None, ""),
        ("angle_step", "Angle Step", "int", 1, 24, 1, None, ""),
    ],
    "cellular": [
        ("rule_number", "Rule Number", "int", 0, 255, 1, None, ""),
        ("width", "Width", "int", 5, 201, 1, None, ""),
    ],
    "mandelbrot": [
        ("c_real_start", "C Real Start", "float", -2.0, 2.0, 0.01, 3, ""),
        ("c_imag_start", "C Imag Start", "float", -2.0, 2.0, 0.01, 3, ""),
        ("c_real_end", "C Real End", "float", -2.0, 2.0, 0.01, 3, ""),
        ("c_imag_end", "C Imag End", "float", -2.0, 2.0, 0.01, 3, ""),
        ("max_iter", "Max Iterations", "int", 5, 500, 1, None, ""),
    ],
}


# ---------------------------------------------------------------------------
# Small reusable widgets
# ---------------------------------------------------------------------------

class SliderSpinRow(QtWidgets.QWidget):
    """A labeled QSlider kept in sync with a spin box.

    Used for every numeric parameter so the UI satisfies the "sliders,
    dropdowns, and numeric input fields" requirement uniformly.
    """

    valueChanged = QtCore.Signal(object)

    def __init__(self, label: str, kind: str, minimum: float, maximum: float,
                 value: float, step: float = 1, decimals: int = 2,
                 suffix: str = "", parent=None):
        super().__init__(parent)
        self.kind = kind
        self.step = step if step else 1
        self.decimals = decimals if decimals is not None else 2
        self._minimum = minimum

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.label = QtWidgets.QLabel(label)
        self.label.setMinimumWidth(118)
        layout.addWidget(self.label)

        self.slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        layout.addWidget(self.slider, 3)

        if kind == "float":
            self.spin = QtWidgets.QDoubleSpinBox()
            self.spin.setDecimals(self.decimals)
            self.spin.setRange(minimum, maximum)
            self.spin.setSingleStep(self.step)
            if suffix:
                self.spin.setSuffix(suffix)
            self._slider_steps = max(1, int(round((maximum - minimum) / self.step)))
            self.slider.setRange(0, self._slider_steps)
        else:
            self.spin = QtWidgets.QSpinBox()
            self.spin.setRange(int(minimum), int(maximum))
            self.spin.setSingleStep(int(self.step))
            if suffix:
                self.spin.setSuffix(suffix)
            self.slider.setRange(int(minimum), int(maximum))

        self.spin.setMinimumWidth(80)
        self.spin.setMaximumWidth(90)
        layout.addWidget(self.spin)

        self.set_value(value, emit=False)

        self.slider.valueChanged.connect(self._on_slider_changed)
        self.spin.valueChanged.connect(self._on_spin_changed)

    # -- slider/spin synchronization -------------------------------------
    def _on_slider_changed(self, pos: int) -> None:
        if self.kind == "float":
            value = round(self._minimum + pos * self.step, self.decimals)
        else:
            value = pos
        self.spin.blockSignals(True)
        self.spin.setValue(value)
        self.spin.blockSignals(False)
        self.valueChanged.emit(value)

    def _on_spin_changed(self, value) -> None:
        if self.kind == "float":
            pos = int(round((value - self._minimum) / self.step))
        else:
            pos = int(value)
        self.slider.blockSignals(True)
        self.slider.setValue(pos)
        self.slider.blockSignals(False)
        self.valueChanged.emit(value)

    def value(self):
        return self.spin.value()

    def set_value(self, value, emit: bool = True) -> None:
        if self.kind == "float":
            pos = int(round((value - self._minimum) / self.step))
        else:
            pos = int(value)
        self.slider.blockSignals(True)
        self.spin.blockSignals(True)
        self.slider.setValue(pos)
        self.spin.setValue(value)
        self.slider.blockSignals(False)
        self.spin.blockSignals(False)
        if emit:
            self.valueChanged.emit(value)


class ParamPanel(QtWidgets.QWidget):
    """Dynamically rebuilt panel of controls driven by ``PARAM_SPECS``."""

    paramsChanged = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QtWidgets.QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._controls: Dict[str, QtWidgets.QWidget] = {}
        self.source_type: Optional[str] = None

    def set_source_type(self, source_type: str, params: Optional[Dict] = None) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._controls = {}
        self.source_type = source_type

        specs = PARAM_SPECS.get(source_type, [])
        values = dict(mg.DEFAULT_PARAMS.get(source_type, {}))
        if params:
            values.update(params)

        for key, label, kind, mn, mx, step, decimals, suffix in specs:
            if kind == "text":
                row = QtWidgets.QWidget()
                row_layout = QtWidgets.QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                lab = QtWidgets.QLabel(label)
                lab.setMinimumWidth(118)
                row_layout.addWidget(lab)
                edit = QtWidgets.QLineEdit(str(values.get(key, "")))
                edit.textChanged.connect(lambda _t=None: self.paramsChanged.emit())
                row_layout.addWidget(edit)
                self._layout.addWidget(row)
                self._controls[key] = edit
            else:
                default = mn if mn is not None else 0
                value = values.get(key, default)
                row = SliderSpinRow(label, kind, mn, mx, value, step or 1,
                                     decimals if decimals is not None else 2,
                                     suffix or "")
                row.valueChanged.connect(lambda _v=None: self.paramsChanged.emit())
                self._layout.addWidget(row)
                self._controls[key] = row

    def get_params(self) -> Dict:
        result = {}
        for key, ctrl in self._controls.items():
            if isinstance(ctrl, QtWidgets.QLineEdit):
                result[key] = ctrl.text()
            else:
                result[key] = ctrl.value()
        return result


class MusicParamsPanel(QtWidgets.QWidget):
    """Controls for ``math_generators.MusicParams``."""

    paramsChanged = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        scale_row = QtWidgets.QHBoxLayout()
        scale_row.addWidget(QtWidgets.QLabel("Scale"))
        self.scale_combo = QtWidgets.QComboBox()
        self.scale_combo.addItems(list(mg.SCALES.keys()))
        scale_row.addWidget(self.scale_combo, 2)
        scale_row.addWidget(QtWidgets.QLabel("Key"))
        self.key_combo = QtWidgets.QComboBox()
        self.key_combo.addItems(list(mg.KEYS.keys()))
        scale_row.addWidget(self.key_combo, 1)
        layout.addLayout(scale_row)

        self.octave_min = SliderSpinRow("Octave Min", "int", 0, 8, 3)
        self.octave_max = SliderSpinRow("Octave Max", "int", 0, 8, 5)
        self.velocity_min = SliderSpinRow("Velocity Min", "int", 1, 127, 60)
        self.velocity_max = SliderSpinRow("Velocity Max", "int", 1, 127, 110)
        self.gate = SliderSpinRow("Gate (length %)", "float", 0.05, 1.0, 0.9, 0.01, 2)

        for w in (self.octave_min, self.octave_max, self.velocity_min,
                  self.velocity_max, self.gate):
            layout.addWidget(w)

        self.scale_combo.currentIndexChanged.connect(lambda _i: self.paramsChanged.emit())
        self.key_combo.currentIndexChanged.connect(lambda _i: self.paramsChanged.emit())
        for w in (self.octave_min, self.octave_max, self.velocity_min,
                  self.velocity_max, self.gate):
            w.valueChanged.connect(lambda _v=None: self.paramsChanged.emit())

    def get_music_params(self) -> mg.MusicParams:
        return mg.MusicParams(
            scale=self.scale_combo.currentText(),
            key=self.key_combo.currentText(),
            octave_min=int(self.octave_min.value()),
            octave_max=max(int(self.octave_max.value()), int(self.octave_min.value())),
            velocity_min=int(self.velocity_min.value()),
            velocity_max=max(int(self.velocity_max.value()), int(self.velocity_min.value())),
            gate=float(self.gate.value()),
        )

    def set_music_params(self, mp: mg.MusicParams) -> None:
        idx = self.scale_combo.findText(mp.scale)
        if idx >= 0:
            self.scale_combo.setCurrentIndex(idx)
        idx = self.key_combo.findText(mp.key)
        if idx >= 0:
            self.key_combo.setCurrentIndex(idx)
        self.octave_min.set_value(mp.octave_min, emit=False)
        self.octave_max.set_value(mp.octave_max, emit=False)
        self.velocity_min.set_value(mp.velocity_min, emit=False)
        self.velocity_max.set_value(mp.velocity_max, emit=False)
        self.gate.set_value(mp.gate, emit=False)


class RhythmParamsPanel(QtWidgets.QWidget):
    """Controls for ``math_generators.RhythmParams``."""

    paramsChanged = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        mode_row = QtWidgets.QHBoxLayout()
        mode_row.addWidget(QtWidgets.QLabel("Rhythm Mode"))
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItem("Uniform", "uniform")
        self.mode_combo.addItem("Derived from values", "derived")
        self.mode_combo.addItem("Secondary source", "secondary")
        mode_row.addWidget(self.mode_combo)
        layout.addLayout(mode_row)

        length_row = QtWidgets.QHBoxLayout()
        length_row.addWidget(QtWidgets.QLabel("Note Length"))
        self.base_length_combo = QtWidgets.QComboBox()
        self.base_length_combo.addItems(mg.NOTE_LENGTH_ORDER)
        self.base_length_combo.setCurrentText("1/8")
        length_row.addWidget(self.base_length_combo)
        layout.addLayout(length_row)

        mult_row = QtWidgets.QHBoxLayout()
        mult_row.addWidget(QtWidgets.QLabel("Multipliers"))
        self.multipliers_edit = QtWidgets.QLineEdit("0.5, 1.0, 1.5, 2.0")
        self.multipliers_edit.setToolTip(
            "Comma-separated note-length multipliers used by the "
            "'Derived' and 'Secondary source' rhythm modes."
        )
        mult_row.addWidget(self.multipliers_edit)
        layout.addLayout(mult_row)

        self.secondary_group = QtWidgets.QGroupBox("Secondary Rhythm Source")
        sec_layout = QtWidgets.QVBoxLayout(self.secondary_group)
        self.secondary_source_combo = QtWidgets.QComboBox()
        for sid, name in mg.SOURCE_TYPES:
            self.secondary_source_combo.addItem(name, sid)
        sec_layout.addWidget(self.secondary_source_combo)
        self.secondary_params_panel = ParamPanel()
        sec_layout.addWidget(self.secondary_params_panel)
        layout.addWidget(self.secondary_group)

        self.secondary_source_combo.currentIndexChanged.connect(self._on_secondary_source_changed)
        self._on_secondary_source_changed(0)

        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self._on_mode_changed(0)

        # propagate every change as a single signal
        self.mode_combo.currentIndexChanged.connect(lambda _i: self.paramsChanged.emit())
        self.base_length_combo.currentIndexChanged.connect(lambda _i: self.paramsChanged.emit())
        self.multipliers_edit.textChanged.connect(lambda _t: self.paramsChanged.emit())
        self.secondary_source_combo.currentIndexChanged.connect(lambda _i: self.paramsChanged.emit())
        self.secondary_params_panel.paramsChanged.connect(self.paramsChanged.emit)

    def _on_mode_changed(self, _idx: int) -> None:
        mode = self.mode_combo.currentData()
        self.multipliers_edit.setEnabled(mode in ("derived", "secondary"))
        self.secondary_group.setVisible(mode == "secondary")

    def _on_secondary_source_changed(self, _idx: int) -> None:
        sid = self.secondary_source_combo.currentData()
        self.secondary_params_panel.set_source_type(sid)

    def _parse_multipliers(self) -> List[float]:
        result = []
        for part in self.multipliers_edit.text().split(","):
            part = part.strip()
            if not part:
                continue
            try:
                value = float(part)
            except ValueError:
                continue
            if value > 0:
                result.append(value)
        return result or [1.0]

    def get_rhythm_params(self) -> mg.RhythmParams:
        return mg.RhythmParams(
            mode=self.mode_combo.currentData(),
            base_length=self.base_length_combo.currentText(),
            multipliers=tuple(self._parse_multipliers()),
            secondary_source=self.secondary_source_combo.currentData(),
            secondary_params=self.secondary_params_panel.get_params(),
        )

    def set_rhythm_params(self, rp: mg.RhythmParams) -> None:
        idx = self.mode_combo.findData(rp.mode)
        if idx >= 0:
            self.mode_combo.setCurrentIndex(idx)
        idx = self.base_length_combo.findText(rp.base_length)
        if idx >= 0:
            self.base_length_combo.setCurrentIndex(idx)
        self.multipliers_edit.setText(", ".join(str(m) for m in rp.multipliers))
        idx = self.secondary_source_combo.findData(rp.secondary_source)
        if idx >= 0:
            self.secondary_source_combo.setCurrentIndex(idx)
        self.secondary_params_panel.set_source_type(rp.secondary_source, rp.secondary_params)


# ---------------------------------------------------------------------------
# Layer widget
# ---------------------------------------------------------------------------

class LayerWidget(QtWidgets.QFrame):
    """One generator "layer": source type + function/music/rhythm settings."""

    changed = QtCore.Signal()
    removeRequested = QtCore.Signal(object)

    def __init__(self, index: int, parent=None):
        super().__init__(parent)
        self.index = index
        self.setObjectName("LayerWidget")
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)

        header = QtWidgets.QHBoxLayout()

        self.collapse_btn = QtWidgets.QToolButton()
        self.collapse_btn.setCheckable(True)
        self.collapse_btn.setChecked(True)
        self.collapse_btn.setText("\u25be")
        self.collapse_btn.setFixedSize(22, 22)
        self.collapse_btn.toggled.connect(self._on_collapse_toggled)
        header.addWidget(self.collapse_btn)

        self.color_label = QtWidgets.QLabel()
        self.color_label.setFixedSize(14, 14)
        header.addWidget(self.color_label)

        self.enabled_check = QtWidgets.QCheckBox()
        self.enabled_check.setChecked(True)
        self.enabled_check.setToolTip("Include this layer in the output")
        header.addWidget(self.enabled_check)

        self.name_edit = QtWidgets.QLineEdit(f"Layer {index + 1}")
        header.addWidget(self.name_edit, 1)

        self.source_combo = QtWidgets.QComboBox()
        for sid, name in mg.SOURCE_TYPES:
            self.source_combo.addItem(name, sid)
        self.source_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.source_combo.setMinimumContentsLength(11)
        header.addWidget(self.source_combo, 1)

        self.remove_btn = QtWidgets.QToolButton()
        self.remove_btn.setText("\u2715")
        self.remove_btn.setToolTip("Remove this layer")
        self.remove_btn.setFixedSize(22, 22)
        header.addWidget(self.remove_btn)

        outer.addLayout(header)

        self.content = QtWidgets.QWidget()
        content_layout = QtWidgets.QVBoxLayout(self.content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(6)

        func_group = QtWidgets.QGroupBox("Function Settings")
        func_layout = QtWidgets.QVBoxLayout(func_group)
        self.param_panel = ParamPanel()
        func_layout.addWidget(self.param_panel)
        content_layout.addWidget(func_group)

        music_group = QtWidgets.QGroupBox("Musical Settings")
        music_layout = QtWidgets.QVBoxLayout(music_group)
        self.music_panel = MusicParamsPanel()
        music_layout.addWidget(self.music_panel)
        content_layout.addWidget(music_group)

        rhythm_group = QtWidgets.QGroupBox("Rhythm Settings")
        rhythm_layout = QtWidgets.QVBoxLayout(rhythm_group)
        self.rhythm_panel = RhythmParamsPanel()
        rhythm_layout.addWidget(self.rhythm_panel)
        content_layout.addWidget(rhythm_group)

        outer.addWidget(self.content)

        self._update_color_swatch()

        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        self._on_source_changed(0)

        self.enabled_check.toggled.connect(lambda _c: self.changed.emit())
        self.name_edit.editingFinished.connect(lambda: self.changed.emit())
        self.param_panel.paramsChanged.connect(self.changed.emit)
        self.music_panel.paramsChanged.connect(self.changed.emit)
        self.rhythm_panel.paramsChanged.connect(self.changed.emit)
        self.remove_btn.clicked.connect(lambda: self.removeRequested.emit(self))

    # -- helpers ------------------------------------------------------------
    def _on_collapse_toggled(self, checked: bool) -> None:
        self.content.setVisible(checked)
        self.collapse_btn.setText("\u25be" if checked else "\u25b8")

    def _on_source_changed(self, _idx: int) -> None:
        source_type = self.source_combo.currentData()
        self.source_combo.setToolTip(self.source_combo.currentText())
        self.param_panel.set_source_type(source_type)
        self.changed.emit()

    def _update_color_swatch(self) -> None:
        c = layer_color(self.index)
        self.color_label.setStyleSheet(
            f"background-color: rgb({c.red()},{c.green()},{c.blue()});"
            f"border-radius: 3px; border: 1px solid {BORDER_LIGHT};"
        )

    def set_index(self, index: int) -> None:
        self.index = index
        self._update_color_swatch()

    # -- preset (de)serialization -------------------------------------------
    def get_config(self) -> Dict:
        return {
            "name": self.name_edit.text(),
            "enabled": self.enabled_check.isChecked(),
            "source_type": self.source_combo.currentData(),
            "source_params": self.param_panel.get_params(),
            "music": asdict(self.music_panel.get_music_params()),
            "rhythm": asdict(self.rhythm_panel.get_rhythm_params()),
        }

    def set_config(self, data: Dict) -> None:
        self.name_edit.setText(data.get("name", self.name_edit.text()))
        self.enabled_check.setChecked(data.get("enabled", True))

        source_type = data.get("source_type", "sine")
        idx = self.source_combo.findData(source_type)
        if idx >= 0:
            self.source_combo.blockSignals(True)
            self.source_combo.setCurrentIndex(idx)
            self.source_combo.blockSignals(False)
        self.param_panel.set_source_type(source_type, data.get("source_params"))

        music_data = data.get("music", {})
        try:
            self.music_panel.set_music_params(mg.MusicParams(**music_data))
        except TypeError:
            pass

        rhythm_data = data.get("rhythm", {})
        rp = mg.RhythmParams(
            mode=rhythm_data.get("mode", "uniform"),
            base_length=rhythm_data.get("base_length", "1/8"),
            multipliers=tuple(rhythm_data.get("multipliers", (0.5, 1.0, 1.5, 2.0))),
            secondary_source=rhythm_data.get("secondary_source", "sine"),
            secondary_params=rhythm_data.get("secondary_params", {}),
        )
        self.rhythm_panel.set_rhythm_params(rp)
        self.changed.emit()


# ---------------------------------------------------------------------------
# Background generation worker
# ---------------------------------------------------------------------------

class GenerationWorker(QtCore.QThread):
    """Runs the (potentially expensive) generation pipeline off the UI thread."""

    resultReady = QtCore.Signal(list, list, float)
    errorOccurred = QtCore.Signal(str)

    def __init__(self, layer_configs: List[Dict], bpm: float,
                 time_sig: Tuple[int, int], num_bars: int, max_notes: int,
                 parent=None):
        super().__init__(parent)
        self.layer_configs = layer_configs
        self.bpm = bpm
        self.time_sig = time_sig
        self.num_bars = num_bars
        self.max_notes = max(1, max_notes)

    def run(self) -> None:
        beats_per_bar = self.time_sig[0] * (4.0 / self.time_sig[1])
        total_beats = max(0.25, self.num_bars * beats_per_bar)

        all_notes: List[mg.Note] = []
        layer_results: List[Dict] = []
        errors: List[str] = []

        sample_count = max(self.max_notes * 2, 64)

        for idx, cfg in enumerate(self.layer_configs):
            if not cfg.get("enabled", True):
                continue
            name = cfg.get("name") or f"Layer {idx + 1}"
            try:
                source_type = cfg["source_type"]
                source_params = cfg.get("source_params", {})
                music = mg.MusicParams(**cfg.get("music", {}))

                rhythm_data = cfg.get("rhythm", {})
                rhythm = mg.RhythmParams(
                    mode=rhythm_data.get("mode", "uniform"),
                    base_length=rhythm_data.get("base_length", "1/8"),
                    multipliers=tuple(rhythm_data.get("multipliers", (0.5, 1.0, 1.5, 2.0))),
                    secondary_source=rhythm_data.get("secondary_source", "sine"),
                    secondary_params=rhythm_data.get("secondary_params", {}),
                )

                gen = mg.generate_sequence(source_type, source_params, sample_count)
                notes = mg.build_note_sequence(gen, music, rhythm, total_beats,
                                                self.max_notes, layer=idx)
                all_notes.extend(notes)
                layer_results.append({
                    "index": idx,
                    "name": name,
                    "source_type": source_type,
                    "plot_x": gen.plot_x,
                    "plot_y": gen.plot_y,
                    "info": gen.info,
                    "note_count": len(notes),
                })
            except Exception as exc:  # noqa: BLE001 - surface to UI
                errors.append(f"{name}: {exc}")

        self.resultReady.emit(layer_results, all_notes, total_beats)
        if errors:
            self.errorOccurred.emit("  |  ".join(errors))


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class MainWindow(QtWidgets.QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Math MIDI Studio")
        self.resize(1480, 920)

        self.layer_widgets: List[LayerWidget] = []
        self.current_notes: List[mg.Note] = []
        self.current_total_beats: float = 16.0
        self._channel_for_layer: Dict[int, int] = {}

        self._gen_worker: Optional[GenerationWorker] = None
        self._regen_pending = False

        self.engine = PlaybackEngine(self)
        self.engine.positionChanged.connect(self._on_position_changed)
        self.engine.finishedPlayback.connect(self._on_playback_finished)
        self.engine.statusChanged.connect(self._on_engine_status)

        self._regen_timer = QtCore.QTimer(self)
        self._regen_timer.setSingleShot(True)
        self._regen_timer.setInterval(250)
        self._regen_timer.timeout.connect(self._start_generation)

        self._build_toolbar()
        self._build_ui()
        self._build_statusbar()
        self.setStyleSheet(DARK_STYLESHEET)

        self._add_layer()
        self._on_engine_status(self.engine.status)
        self._trigger_regenerate()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root_layout = QtWidgets.QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_sidebar(), 0)
        root_layout.addWidget(self._build_main_area(), 1)

    def _build_toolbar(self) -> None:
        toolbar = QtWidgets.QToolBar("Main")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        title_label = QtWidgets.QLabel("Math MIDI Studio")
        title_label.setObjectName("TitleLabel")
        toolbar.addWidget(title_label)
        toolbar.addSeparator()

        export_action = QtGui.QAction("Export MIDI\u2026", self)
        export_action.triggered.connect(self._on_export)
        toolbar.addAction(export_action)

        toolbar.addSeparator()

        save_preset_action = QtGui.QAction("Save Preset\u2026", self)
        save_preset_action.triggered.connect(self._on_save_preset)
        toolbar.addAction(save_preset_action)

        load_preset_action = QtGui.QAction("Load Preset\u2026", self)
        load_preset_action.triggered.connect(self._on_load_preset)
        toolbar.addAction(load_preset_action)

        toolbar.addSeparator()

        self.separate_tracks_check = QtWidgets.QCheckBox("Separate MIDI track per layer")
        self.separate_tracks_check.setChecked(True)
        toolbar.addWidget(self.separate_tracks_check)

        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        toolbar.addWidget(spacer)

        toolbar.addWidget(QtWidgets.QLabel("GM Program"))
        self.program_spin = QtWidgets.QSpinBox()
        self.program_spin.setRange(0, 127)
        self.program_spin.setToolTip("General MIDI instrument number used on export (0 = Acoustic Grand Piano)")
        toolbar.addWidget(self.program_spin)

    def _build_sidebar(self) -> QtWidgets.QWidget:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(420)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)

        container = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # -- Global / rhythm settings ---------------------------------
        global_group = QtWidgets.QGroupBox("Global Settings")
        g_layout = QtWidgets.QVBoxLayout(global_group)

        self.bpm_row = SliderSpinRow("BPM", "float", 20.0, 300.0, 120.0, 1.0, 1, "")
        g_layout.addWidget(self.bpm_row)

        ts_row = QtWidgets.QHBoxLayout()
        ts_row.addWidget(QtWidgets.QLabel("Time Signature"))
        self.time_sig_num = QtWidgets.QSpinBox()
        self.time_sig_num.setRange(1, 32)
        self.time_sig_num.setValue(4)
        ts_row.addWidget(self.time_sig_num)
        ts_row.addWidget(QtWidgets.QLabel("/"))
        self.time_sig_den = QtWidgets.QComboBox()
        self.time_sig_den.addItems(["1", "2", "4", "8", "16", "32"])
        self.time_sig_den.setCurrentText("4")
        ts_row.addWidget(self.time_sig_den)
        ts_row.addStretch(1)
        g_layout.addLayout(ts_row)

        self.num_bars_row = SliderSpinRow("Bars (loop length)", "int", 1, 64, 4)
        g_layout.addWidget(self.num_bars_row)

        self.max_notes_row = SliderSpinRow("Max Notes / Layer", "int", 1, 512, 64)
        g_layout.addWidget(self.max_notes_row)

        color_row = QtWidgets.QHBoxLayout()
        color_row.addWidget(QtWidgets.QLabel("Piano Roll Color"))
        self.color_mode_combo = QtWidgets.QComboBox()
        self.color_mode_combo.addItem("By Velocity", "velocity")
        self.color_mode_combo.addItem("By Layer", "layer")
        color_row.addWidget(self.color_mode_combo)
        color_row.addStretch(1)
        g_layout.addLayout(color_row)

        layout.addWidget(global_group)

        # -- Layers ------------------------------------------------------
        layers_group = QtWidgets.QGroupBox("Layers")
        self.layers_layout = QtWidgets.QVBoxLayout(layers_group)
        self.layers_layout.setSpacing(8)
        self.add_layer_btn = QtWidgets.QPushButton("+ Add Layer")
        self.layers_layout.addWidget(self.add_layer_btn)

        layout.addWidget(layers_group)
        layout.addStretch(1)

        # -- wiring --------------------------------------------------------
        self.bpm_row.valueChanged.connect(self._on_global_changed)
        self.time_sig_num.valueChanged.connect(self._on_global_changed)
        self.time_sig_den.currentIndexChanged.connect(self._on_global_changed)
        self.num_bars_row.valueChanged.connect(self._on_global_changed)
        self.max_notes_row.valueChanged.connect(self._on_global_changed)
        self.color_mode_combo.currentIndexChanged.connect(self._on_color_mode_changed)
        self.add_layer_btn.clicked.connect(self._on_add_layer_clicked)

        scroll.setWidget(container)
        return scroll

    def _build_main_area(self) -> QtWidgets.QWidget:
        container = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        plot_group = QtWidgets.QGroupBox("Raw Function Curve(s)")
        plot_layout = QtWidgets.QVBoxLayout(plot_group)
        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setBackground(BG_DARK)
        self.plot_widget.showGrid(x=True, y=True, alpha=0.15)
        self.plot_widget.setLabel("bottom", "x")
        self.plot_widget.setLabel("left", "value")
        self.plot_widget.setMinimumHeight(150)
        self.plot_widget.setMaximumHeight(220)
        self.plot_legend = self.plot_widget.addLegend()
        plot_layout.addWidget(self.plot_widget)
        layout.addWidget(plot_group, 0)

        roll_group = QtWidgets.QGroupBox("Piano Roll")
        roll_layout = QtWidgets.QVBoxLayout(roll_group)
        self.piano_roll = PianoRollWidget()
        roll_layout.addWidget(self.piano_roll)
        layout.addWidget(roll_group, 1)

        layout.addWidget(self._build_transport())

        self.piano_roll.seekRequested.connect(self._on_seek_requested)

        return container

    def _build_transport(self) -> QtWidgets.QWidget:
        bar = QtWidgets.QFrame()
        bar.setObjectName("TransportBar")
        layout = QtWidgets.QHBoxLayout(bar)
        layout.setContentsMargins(10, 6, 10, 6)

        self.play_btn = QtWidgets.QToolButton()
        self.play_btn.setText("\u25b6")
        self.play_btn.setToolTip("Play")

        self.pause_btn = QtWidgets.QToolButton()
        self.pause_btn.setText("\u23f8")
        self.pause_btn.setToolTip("Pause")

        self.stop_btn = QtWidgets.QToolButton()
        self.stop_btn.setText("\u25a0")
        self.stop_btn.setToolTip("Stop")

        for w in (self.play_btn, self.pause_btn, self.stop_btn):
            w.setFixedSize(36, 28)
            layout.addWidget(w)

        self.loop_check = QtWidgets.QCheckBox("Loop")
        self.loop_check.setChecked(True)
        layout.addWidget(self.loop_check)

        layout.addSpacing(20)
        self.position_label = QtWidgets.QLabel("Bar 1 : Beat 1.00  /  4 bars")
        self.position_label.setMinimumWidth(220)
        layout.addWidget(self.position_label)

        layout.addStretch(1)

        self.sf_btn = QtWidgets.QPushButton("Load SoundFont (.sf2)\u2026")
        layout.addWidget(self.sf_btn)

        self.audio_status_label = QtWidgets.QLabel()
        self.audio_status_label.setObjectName("AudioStatusLabel")
        layout.addWidget(self.audio_status_label)

        self.play_btn.clicked.connect(self._on_play)
        self.pause_btn.clicked.connect(self._on_pause)
        self.stop_btn.clicked.connect(self._on_stop)
        self.loop_check.toggled.connect(self._on_loop_toggled)
        self.sf_btn.clicked.connect(self._on_load_soundfont)

        return bar

    def _build_statusbar(self) -> None:
        self.status_bar = QtWidgets.QStatusBar()
        self.setStatusBar(self.status_bar)

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setFixedWidth(140)
        self.progress_bar.setFixedHeight(14)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        self.status_bar.addPermanentWidget(self.progress_bar)
        self.status_bar.showMessage("Ready")

    # ------------------------------------------------------------------
    # Layer management
    # ------------------------------------------------------------------
    def _on_add_layer_clicked(self) -> None:
        self._add_layer()

    def _add_layer(self, config: Optional[Dict] = None,
                    source_type: Optional[str] = None) -> LayerWidget:
        index = len(self.layer_widgets)
        widget = LayerWidget(index)

        if source_type is not None and config is None:
            idx = widget.source_combo.findData(source_type)
            if idx >= 0:
                widget.source_combo.setCurrentIndex(idx)

        if config is not None:
            widget.set_config(config)

        widget.changed.connect(self._trigger_regenerate)
        widget.removeRequested.connect(self._remove_layer)

        insert_pos = max(0, self.layers_layout.count() - 1)
        self.layers_layout.insertWidget(insert_pos, widget)
        self.layer_widgets.append(widget)
        self._trigger_regenerate()
        return widget

    def _remove_layer(self, widget: LayerWidget) -> None:
        if len(self.layer_widgets) <= 1:
            self.status_bar.showMessage("At least one layer is required.", 3000)
            return
        self.layer_widgets.remove(widget)
        self.layers_layout.removeWidget(widget)
        widget.setParent(None)
        widget.deleteLater()
        for i, w in enumerate(self.layer_widgets):
            w.set_index(i)
        self._trigger_regenerate()

    def _clear_layers(self) -> None:
        for w in list(self.layer_widgets):
            self.layers_layout.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
        self.layer_widgets.clear()

    # ------------------------------------------------------------------
    # Generation pipeline
    # ------------------------------------------------------------------
    def _on_global_changed(self, *_args) -> None:
        self._trigger_regenerate()

    def _on_color_mode_changed(self, _idx: int) -> None:
        self.piano_roll.set_color_mode(self.color_mode_combo.currentData())

    def _trigger_regenerate(self, *_args) -> None:
        self._regen_timer.start()

    def _current_time_sig(self) -> Tuple[int, int]:
        return (int(self.time_sig_num.value()), int(self.time_sig_den.currentText()))

    def _start_generation(self) -> None:
        if self._gen_worker is not None and self._gen_worker.isRunning():
            self._regen_pending = True
            return

        configs = [w.get_config() for w in self.layer_widgets]
        bpm = float(self.bpm_row.value())
        time_sig = self._current_time_sig()
        num_bars = int(self.num_bars_row.value())
        max_notes = int(self.max_notes_row.value())

        self.progress_bar.setVisible(True)
        self.status_bar.showMessage("Generating\u2026")

        worker = GenerationWorker(configs, bpm, time_sig, num_bars, max_notes)
        worker.resultReady.connect(self._on_generation_ready)
        worker.errorOccurred.connect(self._on_generation_error)
        worker.finished.connect(self._on_worker_finished)
        self._gen_worker = worker
        worker.start()

    def _on_worker_finished(self) -> None:
        self.progress_bar.setVisible(False)
        if self._regen_pending:
            self._regen_pending = False
            self._start_generation()

    def _on_generation_error(self, message: str) -> None:
        self.status_bar.showMessage(f"Generation issue \u2014 {message}", 8000)

    def _on_generation_ready(self, layer_results: List[Dict],
                              notes: List[mg.Note], total_beats: float) -> None:
        self.current_notes = notes
        self.current_total_beats = total_beats

        bpm = float(self.bpm_row.value())
        time_sig = self._current_time_sig()
        color_mode = self.color_mode_combo.currentData()

        self.piano_roll.set_data(notes, total_beats, time_sig, bpm, color_mode)

        self.plot_widget.clear()
        if self.plot_legend is not None:
            self.plot_legend.clear()
        for lr in layer_results:
            c = layer_color(lr["index"])
            pen = pg.mkPen(color=(c.red(), c.green(), c.blue()), width=2)
            self.plot_widget.plot(lr["plot_x"], lr["plot_y"], pen=pen, name=lr["name"])

        self._channel_for_layer = {lr["index"]: lr["index"] % 16 for lr in layer_results}
        loop = self.loop_check.isChecked()
        self.engine.set_data(notes, bpm, total_beats, loop, self._channel_for_layer)

        n_layers = len(layer_results)
        self.status_bar.showMessage(
            f"Ready \u2014 {len(notes)} notes across {n_layers} "
            f"layer{'s' if n_layers != 1 else ''}, {total_beats:.2f} beats", 5000)
        self._update_position_label(0.0)

    # ------------------------------------------------------------------
    # Transport / playback
    # ------------------------------------------------------------------
    def _on_play(self) -> None:
        if not self.current_notes:
            self.status_bar.showMessage("Nothing to play yet \u2014 add a layer first.", 3000)
            return
        self.engine.play()

    def _on_pause(self) -> None:
        self.engine.pause()

    def _on_stop(self) -> None:
        self.engine.stop()
        self.piano_roll.set_playhead(0.0)
        self._update_position_label(0.0)

    def _on_loop_toggled(self, checked: bool) -> None:
        self.engine.set_loop(checked)

    def _on_seek_requested(self, beats: float) -> None:
        self.engine.seek(beats)
        self.piano_roll.set_playhead(beats)
        self._update_position_label(beats)

    def _on_position_changed(self, beats: float) -> None:
        self.piano_roll.set_playhead(beats, follow=True)
        self._update_position_label(beats)

    def _on_playback_finished(self) -> None:
        self.piano_roll.set_playhead(0.0)
        self._update_position_label(0.0)

    def _update_position_label(self, beats: float) -> None:
        num = max(1, int(self.time_sig_num.value()))
        total_bars = max(1, int(self.num_bars_row.value()))
        bar = int(beats // num) + 1
        beat_in_bar = (beats % num) + 1.0
        self.position_label.setText(
            f"Bar {bar} : Beat {beat_in_bar:.2f}  /  {total_bars} bars")

    # ------------------------------------------------------------------
    # SoundFont / audio status
    # ------------------------------------------------------------------
    def _on_engine_status(self, status: str) -> None:
        self.audio_status_label.setText(status)
        if self.engine.audio_available:
            self.audio_status_label.setStyleSheet(f"color: {OK};")
        else:
            self.audio_status_label.setStyleSheet(f"color: {WARN};")

    def _on_load_soundfont(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Load SoundFont", "", "SoundFont Files (*.sf2);;All Files (*)")
        if not path:
            return
        ok = self.engine.load_soundfont(path)
        if ok:
            self.status_bar.showMessage(f"Loaded SoundFont: {os.path.basename(path)}", 4000)
            if self.current_notes:
                bpm = float(self.bpm_row.value())
                self.engine.set_data(self.current_notes, bpm, self.current_total_beats,
                                      self.loop_check.isChecked(), self._channel_for_layer)
        else:
            self.status_bar.showMessage("Failed to load SoundFont.", 5000)

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    def _on_export(self) -> None:
        if not self.current_notes:
            QtWidgets.QMessageBox.information(
                self, "Export MIDI", "Nothing to export yet \u2014 generate a sequence first.")
            return

        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export MIDI", "math_midi_export.mid", "MIDI Files (*.mid)")
        if not path:
            return
        if not path.lower().endswith(".mid"):
            path += ".mid"

        bpm = float(self.bpm_row.value())
        time_sig = self._current_time_sig()
        separate = self.separate_tracks_check.isChecked()
        program = int(self.program_spin.value())

        try:
            mb.export_midi(self.current_notes, path, bpm=bpm, time_sig=time_sig,
                            separate_tracks_by_layer=separate, program=program)
            self.status_bar.showMessage(
                f"Exported {len(self.current_notes)} notes to {os.path.basename(path)}", 6000)
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.critical(self, "Export Error", str(exc))

    # ------------------------------------------------------------------
    # Presets
    # ------------------------------------------------------------------
    def _gather_preset(self) -> Dict:
        return {
            "version": 1,
            "global": {
                "bpm": float(self.bpm_row.value()),
                "time_sig_num": int(self.time_sig_num.value()),
                "time_sig_den": int(self.time_sig_den.currentText()),
                "num_bars": int(self.num_bars_row.value()),
                "max_notes": int(self.max_notes_row.value()),
                "color_mode": self.color_mode_combo.currentData(),
                "loop": self.loop_check.isChecked(),
                "program": int(self.program_spin.value()),
                "separate_tracks": self.separate_tracks_check.isChecked(),
            },
            "layers": [w.get_config() for w in self.layer_widgets],
        }

    def _apply_preset(self, data: Dict) -> None:
        g = data.get("global", {})

        self.bpm_row.set_value(float(g.get("bpm", 120.0)), emit=False)

        self.time_sig_num.blockSignals(True)
        self.time_sig_num.setValue(int(g.get("time_sig_num", 4)))
        self.time_sig_num.blockSignals(False)

        den = str(g.get("time_sig_den", 4))
        idx = self.time_sig_den.findText(den)
        if idx >= 0:
            self.time_sig_den.blockSignals(True)
            self.time_sig_den.setCurrentIndex(idx)
            self.time_sig_den.blockSignals(False)

        self.num_bars_row.set_value(int(g.get("num_bars", 4)), emit=False)
        self.max_notes_row.set_value(int(g.get("max_notes", 64)), emit=False)

        color_mode = g.get("color_mode", "velocity")
        idx = self.color_mode_combo.findData(color_mode)
        if idx >= 0:
            self.color_mode_combo.blockSignals(True)
            self.color_mode_combo.setCurrentIndex(idx)
            self.color_mode_combo.blockSignals(False)
        self.piano_roll.set_color_mode(self.color_mode_combo.currentData())

        self.loop_check.setChecked(bool(g.get("loop", True)))
        self.program_spin.setValue(int(g.get("program", 0)))
        self.separate_tracks_check.setChecked(bool(g.get("separate_tracks", True)))

        self._clear_layers()
        for layer_data in data.get("layers", []):
            self._add_layer(config=layer_data)
        if not self.layer_widgets:
            self._add_layer()

        self._trigger_regenerate()

    def _on_save_preset(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save Preset", "preset.json", "JSON Files (*.json)")
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            with open(path, "w") as f:
                json.dump(self._gather_preset(), f, indent=2)
            self.status_bar.showMessage(f"Preset saved to {os.path.basename(path)}", 4000)
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.critical(self, "Save Preset Error", str(exc))

    def _on_load_preset(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Load Preset", "", "JSON Files (*.json)")
        if not path:
            return
        try:
            with open(path) as f:
                data = json.load(f)
            self._apply_preset(data)
            self.status_bar.showMessage(f"Preset loaded from {os.path.basename(path)}", 4000)
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.critical(self, "Load Preset Error", str(exc))

    # ------------------------------------------------------------------
    def closeEvent(self, event: QtGui.QCloseEvent) -> None:  # noqa: N802
        try:
            self.engine.shutdown()
        except Exception:
            pass
        super().closeEvent(event)
