"""Hexagon / isometric-cube geometry. Pure python, no Qt.

Unit coords:  xn = (px-cx)/(R*cos30)  in [-1,1],  yn = (py-cy)/R  in [-1,1].
Cube coords (p,q,r) in [0,1]^3 measured from the near corner C along the
three cube edges  e_left=v5-C, e_right=v1-C, e_down=v3-C. Then:
    xn = q - p          yn = r - (p+q)/2
Faces:  left q=0 | right p=0 | top r=0.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

COS30 = math.sqrt(3.0) / 2.0
Point = Tuple[float, float]


@dataclass(frozen=True)
class HexLayout:
    cx: float
    cy: float
    r: float

    def vertex(self, i: int) -> Point:
        a = math.radians(-90 + 60 * i)  # 0 = top, clockwise
        return (self.cx + self.r * math.cos(a), self.cy + self.r * math.sin(a))

    def vertices(self) -> List[Point]:
        return [self.vertex(i) for i in range(6)]

    @property
    def center(self) -> Point:
        return (self.cx, self.cy)

    def face_polygon(self, face: str) -> List[Point]:
        v, c = self.vertex, self.center
        return {
            "top": [v(5), v(0), v(1), c],
            "left": [v(5), c, v(3), v(4)],
            "right": [c, v(1), v(2), v(3)],
        }[face]

    def to_unit(self, px: float, py: float) -> Point:
        return ((px - self.cx) / (self.r * COS30), (py - self.cy) / self.r)

    def from_unit(self, xn: float, yn: float) -> Point:
        return (self.cx + xn * self.r * COS30, self.cy + yn * self.r)

    def ring_hit(self, px: float, py: float, inner: float, outer: float) -> bool:
        d = math.hypot(px - self.cx, py - self.cy) / self.r
        return inner <= d <= outer

    def hue_at(self, px: float, py: float) -> float:
        """Screen angle, clockwise from 12 o'clock, in degrees [0,360)."""
        return math.degrees(math.atan2(px - self.cx, -(py - self.cy))) % 360.0

    def ring_point(self, hue: float, radius: float) -> Point:
        a = math.radians(hue)
        return (self.cx + self.r * radius * math.sin(a),
                self.cy - self.r * radius * math.cos(a))


def contains_unit(xn: float, yn: float, eps: float = 1e-9) -> bool:
    return abs(xn) <= 1 + eps and abs(yn) <= 1 - abs(xn) / 2 + eps


def clamp_unit(xn: float, yn: float) -> Point:
    xn = max(-1.0, min(1.0, xn))
    lim = 1.0 - abs(xn) / 2.0
    return xn, max(-lim, min(lim, yn))


def face_of_unit(xn: float, yn: float) -> Optional[str]:
    if not contains_unit(xn, yn):
        return None
    if yn < -0.5 * abs(xn):
        return "top"
    return "left" if xn < 0 else "right"


def cube_coords(xn: float, yn: float) -> Optional[Tuple[str, float, float, float]]:
    face = face_of_unit(xn, yn)
    if face is None:
        return None
    if face == "left":
        p = -xn
        return face, p, 0.0, yn + p / 2
    if face == "right":
        q = xn
        return face, 0.0, q, yn + q / 2
    return face, -yn - xn / 2, xn / 2 - yn, 0.0


def cube_to_unit(p: float, q: float, r: float) -> Point:
    return (q - p, r - (p + q) / 2.0)
