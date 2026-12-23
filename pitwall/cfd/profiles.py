"""Airfoil coordinates and plane transforms. NumPy only."""
import math

import numpy as np

# Sharp-trailing-edge NACA 0012 used by the NASA Turbulence Modeling Resource (2014 correction):
# https://tmbwg.github.io/turbmodels/naca0012_val.html
TMR = (0.594689181, (0.298222773, -0.127125232, -0.357907906, 0.291984971, -0.105174606))
CLOSED = (0.2969, -0.1260, -0.3516, 0.2843, -0.1036)
OPEN = (0.2969, -0.1260, -0.3516, 0.2843, -0.1015)


def stations(n: int) -> np.ndarray:
    """n+1 chord stations from 0 to 1, clustered at both ends."""
    x = (1 - np.cos(np.pi * np.linspace(0, 1, n + 1))) / 2
    x[0], x[-1] = 0.0, 1.0
    return x


def two_sided(n: int, first: float, last: float) -> np.ndarray:
    """n+1 values from 0 to 1 whose first and last steps are close to the given sizes (Vinokur stretching)."""
    a, b = math.sqrt(last / first), 1 / (n * math.sqrt(first * last))
    if b <= 1:
        raise ValueError("end steps are too large for this many intervals")
    lo, hi = 1e-9, 700.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if math.sinh(mid) / mid < b else (lo, mid)
    u = 0.5 * (1 + np.tanh(lo * (np.linspace(0, 1, n + 1) - 0.5)) / math.tanh(lo / 2))
    s = u / (a + (1 - a) * u)
    s[0], s[-1] = 0.0, 1.0
    return s


def arc_stations(n: int, first: float, last: float, t: float = 0.12, trailing: str = "sharp") -> np.ndarray:
    """Chord stations with prescribed surface spacing (in chords) at the leading and trailing edges."""
    fine = np.linspace(0, 1, 20001) ** 3
    y = thickness(fine, t, trailing)
    arc = np.r_[0, np.cumsum(np.hypot(np.diff(fine), np.diff(y)))]
    x = np.interp(two_sided(n, first / arc[-1], last / arc[-1]) * arc[-1], arc, fine)
    x[0], x[-1] = 0.0, 1.0
    return x


def thickness(x: np.ndarray, t: float = 0.12, trailing: str = "sharp") -> np.ndarray:
    """Half thickness of a NACA 4-digit section."""
    if trailing == "tmr":
        if abs(t - 0.12) > 1e-12:
            raise ValueError("the TMR formula is only defined for 12 % thickness")
        scale, c = TMR
    elif trailing in ("sharp", "blunt"):
        scale, c = 5 * t, CLOSED if trailing == "sharp" else OPEN
    else:
        raise ValueError(f"unknown trailing edge {trailing!r}")
    y = scale * (c[0] * np.sqrt(x) + x * (c[1] + x * (c[2] + x * (c[3] + x * c[4]))))
    if trailing != "blunt":
        y = np.where(x >= 1, 0.0, y)
    return y


def naca4(code: str, n: int = 100, trailing: str = "sharp", x: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Upper and lower surfaces, each (n+1, 2), from leading to trailing edge, unit chord. x overrides the stations."""
    if len(code) != 4 or not code.isdigit() or int(code[2:]) == 0:
        raise ValueError("code must be four digits with a non-zero thickness")
    m, p, t = int(code[0]) / 100, int(code[1]) / 10, int(code[2:]) / 100
    if m > 0 and p == 0:
        raise ValueError("a cambered section needs a camber position")
    x = stations(n) if x is None else x
    y = thickness(x, t, trailing)
    if m == 0:
        return np.c_[x, y], np.c_[x, -y]
    fore = x < p
    yc = np.where(fore, m / p**2 * (2 * p * x - x**2), m / (1 - p) ** 2 * (1 - 2 * p + 2 * p * x - x**2))
    slope = np.where(fore, 2 * m / p**2 * (p - x), 2 * m / (1 - p) ** 2 * (p - x))
    a = np.arctan(slope)
    return (np.c_[x - y * np.sin(a), yc + y * np.cos(a)], np.c_[x + y * np.sin(a), yc - y * np.cos(a)])


def loop(upper: np.ndarray, lower: np.ndarray) -> np.ndarray:
    """Counter-clockwise closed polygon (first point not repeated), starting at the upper trailing edge."""
    points = np.vstack([upper[::-1], lower[1:]])
    if np.allclose(points[0], points[-1], atol=1e-12):
        points = points[:-1]
    return points


def area(points: np.ndarray) -> float:
    x, y = points.T
    return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def inverted(points: np.ndarray, angle_deg: float, chord: float = 1.0, le=(0.0, 0.0)) -> np.ndarray:
    """Flip a section upside down, pitch it for more downforce (trailing edge up) and move it."""
    a = math.radians(angle_deg)
    x, y = points[:, 0] * chord, -points[:, 1] * chord
    return np.c_[x * math.cos(a) - y * math.sin(a) + le[0], x * math.sin(a) + y * math.cos(a) + le[1]]
