"""
math_generators.py
===================

Mathematical sequence / function generators and mapping utilities that turn
raw numeric sequences into musical data (pitch, velocity, duration, start
time).

This module has NO Qt dependencies so it can be unit tested headlessly and
reused from a background QThread without touching the GUI.

Public API
----------
SOURCE_TYPES        : ordered list of (id, display name) for the UI
DEFAULT_PARAMS       : dict of default function-specific parameters per source
SCALES               : dict of scale name -> list of semitone offsets
KEYS                 : dict of key name -> semitone offset from C
NOTE_LENGTHS         : dict of note length name -> length in quarter-note beats

GenResult            : dataclass holding the raw curve + normalized values
generate_sequence()  : dispatch -> GenResult for a given source type
Note                  : dataclass describing a single MIDI-ready note
build_note_sequence() : GenResult + music/rhythm params -> list[Note]
note_name()          : MIDI note number -> "C#4" style name
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional
import numpy as np


# ---------------------------------------------------------------------------
# Music theory tables
# ---------------------------------------------------------------------------

SCALES: Dict[str, List[int]] = {
    "Major (Ionian)":      [0, 2, 4, 5, 7, 9, 11],
    "Natural Minor (Aeolian)": [0, 2, 3, 5, 7, 8, 10],
    "Harmonic Minor":      [0, 2, 3, 5, 7, 8, 11],
    "Melodic Minor":       [0, 2, 3, 5, 7, 9, 11],
    "Dorian":              [0, 2, 3, 5, 7, 9, 10],
    "Phrygian":            [0, 1, 3, 5, 7, 8, 10],
    "Lydian":              [0, 2, 4, 6, 7, 9, 11],
    "Mixolydian":          [0, 2, 4, 5, 7, 9, 10],
    "Locrian":             [0, 1, 3, 5, 6, 8, 10],
    "Major Pentatonic":    [0, 2, 4, 7, 9],
    "Minor Pentatonic":    [0, 3, 5, 7, 10],
    "Blues":               [0, 3, 5, 6, 7, 10],
    "Whole Tone":          [0, 2, 4, 6, 8, 10],
    "Chromatic":           [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
}

KEYS: Dict[str, int] = {
    "C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5,
    "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11,
}

NOTE_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Note length name -> length in quarter-note beats
NOTE_LENGTHS: Dict[str, float] = {
    "1/1":  4.0,
    "1/2":  2.0,
    "1/2T": 4.0 / 3.0,
    "1/4":  1.0,
    "1/4T": 2.0 / 3.0,
    "1/8":  0.5,
    "1/8T": 1.0 / 3.0,
    "1/16": 0.25,
    "1/16T": 1.0 / 6.0,
    "1/32": 0.125,
}

NOTE_LENGTH_ORDER = ["1/1", "1/2", "1/2T", "1/4", "1/4T", "1/8", "1/8T",
                      "1/16", "1/16T", "1/32"]


def note_name(midi_number: int) -> str:
    """Convert a MIDI note number (0-127) to a name like 'C#4'."""
    midi_number = int(round(midi_number))
    midi_number = max(0, min(127, midi_number))
    octave = midi_number // 12 - 1
    name = NOTE_NAMES_SHARP[midi_number % 12]
    return f"{name}{octave}"


# ---------------------------------------------------------------------------
# Source type registry
# ---------------------------------------------------------------------------

SOURCE_TYPES: List[Tuple[str, str]] = [
    ("sine", "Sine Wave"),
    ("cosine", "Cosine Wave"),
    ("custom", "Custom f(x)"),
    ("fibonacci", "Fibonacci Sequence"),
    ("primes", "Prime Numbers"),
    ("collatz", "Collatz Conjecture"),
    ("logistic", "Logistic Map (Chaos)"),
    ("lsystem", "L-System"),
    ("cellular", "Cellular Automaton"),
    ("mandelbrot", "Mandelbrot Escape"),
]

# Default function-specific parameters for each source type. The GUI uses
# this dict to know which controls to display for the currently selected
# source type.
DEFAULT_PARAMS: Dict[str, Dict] = {
    "sine": {
        "frequency": 2.0,     # number of full cycles across the sequence
        "amplitude": 1.0,     # 0..1 contrast around the center
        "phase": 0.0,         # radians
        "offset": 0.0,        # -0.5..0.5 vertical shift
    },
    "cosine": {
        "frequency": 2.0,
        "amplitude": 1.0,
        "phase": 0.0,
        "offset": 0.0,
    },
    "custom": {
        "expression": "sin(x) + 0.3*cos(3*x)",
        "x_min": 0.0,
        "x_max": 6.2832,   # ~2*pi
    },
    "fibonacci": {
        "modulo": 13,
        "start_a": 0,
        "start_b": 1,
    },
    "primes": {
        "modulo": 12,
        "start_index": 0,
    },
    "collatz": {
        "start_n": 27,
    },
    "logistic": {
        "r": 3.9,
        "x0": 0.42,
        "discard": 10,
    },
    "lsystem": {
        "axiom": "F",
        "rules": "F=F+F--F+F",
        "iterations": 3,
        "angle_step": 1,
    },
    "cellular": {
        "rule_number": 90,
        "width": 31,
    },
    "mandelbrot": {
        "c_real_start": -1.0,
        "c_imag_start": 0.0,
        "c_real_end": 0.3,
        "c_imag_end": 1.0,
        "max_iter": 60,
    },
}


# ---------------------------------------------------------------------------
# Generation result container
# ---------------------------------------------------------------------------

@dataclass
class GenResult:
    """Container for a generated mathematical sequence.

    ``values`` is normalised to [0, 1] and is what gets mapped onto pitch /
    velocity. ``plot_x`` / ``plot_y`` describe the *raw* (un-normalised)
    curve for the function plot widget.
    """
    values: np.ndarray
    plot_x: np.ndarray
    plot_y: np.ndarray
    info: str = ""


def _normalize(arr: np.ndarray) -> np.ndarray:
    """Min-max normalize an array to [0, 1]. Constant arrays map to 0.5."""
    arr = np.asarray(arr, dtype=float)
    if arr.size == 0:
        return arr
    lo, hi = float(np.min(arr)), float(np.max(arr))
    if hi - lo < 1e-12:
        return np.full_like(arr, 0.5)
    return (arr - lo) / (hi - lo)


# ---------------------------------------------------------------------------
# Individual generators
# ---------------------------------------------------------------------------

def gen_sine(p: Dict, n: int) -> GenResult:
    return _gen_trig(np.sin, p, n)


def gen_cosine(p: Dict, n: int) -> GenResult:
    return _gen_trig(np.cos, p, n)


def _gen_trig(func, p: Dict, n: int) -> GenResult:
    n = max(1, n)
    freq = float(p.get("frequency", 2.0))
    amp = float(np.clip(p.get("amplitude", 1.0), 0.0, 1.0))
    phase = float(p.get("phase", 0.0))
    offset = float(np.clip(p.get("offset", 0.0), -0.5, 0.5))

    t = np.linspace(0.0, 1.0, n, endpoint=False)
    raw = func(2 * np.pi * freq * t + phase)  # in [-1, 1]

    # Map [-1,1] -> [0,1], apply amplitude as contrast, then offset shift.
    base = (raw + 1.0) / 2.0
    val = 0.5 + amp * (base - 0.5) + offset
    val = np.clip(val, 0.0, 1.0)

    return GenResult(values=val, plot_x=t, plot_y=raw,
                      info=f"{'sin' if func is np.sin else 'cos'}(2\u03c0\u00b7{freq:.2f}\u00b7x + {phase:.2f})")


def gen_custom(p: Dict, n: int) -> GenResult:
    n = max(1, n)
    expr = p.get("expression", "sin(x)")
    x_min = float(p.get("x_min", 0.0))
    x_max = float(p.get("x_max", 2 * np.pi))
    if x_max <= x_min:
        x_max = x_min + 1.0

    x = np.linspace(x_min, x_max, n)

    allowed = {
        "sin": np.sin, "cos": np.cos, "tan": np.tan,
        "exp": np.exp, "log": np.log, "log2": np.log2, "log10": np.log10,
        "sqrt": np.sqrt, "abs": np.abs, "tanh": np.tanh,
        "floor": np.floor, "ceil": np.ceil, "sign": np.sign,
        "pow": np.power, "mod": np.mod,
        "pi": np.pi, "e": np.e,
        "min": np.minimum, "max": np.maximum,
        "x": x,
    }
    try:
        with np.errstate(all="ignore"):
            y = eval(expr, {"__builtins__": {}}, allowed)
        y = np.asarray(y, dtype=float)
        if y.shape != x.shape:
            y = np.full_like(x, float(np.asarray(y).mean()))
        y = np.nan_to_num(y, nan=0.0, posinf=1.0, neginf=-1.0)
    except Exception as exc:  # pragma: no cover - surfaced to UI
        raise ValueError(f"Could not evaluate expression: {exc}")

    return GenResult(values=_normalize(y), plot_x=x, plot_y=y,
                      info=f"f(x) = {expr}")


def gen_fibonacci(p: Dict, n: int) -> GenResult:
    n = max(1, n)
    modulo = max(2, int(p.get("modulo", 13)))
    a = int(p.get("start_a", 0))
    b = int(p.get("start_b", 1))

    seq = []
    for _ in range(n):
        seq.append(a)
        a, b = b, a + b

    seq = np.array(seq, dtype=float)
    raw = np.mod(seq, modulo)
    values = raw / modulo
    return GenResult(values=values, plot_x=np.arange(n), plot_y=seq,
                      info=f"Fibonacci mod {modulo}")


def _sieve_primes(count: int) -> List[int]:
    """Return the first ``count`` prime numbers."""
    primes: List[int] = []
    candidate = 2
    while len(primes) < count:
        is_prime = True
        for p in primes:
            if p * p > candidate:
                break
            if candidate % p == 0:
                is_prime = False
                break
        if is_prime:
            primes.append(candidate)
        candidate += 1
    return primes


def gen_primes(p: Dict, n: int) -> GenResult:
    n = max(1, n)
    modulo = max(2, int(p.get("modulo", 12)))
    start_index = max(0, int(p.get("start_index", 0)))

    primes = _sieve_primes(n + start_index)
    seq = np.array(primes[start_index:start_index + n], dtype=float)
    values = np.mod(seq, modulo) / modulo
    return GenResult(values=values, plot_x=np.arange(n), plot_y=seq,
                      info=f"Primes mod {modulo}")


def gen_collatz(p: Dict, n: int) -> GenResult:
    n = max(1, n)
    start_n = max(1, int(p.get("start_n", 27)))

    seq: List[int] = []
    current_start = start_n
    while len(seq) < n:
        x = current_start
        chain = [x]
        while x != 1 and len(chain) < 2000:
            x = x // 2 if x % 2 == 0 else 3 * x + 1
            chain.append(x)
        seq.extend(chain)
        current_start += 1  # if the chain runs out, continue with next seed

    seq = np.array(seq[:n], dtype=float)
    values = _normalize(np.log2(seq + 1.0))
    return GenResult(values=values, plot_x=np.arange(n), plot_y=seq,
                      info=f"Collatz(start={start_n})")


def gen_logistic(p: Dict, n: int) -> GenResult:
    n = max(1, n)
    r = float(p.get("r", 3.9))
    x0 = float(np.clip(p.get("x0", 0.42), 1e-6, 1 - 1e-6))
    discard = max(0, int(p.get("discard", 10)))

    total = n + discard
    seq = np.empty(total, dtype=float)
    x = x0
    for i in range(total):
        seq[i] = x
        x = r * x * (1 - x)
        x = float(np.clip(x, 0.0, 1.0))

    seq = seq[discard:discard + n]
    return GenResult(values=np.clip(seq, 0.0, 1.0), plot_x=np.arange(n), plot_y=seq,
                      info=f"Logistic map r={r:.3f}")


def _parse_lsystem_rules(rules_str: str) -> Dict[str, str]:
    """Parse a rules string like 'F=F+F--F+F;X=FX' into a dict."""
    rules: Dict[str, str] = {}
    for chunk in rules_str.split(";"):
        chunk = chunk.strip()
        if not chunk or "=" not in chunk:
            continue
        sym, repl = chunk.split("=", 1)
        sym = sym.strip()
        repl = repl.strip()
        if sym:
            rules[sym] = repl
    return rules


def gen_lsystem(p: Dict, n: int) -> GenResult:
    n = max(1, n)
    axiom = p.get("axiom", "F") or "F"
    rules = _parse_lsystem_rules(p.get("rules", "F=F+F--F+F"))
    iterations = max(0, int(p.get("iterations", 3)))
    angle_step = float(p.get("angle_step", 1))

    string = axiom
    max_len = 200_000
    for _ in range(iterations):
        if len(string) > max_len:
            break
        out_chars = []
        for ch in string:
            out_chars.append(rules.get(ch, ch))
        string = "".join(out_chars)
        if len(string) > max_len:
            string = string[:max_len]

    # Turtle-style interpretation: track a pitch "height" counter.
    pitch = 0
    stack: List[int] = []
    seq: List[int] = []
    for ch in string:
        if ch in ("F", "G", "A", "B"):
            seq.append(pitch)
        elif ch == "+":
            pitch += angle_step
        elif ch == "-":
            pitch -= angle_step
        elif ch == "[":
            stack.append(pitch)
        elif ch == "]":
            if stack:
                pitch = stack.pop()

    if not seq:
        seq = [0]

    seq_arr = np.array(seq, dtype=float)

    # Tile / repeat to reach the requested length.
    if len(seq_arr) < n:
        reps = int(np.ceil(n / len(seq_arr)))
        seq_arr = np.tile(seq_arr, reps)
    seq_arr = seq_arr[:n]

    values = _normalize(seq_arr)
    return GenResult(values=values, plot_x=np.arange(n), plot_y=seq_arr,
                      info=f"L-System ({len(string)} symbols, {iterations} iters)")


def gen_cellular(p: Dict, n: int) -> GenResult:
    n = max(1, n)
    rule_number = int(p.get("rule_number", 90)) % 256
    width = int(p.get("width", 31))
    width = max(5, width | 1)  # force odd width >= 5

    # Build lookup table for the elementary CA rule (Wolfram numbering).
    rule_bits = [(rule_number >> i) & 1 for i in range(8)]

    def apply_rule(left, center, right):
        idx = (left << 2) | (center << 1) | right
        return rule_bits[idx]

    row = np.zeros(width, dtype=int)
    row[width // 2] = 1

    seq = np.empty(n, dtype=float)
    for i in range(n):
        seq[i] = np.sum(row) / width  # fraction of active cells
        new_row = np.zeros_like(row)
        for j in range(width):
            left = row[(j - 1) % width]
            center = row[j]
            right = row[(j + 1) % width]
            new_row[j] = apply_rule(left, center, right)
        row = new_row
        if not row.any():  # restart if it dies out, to keep things interesting
            row[width // 2] = 1

    return GenResult(values=np.clip(seq, 0.0, 1.0), plot_x=np.arange(n), plot_y=seq,
                      info=f"Cellular Automaton rule {rule_number}, width {width}")


def gen_mandelbrot(p: Dict, n: int) -> GenResult:
    n = max(1, n)
    cr0 = float(p.get("c_real_start", -1.0))
    ci0 = float(p.get("c_imag_start", 0.0))
    cr1 = float(p.get("c_real_end", 0.3))
    ci1 = float(p.get("c_imag_end", 1.0))
    max_iter = max(1, int(p.get("max_iter", 60)))

    t = np.linspace(0.0, 1.0, n)
    c_real = cr0 + (cr1 - cr0) * t
    c_imag = ci0 + (ci1 - ci0) * t

    seq = np.empty(n, dtype=float)
    for i in range(n):
        c = complex(c_real[i], c_imag[i])
        z = 0j
        count = 0
        while count < max_iter and (z.real * z.real + z.imag * z.imag) < 4.0:
            z = z * z + c
            count += 1
        seq[i] = count

    values = seq / max_iter
    return GenResult(values=np.clip(values, 0.0, 1.0), plot_x=t, plot_y=seq,
                      info=f"Mandelbrot escape (max_iter={max_iter})")


_GENERATORS = {
    "sine": gen_sine,
    "cosine": gen_cosine,
    "custom": gen_custom,
    "fibonacci": gen_fibonacci,
    "primes": gen_primes,
    "collatz": gen_collatz,
    "logistic": gen_logistic,
    "lsystem": gen_lsystem,
    "cellular": gen_cellular,
    "mandelbrot": gen_mandelbrot,
}


def generate_sequence(source_type: str, params: Dict, n: int) -> GenResult:
    """Dispatch to the appropriate generator function."""
    fn = _GENERATORS.get(source_type)
    if fn is None:
        raise ValueError(f"Unknown source type: {source_type}")
    return fn(params, n)


# ---------------------------------------------------------------------------
# Mapping raw values -> musical note data
# ---------------------------------------------------------------------------

@dataclass
class Note:
    pitch: int       # MIDI note number, 0-127
    velocity: int    # 1-127
    start: float     # start time in quarter-note beats
    duration: float  # duration in quarter-note beats (full length incl. gate)
    gate: float = 1.0  # 0..1 fraction of duration that is actually sounded
    layer: int = 0   # which layer/source this note came from (for coloring)
    raw_value: float = 0.0  # the normalized [0,1] value that produced this note

    @property
    def sounding_duration(self) -> float:
        return max(0.01, self.duration * self.gate)


def map_value_to_pitch(value: float, scale_name: str, key_name: str,
                        octave_min: int, octave_max: int) -> int:
    """Map a normalized [0,1] value onto a MIDI pitch within the given scale,
    key and octave range."""
    scale = SCALES.get(scale_name, SCALES["Major (Ionian)"])
    key_offset = KEYS.get(key_name, 0)

    octave_min, octave_max = sorted((int(octave_min), int(octave_max)))
    n_octaves = max(1, octave_max - octave_min + 1)
    n_degrees = len(scale)
    total_steps = n_degrees * n_octaves

    v = float(np.clip(value, 0.0, 0.999999))
    idx = int(v * total_steps)
    idx = min(idx, total_steps - 1)

    octave_idx = idx // n_degrees
    degree_idx = idx % n_degrees

    midi_note = 12 * (octave_min + octave_idx + 1) + key_offset + scale[degree_idx]
    return int(np.clip(midi_note, 0, 127))


def map_value_to_velocity(value: float, vel_min: int, vel_max: int) -> int:
    vel_min, vel_max = sorted((int(vel_min), int(vel_max)))
    v = float(np.clip(value, 0.0, 1.0))
    vel = vel_min + v * (vel_max - vel_min)
    return int(np.clip(round(vel), 1, 127))


def quantize_duration(value: float, base_length: float,
                       allowed_multipliers: List[float]) -> float:
    """Map a normalized [0,1] value onto one of ``base_length * multiplier``
    durations, choosing buckets evenly across [0,1]."""
    if not allowed_multipliers:
        return base_length
    n = len(allowed_multipliers)
    v = float(np.clip(value, 0.0, 0.999999))
    idx = min(int(v * n), n - 1)
    return base_length * allowed_multipliers[idx]


@dataclass
class MusicParams:
    scale: str = "Major (Ionian)"
    key: str = "C"
    octave_min: int = 3
    octave_max: int = 5
    velocity_min: int = 60
    velocity_max: int = 110
    gate: float = 0.9  # 0..1, how much of each slot is actually sounded


@dataclass
class RhythmParams:
    mode: str = "uniform"  # 'uniform' | 'derived' | 'secondary'
    base_length: str = "1/8"  # key into NOTE_LENGTHS
    multipliers: Tuple[float, ...] = (0.5, 1.0, 1.5, 2.0)
    secondary_source: str = "sine"
    secondary_params: Dict = field(default_factory=dict)


def build_note_sequence(
    gen_result: GenResult,
    music: MusicParams,
    rhythm: RhythmParams,
    total_beats: float,
    max_notes: int,
    layer: int = 0,
) -> List[Note]:
    """Turn a GenResult into a list of Note objects.

    Generation stops either when ``max_notes`` notes have been produced or
    when the cumulative time reaches ``total_beats`` (whichever comes
    first). The final note is truncated so the sequence never overruns
    ``total_beats``.
    """
    values = gen_result.values
    n_values = len(values)
    if n_values == 0:
        return []

    base_len = NOTE_LENGTHS.get(rhythm.base_length, 0.5)

    # Pre-compute rhythm-source values if needed.
    rhythm_values = values
    if rhythm.mode == "secondary":
        try:
            sec = generate_sequence(rhythm.secondary_source, rhythm.secondary_params,
                                     max(n_values, max_notes))
            rhythm_values = sec.values
        except Exception:
            rhythm_values = values

    notes: List[Note] = []
    t = 0.0
    i = 0
    safety_limit = max(max_notes * 4, 64)
    iterations = 0

    while len(notes) < max_notes and t < total_beats and iterations < safety_limit:
        iterations += 1
        v = float(values[i % n_values])

        pitch = map_value_to_pitch(v, music.scale, music.key,
                                    music.octave_min, music.octave_max)
        velocity = map_value_to_velocity(v, music.velocity_min, music.velocity_max)

        if rhythm.mode == "uniform":
            duration = base_len
        else:
            rv = float(rhythm_values[i % len(rhythm_values)])
            duration = quantize_duration(rv, base_len, list(rhythm.multipliers))

        if t + duration > total_beats:
            duration = total_beats - t
        if duration <= 1e-6:
            break

        notes.append(Note(pitch=pitch, velocity=velocity, start=t,
                           duration=duration, gate=music.gate,
                           layer=layer, raw_value=v))
        t += duration
        i += 1

    return notes


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    for src, label in SOURCE_TYPES:
        params = DEFAULT_PARAMS[src]
        result = generate_sequence(src, params, 16)
        print(f"{label:22s} -> {result.values[:6].round(3)} ... ({result.info})")

    music = MusicParams()
    rhythm = RhythmParams(mode="derived")
    seq = generate_sequence("sine", DEFAULT_PARAMS["sine"], 32)
    notes = build_note_sequence(seq, music, rhythm, total_beats=16.0, max_notes=64)
    print(f"\nGenerated {len(notes)} notes, total span "
          f"{notes[-1].start + notes[-1].duration:.2f} beats")
    for note in notes[:8]:
        print(f"  {note_name(note.pitch):4s} vel={note.velocity:3d} "
              f"start={note.start:.3f} dur={note.duration:.3f}")
