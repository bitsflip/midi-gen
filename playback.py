"""
playback.py
============

Threaded playback engine for the piano roll preview.

* ``SynthBackend`` wraps ``pyfluidsynth`` (module name ``fluidsynth``). If the
  package, the underlying libfluidsynth shared library, or a SoundFont
  (.sf2) file is unavailable, the backend silently becomes a no-op so the
  rest of the application (cursor animation, etc.) keeps working - the UI
  simply reports that audio preview is unavailable.

* ``PlaybackWorker`` is a ``QThread`` that walks through a list of
  ``math_generators.Note`` objects in real time (driven by a wall clock and
  the current BPM), triggering note on/off events on the synth backend and
  emitting ``positionChanged`` so the piano roll can move its playhead.

* ``PlaybackEngine`` is the small QObject-based facade used by
  ``main_window.py``: play / pause / stop / seek / loop / soundfont loading.
"""

from __future__ import annotations

import time
from typing import List, Optional, Dict

from PySide6.QtCore import QThread, QObject, Signal

from math_generators import Note
from midi_builder import beats_to_seconds

try:
    import fluidsynth  # pyfluidsynth
    _FLUIDSYNTH_IMPORT_ERROR: Optional[str] = None
except Exception as exc:  # pragma: no cover - depends on host system
    fluidsynth = None
    _FLUIDSYNTH_IMPORT_ERROR = str(exc)


# ---------------------------------------------------------------------------
# Audio backend
# ---------------------------------------------------------------------------

class SynthBackend:
    """Thin wrapper around pyfluidsynth with a silent fallback."""

    def __init__(self):
        self.synth = None
        self.sfid: Optional[int] = None
        self.available = False
        self.status = "Audio preview unavailable (pyfluidsynth not installed)."
        if fluidsynth is None:
            self.status = ("Audio preview unavailable: pyfluidsynth is not "
                            f"installed ({_FLUIDSYNTH_IMPORT_ERROR}).")

    def load_soundfont(self, path: str) -> bool:
        """(Re)initialise the synth with the given .sf2 SoundFont file."""
        self.unload()
        if fluidsynth is None:
            return False
        try:
            self.synth = fluidsynth.Synth()
            self.synth.start()  # default audio driver for the platform
            self.sfid = self.synth.sfload(path)
            if self.sfid == -1:
                raise RuntimeError("sfload() failed - is this a valid .sf2 file?")
            for ch in range(16):
                self.synth.program_select(ch, self.sfid, 0, 0)
            self.available = True
            self.status = f"Audio preview ready ({path})"
            return True
        except Exception as exc:
            self.available = False
            self.synth = None
            self.sfid = None
            self.status = f"Could not initialise audio: {exc}"
            return False

    def unload(self):
        if self.synth is not None:
            try:
                self.synth.delete()
            except Exception:
                pass
        self.synth = None
        self.sfid = None
        self.available = False

    def set_program(self, channel: int, program: int):
        if self.available:
            try:
                self.synth.program_select(channel, self.sfid, 0, max(0, min(127, program)))
            except Exception:
                pass

    def note_on(self, channel: int, pitch: int, velocity: int):
        if self.available:
            try:
                self.synth.noteon(channel, int(pitch), int(velocity))
            except Exception:
                pass

    def note_off(self, channel: int, pitch: int):
        if self.available:
            try:
                self.synth.noteoff(channel, int(pitch))
            except Exception:
                pass

    def all_notes_off(self):
        if self.available:
            for ch in range(16):
                try:
                    self.synth.cc(ch, 123, 0)
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Playback worker thread
# ---------------------------------------------------------------------------

