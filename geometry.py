"""Oblique-cube geometry of the reference LDT cube. Pure python, no Qt.

The reference cube is NOT an isometric hexagon: its top face is flattened (edge elevation ratio
0.15, measured on the reference; an isometric cube is 0.50) and its two front faces are tall.

Cube coordinates (p, q, r) in [0,1]^3 are measured from the near corner C along
    e_left = (-a, -eps*hv),  e_right = (+a, -eps*hv),  e_down = (0, +hv)
so that, in unit coordinates xn = (px - C.x)/a and yn = (py - C.y)/hv:
    xn = q - p          yn = r - eps*(p + q)
Faces: left q=0 | right p=0 | top r=0.  The silhouette vertices (unit coords):
    0 top (0,-2eps)  1 upper-right (1,-eps)  2 lower-right (1,1-eps)
    3 bottom (0,1)   4 lower-left (-1,1-eps) 5 upper-left (-1,-eps)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

EDGE_RATIO = 0.15          # eps: how far the top edges rise per unit of p/q (reference: 21/141)
HALF_WIDTH = 0.7305        # a / hv  (reference: 103 / 141)
UNIT_Y_MIN = -2.0 * EDGE_RATIO     # top vertex
UNIT_Y_MAX = 1.0                   # bottom vertex
Point = Tuple[float, float]

_UNIT_VERTS: List[Point] = [
    (0.0, UNIT_Y_MIN), (1.0, -EDGE_RATIO), (1.0, 1.0 - EDGE_RATIO),
    (0.0, UNIT_Y_MAX), (-1.0, 1.0 - EDGE_RATIO), (-1.0, -EDGE_RATIO),
]
_YN_C = (UNIT_Y_MIN + UNIT_Y_MAX) / 2.0      # unit y of the silhouette's bbox centre
# distance (in hv units) from the bbox centre to the farthest vertex
CIRCUM = max(math.hypot(HALF_WIDTH * x, y - _YN_C) for x, y in _UNIT_VERTS)


@dataclass(frozen=True)
class HexLayout:
    """cx, cy = centre of the cube's bounding box (also the hue ring's centre);
    r = circumradius around that centre (the ring radii are multiples of r)."""
    cx: float
    cy: float
    r: float

    @property
    def hv(self) -> float:                   # length of the vertical cube edge, px
        return self.r / CIRCUM

    @property
    def a(self) -> float:                    # half width, px
        return HALF_WIDTH * self.hv

    def to_unit(self, px: float, py: float) -> Point:
        return ((px - self.cx) / self.a, (py - self.cy) / self.hv + _YN_C)

    def from_unit(self, xn: float, yn: float) -> Point:
        return (self.cx + xn * self.a, self.cy + (yn - _YN_C) * self.hv)

    def vertex(self, i: int) -> Point:
        return self.from_unit(*_UNIT_VERTS[i])

    def vertices(self) -> List[Point]:
        return [self.vertex(i) for i in range(6)]

    @property
    def corner(self) -> Point:               # the near corner C (where the three faces meet)
        return self.from_unit(0.0, 0.0)

    def bbox(self) -> Tuple[float, float, float, float]:
        """(left, top, width, height) of the silhouette; the cube image is drawn into it."""
        left, top = self.from_unit(-1.0, UNIT_Y_MIN)
        return (left, top, 2.0 * self.a, (UNIT_Y_MAX - UNIT_Y_MIN) * self.hv)

    def face_polygon(self, face: str) -> List[Point]:
        v, c = self.vertex, self.corner
        return {"top": [v(5), v(0), v(1), c],
                "left": [v(5), c, v(3), v(4)],
                "right": [c, v(1), v(2), v(3)]}[face]

    # ---- hue ring (circle around the bbox centre) ----
    def ring_hit(self, px: float, py: float, inner: float, outer: float) -> bool:
        d = math.hypot(px - self.cx, py - self.cy) / self.r
        return inner <= d <= outer

    def hue_at(self, px: float, py: float) -> float:
        """Screen angle, clockwise from 12 o'clock, in degrees [0,360)."""
        return math.degrees(math.atan2(px - self.cx, -(py - self.cy))) % 360.0

    def ring_point(self, hue: float, radius: float) -> Point:
        a = math.radians(hue)
        return (self.cx + self.r * radius * math.sin(a), self.cy - self.r * radius * math.cos(a))


def contains_unit(xn: float, yn: float, eps: float = 1e-9) -> bool:
    ax = abs(xn)
    return ax <= 1 + eps and -EDGE_RATIO * (2.0 - ax) - eps <= yn <= 1.0 - EDGE_RATIO * ax + eps


def clamp_unit(xn: float, yn: float) -> Point:
    xn = max(-1.0, min(1.0, xn))
    ax = abs(xn)
    return xn, max(-EDGE_RATIO * (2.0 - ax), min(1.0 - EDGE_RATIO * ax, yn))


def face_of_unit(xn: float, yn: float) -> Optional[str]:
    if not contains_unit(xn, yn):
        return None
    if yn < -EDGE_RATIO * abs(xn):
        return "top"
    return "left" if xn < 0 else "right"


def cube_coords(xn: float, yn: float) -> Optional[Tuple[str, float, float, float]]:
    face = face_of_unit(xn, yn)
    if face is None:
        return None
    if face == "left":
        p = -xn
        return face, p, 0.0, yn + EDGE_RATIO * p
    if face == "right":
        q = xn
        return face, 0.0, q, yn + EDGE_RATIO * q
    return face, (-xn - yn / EDGE_RATIO) / 2.0, (xn - yn / EDGE_RATIO) / 2.0, 0.0


def cube_to_unit(p: float, q: float, r: float) -> Point:
    return (q - p, r - EDGE_RATIO * (p + q))


def front_unit(xn: float, r: float) -> Point:
    """Unit point on a front face at horizontal xn and cube-edge coordinate r (0 top edge .. 1 bottom edge)."""
    return (xn, r - EDGE_RATIO * abs(xn))
