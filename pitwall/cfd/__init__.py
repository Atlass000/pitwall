"""Two-dimensional CFD and parametric CAD for generic wing sections.

Every coefficient comes from a finished SU2 run stored in engineering/cfd/results.json.
Heavy tools (CadQuery, Gmsh, SU2) are imported or launched only when needed, so the
parsers and the surrogate work without them.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "engineering" / "cfd"
WEB = ROOT / "web" / "public" / "cfd"
LABEL = "simulated (2D CFD)"