class PlaybackWorker(QThread):
    """Walks through ``notes`` in real time and drives the synth backend."""

    positionChanged = Signal(float)   # current position in beats
    finishedPlayback = Signal()       # reached the end without looping

    TICK_MS = 10

    def __init__(self, synth: SynthBackend, parent=None):
        super().__init__(parent)
        self.synth = synth

        self._notes: List[Note] = []
        self._bpm: float = 120.0
        self._total_beats: float = 16.0
        self._loop: bool = False
        self._channel_for_layer: Dict[int, int] = {}

        self._running = True
        self._paused = True
        self._seek_to: Optional[float] = None
        self._cur_beats = 0.0

    # -- configuration, callable from the GUI thread -----------------

    def configure(self, notes: List[Note], bpm: float, total_beats: float,
                   loop: bool, channel_for_layer: Optional[Dict[int, int]] = None):
        self._notes = list(notes)
        self._bpm = max(1.0, float(bpm))
        self._total_beats = max(0.25, float(total_beats))
        self._loop = bool(loop)
        self._channel_for_layer = channel_for_layer or {}

    def play(self):
        self._paused = False

    def pause(self):
        self._paused = True
        self.synth.all_notes_off()

    def stop_playback(self):
        self._paused = True
        self._seek_to = 0.0
        self.synth.all_notes_off()

    def request_stop(self):
        self._running = False
        self._paused = False  # wake up the loop so it can exit promptly

    def seek(self, beats: float):
        self._seek_to = max(0.0, float(beats))

    def set_loop(self, loop: bool):
        self._loop = bool(loop)

    @property
    def position(self) -> float:
        return self._cur_beats

    # -- thread body ---------------------------------------------------

    def run(self):
        active: Dict[tuple, float] = {}  # (channel, pitch) -> end_beat
        last_wall = time.perf_counter()
        was_paused = True

        while self._running:
            if self._seek_to is not None:
                self._cur_beats = self._seek_to
                self._seek_to = None
                for (ch, pitch) in list(active.keys()):
                    self.synth.note_off(ch, pitch)
                active.clear()
                last_wall = time.perf_counter()

            if self._paused:
                if not was_paused:
                    self.synth.all_notes_off()
                    active.clear()
                was_paused = True
                self.msleep(self.TICK_MS)
                last_wall = time.perf_counter()
                continue

            if was_paused:
                last_wall = time.perf_counter()
            was_paused = False

            now = time.perf_counter()
            dt_sec = now - last_wall
            last_wall = now
            dt_beats = dt_sec * self._bpm / 60.0

            prev_beats = self._cur_beats
            new_beats = prev_beats + dt_beats

            for note in self._notes:
                if prev_beats <= note.start < new_beats:
                    ch = self._channel_for_layer.get(note.layer, note.layer % 16)
                    self.synth.note_on(ch, note.pitch, note.velocity)
                    active[(ch, note.pitch)] = note.start + note.sounding_duration

            for key, end_beat in list(active.items()):
                if prev_beats <= end_beat < new_beats:
                    self.synth.note_off(*key)
                    del active[key]

            self._cur_beats = new_beats
            self.positionChanged.emit(self._cur_beats)

            if self._cur_beats >= self._total_beats:
                for key in list(active.keys()):
                    self.synth.note_off(*key)
                active.clear()
                if self._loop:
                    self._cur_beats = 0.0
                    self.positionChanged.emit(0.0)
                else:
                    self._cur_beats = self._total_beats
                    self._paused = True
                    self.finishedPlayback.emit()

            self.msleep(self.TICK_MS)

        # cleanup on exit
        for key in list(active.keys()):
            self.synth.note_off(*key)


# ---------------------------------------------------------------------------
# Public engine facade
# ---------------------------------------------------------------------------

class PlaybackEngine(QObject):
    """Facade used by ``main_window.py``."""

    positionChanged = Signal(float)
    finishedPlayback = Signal()
    statusChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.synth = SynthBackend()
        self.worker = PlaybackWorker(self.synth)
        self.worker.positionChanged.connect(self.positionChanged)
        self.worker.finishedPlayback.connect(self.finishedPlayback)
        self.worker.start()  # idle (paused) until play() is called

    # -- soundfont -------------------------------------------------

    def load_soundfont(self, path: str) -> bool:
        ok = self.synth.load_soundfont(path)
        self.statusChanged.emit(self.synth.status)
        return ok

    @property
    def audio_available(self) -> bool:
        return self.synth.available

    @property
    def status(self) -> str:
        return self.synth.status

    # -- transport ---------------------------------------------------

    def set_data(self, notes: List[Note], bpm: float, total_beats: float,
                  loop: bool, channel_for_layer: Optional[Dict[int, int]] = None):
        self.worker.configure(notes, bpm, total_beats, loop, channel_for_layer)

    def play(self):
        self.worker.play()

    def pause(self):
        self.worker.pause()

    def stop(self):
        self.worker.stop_playback()

    def seek(self, beats: float):
        self.worker.seek(beats)

    def set_loop(self, loop: bool):
        self.worker.set_loop(loop)

    def shutdown(self):
        self.worker.request_stop()
        self.worker.wait(1000)
        self.synth.unload()
