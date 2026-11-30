"""The Springfield metro warp: one continuous region around the city.

docs/METRO_REBUILD.md is the blueprint; metro_region.json "notes" say where
this differs from it and why. Everything here is in CITY-CANVAS TILES: x east,
y down (south), origin at the city canvas NW corner, 1 tile = 1 m before the
warp. World tile = canvas tile + world_offset (40960, 39936).

    real canvas tiles  --forward-->  map tiles (still canvas-origin)
    map tiles          --inverse-->  real canvas tiles

Formula "discs" (metro_region.json "warp"):

  * The city canvas [0, 21000]^2 is exactly the identity, and so is every
    piece of ground outside the canvas that is not in a town's zone.
  * A town is a disc round its real centre c with radius R. In it the map is
    the similarity T(p) = c + s (p - c), s = 0.5: half size, isotropic, the
    centre where it really is. Round it a band out to Z = R + D (D = band x R)
    takes the map back to the identity, radially:

        f(p) = c + g(r) (p - c),   r = |p - c|
        g(r) = s                          r <= R
             = s (1/s)^P(t)               R < r < Z,  t = ln(r/R) / ln(Z/R)
             = 1                          r >= Z

    P is the "plateau" profile in log radius (metro_region.json "profile"):
    its slope P' is a flat plateau that rises from 0 over the first ramp_in
    of the band and falls back to 0 over the last ramp_out, each ramp a
    smoothstep, so P' is C1, P is C2 and so is the map, with P' = P'' = 0 at
    both ends of the band (no crease at the disc's edge or the zone's).
    Across the band the ground is squeezed round the town (tangential scale
    g, 0.5 .. 1) and stretched along the radius (g + r g'); their ratio is
    1 + ln(1/s) P'(t) / ln(Z/R), so a band that is wide in log radius, with
    a flat P', spreads the shrink evenly and widens with the distance from
    the town (ring roads stay rings, a field stays a field). The long outer
    ramp keeps the radial stretch g (1 + ...) low where g nears 1. With
    band = Z/R - 1 = 9.5, ramp_in 0.1, ramp_out 0.2122 (tools/
    make_metro_region.py tunes them) the worst point has singular values in
    a ratio of 1.349 and the largest 1.2495, under 1.35 / 1.25. The zone
    never reaches the canvas or another zone, so the canvas stays exactly the
    identity and the map is one-to-one; the inverse is exact (a 1-D radius
    solve).
  * Fantastic Caverns is a fixed crop at scale 1.0: identity ground that no
    zone may reach.

Why not the blueprint's compressed background (b = q + k (p - q)): beside the
canvas b keeps the tangential scale 1 and squeezes the normal one to k, so a
half-size town there differs from its surroundings by a factor 2 along the
canvas edge; the band that takes that up is stretched along the edge while it
is squeezed across it, and the ratio of singular values reaches 1/k x the
stretch (measured: 33 at Republic, largest singular value 4.2).

Pure Python + numpy, importable from the repo tools (py -3 -I) and from
KnoxMap (sys.path insert of <worktree>/tools). city_px reproduces KnoxMap's
Projector for SpringfieldMO (UTM zone 15N through a 6th-order Krueger series,
then the map's 1.3131578 degree turn about the canvas centre).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DEFAULT_PATH = HERE / "metro_region.json"

# SpringfieldMO_info.json: the city's frame, kept exactly.
CITY_BBOX = (37.0887889, -93.4132228, 37.2769839, -93.1784958)   # S, W, N, E
CITY_ROTATION = 1.3131578246131976                                # degrees, CCW
CITY_CELL = 300                                                   # KnoxMap cell
WORLD_OFFSET = (40960, 39936)
LOT = 256

# ---- UTM (WGS84), Krueger series to n^6 (Karney 2011) --------------------------

_A = 6378137.0
_F = 1.0 / 298.257223563
_K0 = 0.9996
_FE = 500000.0
_N = _F / (2.0 - _F)
_E2 = _F * (2.0 - _F)
_E = math.sqrt(_E2)
_RA = _A / (1.0 + _N) * (1.0 + _N ** 2 / 4.0 + _N ** 4 / 64.0 + _N ** 6 / 256.0)


def _series():
    n = _N
    n2, n3, n4, n5, n6 = n ** 2, n ** 3, n ** 4, n ** 5, n ** 6
    alpha = (
        n / 2 - 2 * n2 / 3 + 5 * n3 / 16 + 41 * n4 / 180 - 127 * n5 / 288 + 7891 * n6 / 37800,
        13 * n2 / 48 - 3 * n3 / 5 + 557 * n4 / 1440 + 281 * n5 / 630 - 1983433 * n6 / 1935360,
        61 * n3 / 240 - 103 * n4 / 140 + 15061 * n5 / 26880 + 167603 * n6 / 181440,
        49561 * n4 / 161280 - 179 * n5 / 168 + 6601661 * n6 / 7257600,
        34729 * n5 / 80640 - 3418889 * n6 / 1995840,
        212378941 * n6 / 319334400,
    )
    beta = (
        n / 2 - 2 * n2 / 3 + 37 * n3 / 96 - n4 / 360 - 81 * n5 / 512 + 96199 * n6 / 604800,
        n2 / 48 + n3 / 15 - 437 * n4 / 1440 + 46 * n5 / 105 - 1118711 * n6 / 3870720,
        17 * n3 / 480 - 37 * n4 / 840 - 209 * n5 / 4480 + 5569 * n6 / 90720,
        4397 * n4 / 161280 - 11 * n5 / 504 - 830251 * n6 / 7257600,
        4583 * n5 / 161280 - 108847 * n6 / 3991680,
        20648693 * n6 / 638668800,
    )
    return alpha, beta


_ALPHA, _BETA = _series()


def utm_zone(lon: float) -> int:
    return int((lon + 180) / 6) + 1


def utm_forward(lat, lon, zone: int):
    """(easting, northing) in metres, northern hemisphere. Arrays welcome."""
    lat = np.asarray(lat, dtype="float64")
    lon = np.asarray(lon, dtype="float64")
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)
    phi = np.radians(lat)
    dlam = np.radians(lon) - lon0
    s = np.sin(phi)
    t = np.sinh(np.arctanh(s) - _E * np.arctanh(_E * s))
    xi_p = np.arctan2(t, np.cos(dlam))
    eta_p = np.arctanh(np.sin(dlam) / np.sqrt(1.0 + t * t))
    xi = xi_p.copy()
    eta = eta_p.copy()
    for j, a in enumerate(_ALPHA, start=1):
        xi = xi + a * np.sin(2 * j * xi_p) * np.cosh(2 * j * eta_p)
        eta = eta + a * np.cos(2 * j * xi_p) * np.sinh(2 * j * eta_p)
    return _FE + _K0 * _RA * eta, _K0 * _RA * xi


def utm_inverse(easting, northing, zone: int):
    """(lat, lon) degrees from UTM metres, northern hemisphere."""
    easting = np.asarray(easting, dtype="float64")
    northing = np.asarray(northing, dtype="float64")
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)
    xi = northing / (_K0 * _RA)
    eta = (easting - _FE) / (_K0 * _RA)
    xi_p = xi.copy()
    eta_p = eta.copy()
    for j, b in enumerate(_BETA, start=1):
        xi_p = xi_p - b * np.sin(2 * j * xi) * np.cosh(2 * j * eta)
        eta_p = eta_p - b * np.cos(2 * j * xi) * np.sinh(2 * j * eta)
    sinh_eta = np.sinh(eta_p)
    tau_p = np.sin(xi_p) / np.sqrt(sinh_eta * sinh_eta + np.cos(xi_p) ** 2)
    lam = np.arctan2(sinh_eta, np.cos(xi_p))
    tau = tau_p.copy()
    for _ in range(6):
        sigma = np.sinh(_E * np.arctanh(_E * tau / np.sqrt(1.0 + tau * tau)))
        tau_i = tau * np.sqrt(1.0 + sigma * sigma) - sigma * np.sqrt(1.0 + tau * tau)
        dtau = ((tau_p - tau_i) / np.sqrt(1.0 + tau_i * tau_i)
                * (1.0 + (1.0 - _E2) * tau * tau)
                / ((1.0 - _E2) * np.sqrt(1.0 + tau * tau)))
        tau = tau + dtau
    return np.degrees(np.arctan(tau)), np.degrees(lam + lon0)


class CityFrame:
    """KnoxMap's Projector.build(S, W, N, E, 1.0, rotation), in numpy."""

    def __init__(self, bbox=CITY_BBOX, rotation=CITY_ROTATION, meters_per_tile=1.0,
                 cell=CITY_CELL):
        south, west, north, east = bbox
        self.bbox = tuple(bbox)
        self.rotation = float(rotation)
        self.mpt = float(meters_per_tile)
        self.zone = utm_zone((west + east) / 2)
        lats = np.array([south, south, north, north])
        lons = np.array([west, east, east, west])
        xs, ys = utm_forward(lats, lons, self.zone)
        xs, ys = xs.tolist(), ys.tolist()
        raw_w, raw_h = max(xs) - min(xs), max(ys) - min(ys)
        self.width = max(cell, int(math.ceil(raw_w / self.mpt / cell) * cell))
        self.height = max(cell, int(math.ceil(raw_h / self.mpt / cell) * cell))
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        self.min_x_m = cx - self.width * self.mpt / 2
        self.min_y_m = cy - self.height * self.mpt / 2
        self._cx = self.min_x_m + self.width * self.mpt / 2
        self._cy = self.min_y_m + self.height * self.mpt / 2
        a = math.radians(self.rotation)
        self._cos, self._sin = math.cos(a), math.sin(a)

    def to_px(self, lat, lon):
        x_m, y_m = utm_forward(lat, lon, self.zone)
        if self.rotation:
            dx, dy = x_m - self._cx, y_m - self._cy
            x_m = self._cx + dx * self._cos - dy * self._sin
            y_m = self._cy + dx * self._sin + dy * self._cos
        px = (x_m - self.min_x_m) / self.mpt
        py = self.height - (y_m - self.min_y_m) / self.mpt
        return px, py

    def to_latlon(self, px, py):
        px = np.asarray(px, dtype="float64")
        py = np.asarray(py, dtype="float64")
        x_m = self.min_x_m + px * self.mpt
        y_m = self.min_y_m + (self.height - py) * self.mpt
        if self.rotation:
            dx, dy = x_m - self._cx, y_m - self._cy
            x_m = self._cx + dx * self._cos + dy * self._sin
            y_m = self._cy - dx * self._sin + dy * self._cos
        return utm_inverse(x_m, y_m, self.zone)


# ---- the warp -----------------------------------------------------------------------

FORMULA = "discs"


def singular_values(j00, j01, j10, j11):
    """(smallest, largest) singular value of 2x2 matrices, elementwise."""
    s1 = np.hypot(j00 + j11, j10 - j01) / 2.0
    s2 = np.hypot(j00 - j11, j10 + j01) / 2.0
    return np.abs(s1 - s2), s1 + s2


class Profile:
    """The plateau profile P(t) on [0, 1] (metro_region.json "profile").

    P'(t) = B(t) / N: B rises from 0 to 1 over [0, ramp_in] and falls back to
    0 over [1 - ramp_out, 1] (each a smoothstep, S(x) = x^2 (3 - 2x)), 1
    between; N = 1 - (ramp_in + ramp_out) / 2 makes P(1) = 1. B is C1 with
    B = B' = 0 at both ends, so P is C2."""

    def __init__(self, spec: dict | None = None):
        spec = spec or {}
        kind = spec.get("kind", "plateau")
        if kind != "plateau":
            raise ValueError(f"profile kind {kind!r}: this metro_warp.py knows 'plateau'")
        self.a = float(spec.get("ramp_in", 0.1))
        self.b = float(spec.get("ramp_out", 0.2122))
        if not (0.0 < self.a and 0.0 < self.b and self.a + self.b < 1.0):
            raise ValueError(f"profile ramps {self.a}, {self.b}: each > 0, together < 1")
        self.norm = 1.0 - (self.a + self.b) / 2.0

    def P(self, t, deriv: bool = False):
        """P(t) (and P'(t)) for t in [0, 1], numpy."""
        t = np.clip(np.asarray(t, dtype="float64"), 0.0, 1.0)
        a, b = self.a, self.b
        xi = np.clip(t / a, 0.0, 1.0)
        ui = np.clip((1.0 - t) / b, 0.0, 1.0)
        i_in = a * (xi ** 3 - xi ** 4 / 2.0)
        i_mid = a / 2.0 + (t - a)
        i_out = a / 2.0 + (1.0 - b - a) + b * (0.5 - (ui ** 3 - ui ** 4 / 2.0))
        P = np.where(t < a, i_in, np.where(t > 1.0 - b, i_out, i_mid)) / self.norm
        if not deriv:
            return P
        B = np.where(t < a, xi * xi * (3.0 - 2.0 * xi),
                     np.where(t > 1.0 - b, ui * ui * (3.0 - 2.0 * ui), 1.0))
        return P, B / self.norm

    def P_scalar(self, t: float) -> float:
        a, b = self.a, self.b
        t = min(1.0, max(0.0, t))
        if t < a:
            x = t / a
            i = a * (x ** 3 - x ** 4 / 2.0)
        elif t > 1.0 - b:
            u = (1.0 - t) / b
            i = a / 2.0 + (1.0 - b - a) + b * (0.5 - (u ** 3 - u ** 4 / 2.0))
        else:
            i = a / 2.0 + (t - a)
        return i / self.norm

    def as_dict(self) -> dict:
        return {"kind": "plateau", "ramp_in": self.a, "ramp_out": self.b}


class Town:
    """One town (a half-size disc and its band) or a fixed crop (Caverns).

    centre, R, D in real canvas tiles; K is the box round the similarity disc
    (the fixed crop's own box); image_box is K's image (the half-size disc as
    drawn). The town's world_box in metro_region.json is NOT that: it is the
    whole town as drawn (Region.town_index), disc, band and 1:1 outskirts."""

    def __init__(self, entry: dict, profile: Profile | None = None):
        self.key = entry["key"]
        self.name = entry.get("name", self.key)
        self.map_name = entry.get("map_name", "")
        self.scale = float(entry.get("scale", 0.5))
        self.fixed = bool(entry.get("fixed", False))
        self.core_latlon = tuple(entry.get("core_latlon") or ())
        self.core_canvas = tuple(entry.get("core_canvas") or ())
        self.world_box = tuple(entry.get("world_box") or ())
        self.profile = profile or Profile()
        if self.fixed:
            self.K = tuple(float(v) for v in entry["K_canvas"])
            self.centre = ((self.K[0] + self.K[2]) / 2.0, (self.K[1] + self.K[3]) / 2.0)
            self.R = self.D = self.Z = 0.0
            return
        if not 0.0 < self.scale < 1.0:
            raise ValueError(f"{self.key}: town scale {self.scale} must be in (0, 1)")
        self.centre = tuple(float(v) for v in entry["centre_canvas"])
        self.R = float(entry["R"])
        self.D = float(entry["D"])
        self.Z = self.R + self.D
        cx, cy = self.centre
        self.K = (cx - self.R, cy - self.R, cx + self.R, cy + self.R)
        self._L = math.log(self.Z / self.R)
        self._lns = math.log(1.0 / self.scale)

    @property
    def zone(self) -> bool:
        return not self.fixed

    # -- the radial profile ---------------------------------------------------------

    def _t(self, r):
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.clip(np.log(np.maximum(r, 1e-300) / self.R) / self._L, 0.0, 1.0)

    def g(self, r, deriv: bool = False):
        """g(r) (and dg/dr): map radius = r g(r) round the centre."""
        r = np.asarray(r, dtype="float64")
        t = self._t(r)
        if not deriv:
            P = self.profile.P(t)
        else:
            P, dP = self.profile.P(t, deriv=True)
        g = self.scale * np.exp(P * self._lns)
        g = np.where(r >= self.Z, 1.0, np.where(r <= self.R, self.scale, g))
        if not deriv:
            return g
        with np.errstate(divide="ignore", invalid="ignore"):
            dg = g * self._lns * dP / (self._L * r)
        dg = np.where((r > self.R) & (r < self.Z), dg, 0.0)
        return g, dg

    def g_scalar(self, r: float) -> float:
        if r <= self.R:
            return self.scale
        if r >= self.Z:
            return 1.0
        t = math.log(r / self.R) / self._L
        return self.scale * math.exp(self.profile.P_scalar(t) * self._lns)

    def map_radius(self, r):
        return np.asarray(r, dtype="float64") * self.g(r)

    def real_radius(self, rho):
        """The r with r g(r) = rho (0 <= rho < Z): rho / s inside the disc's
        image, else bisection on [R, Z] (r g(r) is strictly increasing)."""
        rho = np.asarray(rho, dtype="float64")
        out = rho / self.scale
        band = rho > self.scale * self.R
        if np.any(band):
            q = rho[band]
            lo = np.full(q.shape, self.R)
            hi = np.full(q.shape, self.Z)
            for _ in range(64):
                mid = 0.5 * (lo + hi)
                big = mid * self.g(mid) > q
                hi = np.where(big, mid, hi)
                lo = np.where(big, lo, mid)
            out = out.copy()
            out[band] = 0.5 * (lo + hi)
        return out

    def real_radius_scalar(self, rho: float) -> float:
        if rho <= self.scale * self.R:
            return rho / self.scale
        lo, hi = self.R, self.Z
        for _ in range(64):
            mid = 0.5 * (lo + hi)
            if mid * self.g_scalar(mid) > rho:
                hi = mid
            else:
                lo = mid
        return 0.5 * (lo + hi)

    # -- shapes -----------------------------------------------------------------------

    def T(self, x, y):
        """The town's similarity (valid in the disc)."""
        cx, cy = self.centre
        s = 1.0 if self.fixed else self.scale
        return cx + s * (x - cx), cy + s * (y - cy)

    def T_inv(self, x, y):
        cx, cy = self.centre
        s = 1.0 if self.fixed else self.scale
        return cx + (x - cx) / s, cy + (y - cy) / s

    def image_box(self):
        """K as drawn: the half-size disc's box (the crop itself for Caverns)."""
        x0, y0 = self.T(self.K[0], self.K[1])
        x1, y1 = self.T(self.K[2], self.K[3])
        return (x0, y0, x1, y1)

    def zone_box(self):
        cx, cy = self.centre
        return (cx - self.Z, cy - self.Z, cx + self.Z, cy + self.Z)

    def weight(self, x, y):
        """1 in the disc, falling to 0 at the zone's edge (1 - P(t)); 1 in a
        fixed crop, 0 outside it."""
        x = np.asarray(x, dtype="float64")
        y = np.asarray(y, dtype="float64")
        if self.fixed:
            x0, y0, x1, y1 = self.K
            return ((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)).astype("float64")
        r = np.hypot(x - self.centre[0], y - self.centre[1])
        return 1.0 - self.profile.P(self._t(r))


class Region:
    def __init__(self, data: dict, path: Path | None = None):
        self.data = data
        self.path = Path(path) if path else None
        formula = str(data.get("warp", FORMULA))
        if formula != FORMULA:
            raise ValueError(f"metro_region.json warp {formula!r}: this metro_warp.py knows "
                             f"{FORMULA!r} (re-run tools/make_metro_region.py)")
        self.world_offset = tuple(int(v) for v in data.get("world_offset", WORLD_OFFSET))
        c = data.get("canvas", [0, 0, 21000, 21000])
        self.canvas = tuple(float(v) for v in c)
        self.region_world = tuple(int(v) for v in data.get("region_world") or ()) or None
        self.region_cells = tuple(int(v) for v in data.get("region_cells") or ()) or None
        self.city = CityFrame(tuple(data.get("city_bbox") or CITY_BBOX),
                              float(data.get("city_rotation", CITY_ROTATION)))
        self.profile = Profile(data.get("profile"))
        self.towns = [Town(t, self.profile) for t in data.get("towns", [])]
        self.zones = [t for t in self.towns if t.zone]

    def in_canvas(self, x, y):
        x0, y0, x1, y1 = self.canvas
        return (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)

    # -- the contract ------------------------------------------------------------------

    def forward(self, x, y):
        """Real canvas tiles -> map tiles (numpy-vectorised; scalars welcome)."""
        x = np.asarray(x, dtype="float64")
        y = np.asarray(y, dtype="float64")
        fx = np.array(x, dtype="float64")
        fy = np.array(y, dtype="float64")
        for town in self.zones:
            cx, cy = town.centre
            dx, dy = x - cx, y - cy
            r = np.hypot(dx, dy)
            m = r < town.Z
            if not np.any(m):
                continue
            g = town.g(r)
            fx = np.where(m, cx + g * dx, fx)
            fy = np.where(m, cy + g * dy, fy)
        inside = self.in_canvas(x, y)
        fx = np.where(inside, x, fx)
        fy = np.where(inside, y, fy)
        if fx.ndim == 0:
            return float(fx), float(fy)
        return fx, fy

    def forward_scalar(self, x: float, y: float) -> tuple[float, float]:
        """forward() for one point, in plain floats (KnoxMap's hot path)."""
        X0, Y0, X1, Y1 = self.canvas
        if X0 <= x <= X1 and Y0 <= y <= Y1:
            return x, y
        for town in self.zones:
            cx, cy = town.centre
            dx, dy = x - cx, y - cy
            r = math.hypot(dx, dy)
            if r < town.Z:
                g = town.g_scalar(r)
                return cx + g * dx, cy + g * dy
        return x, y

    def jacobian(self, x, y):
        """(J00, J01, J10, J11) of forward at real positions (analytic)."""
        x = np.asarray(x, dtype="float64")
        y = np.asarray(y, dtype="float64")
        j00 = np.ones(np.broadcast(x, y).shape)
        j11 = np.ones_like(j00)
        j01 = np.zeros_like(j00)
        j10 = np.zeros_like(j00)
        for town in self.zones:
            cx, cy = town.centre
            dx, dy = x - cx, y - cy
            r = np.hypot(dx, dy)
            m = r < town.Z
            if not np.any(m):
                continue
            g, dg = town.g(r, deriv=True)
            with np.errstate(divide="ignore", invalid="ignore"):
                k = np.where(r > 0, dg / r, 0.0)
            j00 = np.where(m, g + k * dx * dx, j00)
            j01 = np.where(m, k * dx * dy, j01)
            j10 = np.where(m, k * dx * dy, j10)
            j11 = np.where(m, g + k * dy * dy, j11)
        inside = self.in_canvas(x, y)
        j00 = np.where(inside, 1.0, j00)
        j11 = np.where(inside, 1.0, j11)
        j01 = np.where(inside, 0.0, j01)
        j10 = np.where(inside, 0.0, j10)
        return j00, j01, j10, j11

    def det_j(self, x, y):
        j00, j01, j10, j11 = self.jacobian(x, y)
        return j00 * j11 - j01 * j10

    def sigma(self, x, y):
        """(smallest, largest) singular value of J at real positions: how much
        the ground is squeezed and stretched there (1, 1 off the zones)."""
        smin, smax = singular_values(*self.jacobian(x, y))
        if np.ndim(smin) == 0:
            return float(smin), float(smax)
        return smin, smax

    def local_scale(self, x, y):
        """sqrt(|det J|) at a real position: 1 on the canvas."""
        v = np.sqrt(np.abs(self.det_j(x, y)))
        return float(v) if np.ndim(v) == 0 else v

    def inverse(self, x, y, tol: float = 1e-7, iters: int = 80):
        """Map tiles -> real canvas tiles (exact: identity, or a radius solve
        in a zone's image; tol and iters are kept for callers)."""
        tx = np.asarray(x, dtype="float64")
        ty = np.asarray(y, dtype="float64")
        scalar = tx.ndim == 0 and ty.ndim == 0
        tx, ty = np.broadcast_arrays(np.atleast_1d(tx), np.atleast_1d(ty))
        px = np.array(tx, dtype="float64")
        py = np.array(ty, dtype="float64")
        for town in self.zones:
            cx, cy = town.centre
            dx, dy = tx - cx, ty - cy
            rho = np.hypot(dx, dy)
            m = rho < town.Z            # the zone's image is the same disc
            if not np.any(m):
                continue
            r = town.real_radius(rho[m])
            with np.errstate(divide="ignore", invalid="ignore"):
                f = np.where(rho[m] > 0, r / rho[m], 0.0)
            px[m] = cx + f * dx[m]
            py[m] = cy + f * dy[m]
        inside = self.in_canvas(tx, ty)
        px = np.where(inside, tx, px)
        py = np.where(inside, ty, py)
        if scalar:
            return float(px.ravel()[0]), float(py.ravel()[0])
        return px, py

    def inverse_scalar(self, x: float, y: float, tol: float = 1e-9,
                       iters: int = 60) -> tuple[float, float]:
        """inverse() for one point, in plain floats (KnoxMap's to_latlon)."""
        X0, Y0, X1, Y1 = self.canvas
        if X0 <= x <= X1 and Y0 <= y <= Y1:
            return x, y
        for town in self.zones:
            cx, cy = town.centre
            dx, dy = x - cx, y - cy
            rho = math.hypot(dx, dy)
            if rho < town.Z:
                if rho == 0.0:
                    return cx, cy
                f = town.real_radius_scalar(rho) / rho
                return cx + f * dx, cy + f * dy
        return x, y

    # -- lat/lon and world ------------------------------------------------------------------

    def city_px(self, lat, lon):
        """The city's own (unwarped) projection, as KnoxMap's Projector has it."""
        px, py = self.city.to_px(lat, lon)
        if np.ndim(px) == 0:
            return float(px), float(py)
        return px, py

    def city_latlon(self, x, y):
        lat, lon = self.city.to_latlon(x, y)
        if np.ndim(lat) == 0:
            return float(lat), float(lon)
        return lat, lon

    def latlon_to_world(self, lat, lon):
        x, y = self.forward(*self.city.to_px(lat, lon))
        ox, oy = self.world_offset
        if np.ndim(x) == 0:
            return float(x) + ox, float(y) + oy
        return x + ox, y + oy

    def world_to_latlon(self, X, Y):
        ox, oy = self.world_offset
        x, y = self.inverse(np.asarray(X, dtype="float64") - ox,
                            np.asarray(Y, dtype="float64") - oy)
        return self.city_latlon(x, y)

    def town_index(self, x, y):
        """Index into self.towns of the town each REAL canvas position belongs
        to on the ground, -1 for the city (numpy-vectorised). make_metro_region
        draws each town's world_box round these tiles; town_at_world then goes
        by the boxes. The real position decides: inside the city canvas it is
        the city (Battlefield, east Republic and SE Willard included); outside,
        the first town whose disc or inner band (weight >= 0.5) holds it, or
        the fixed crop (Caverns); else the first town whose real core box holds
        it; else the city (open country)."""
        x = np.asarray(x, dtype="float64")
        y = np.asarray(y, dtype="float64")
        x, y = np.broadcast_arrays(x, y)
        out = np.full(x.shape, -1, dtype=np.int32)
        free = ~self.in_canvas(x, y)
        for i, town in enumerate(self.towns):
            hit = free & (town.weight(x, y) >= 0.5)
            out[hit] = i
            free &= ~hit
        for i, town in enumerate(self.towns):
            box = town.core_canvas or town.K
            hit = free & (x >= box[0]) & (x <= box[2]) & (y >= box[1]) & (y <= box[3])
            out[hit] = i
            free &= ~hit
        return out

    def town_index_at_world(self, X, Y):
        """town_index() for world tiles (map side): -1 for the city."""
        ox, oy = self.world_offset
        x, y = self.inverse(np.asarray(X, dtype="float64") - ox,
                            np.asarray(Y, dtype="float64") - oy)
        return self.town_index(x, y)

    def town_at_world(self, X, Y):
        """Town key for one world tile, or "springfield".

        When metro_region.json has every town's world_box (the town as drawn:
        disjoint boxes, each off the city canvas), the box that holds the tile
        decides, as tools/lots_target.town_at does; elsewhere it is the city.
        Without the boxes, town_index decides."""
        X, Y = float(X), float(Y)
        boxes = [t.world_box for t in self.towns]
        if all(len(b) == 4 for b in boxes):
            if getattr(self, "_extras", None) is None:
                self._extras = town_extra_boxes(self.data)
            for town, b in zip(self.towns, boxes):
                if any(c[0] <= X < c[2] and c[1] <= Y < c[3] for c in [b] + self._extras.get(town.key, [])):
                    return town.key
            return "springfield"
        i = int(np.ravel(self.town_index_at_world(X, Y))[0])
        return "springfield" if i < 0 else self.towns[i].key

    def town(self, key: str) -> Town | None:
        for town in self.towns:
            if town.key == key:
                return town
        return None


MIN_EXTRA_SIDE = 64    # tiles: a sliver thinner than this is a rounding edge, not ground


def rect_minus(a, b) -> list:
    """Rectangle a minus rectangle b ([x0, y0, x1, y1], ends exclusive): up to four pieces."""
    if a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]:
        return [list(a)]
    out = []
    if a[1] < b[1]:
        out.append([a[0], a[1], a[2], b[1]])
    if b[3] < a[3]:
        out.append([a[0], b[3], a[2], a[3]])
    y0, y1 = max(a[1], b[1]), min(a[3], b[3])
    if a[0] < b[0]:
        out.append([a[0], y0, b[0], y1])
    if b[2] < a[2]:
        out.append([b[2], y0, a[2], y1])
    return out


def town_extra_boxes(spec: dict) -> dict:
    """{town key: [world boxes]}: each town's real 1993 core box (core_canvas, drawn 1:1
    off its zone) that lies outside its own world_box, the city box and every other
    town's box. Willard's core wraps the canvas's north-west corner: the part north of
    the canvas would otherwise count as the city (user's decision D7, 2026-11-22).
    Read from metro_region.json as it is: the region file itself is not changed (it is
    an input of the generated map)."""
    ox, oy = spec["world_offset"]
    city = spec["city_world_box"]
    towns = spec["towns"]
    out = {}
    for t in towns:
        core = t.get("core_canvas")
        if not core or len(core) != 4:
            continue
        pieces = [[math.floor(core[0] + ox), math.floor(core[1] + oy),
                   math.ceil(core[2] + ox), math.ceil(core[3] + oy)]]
        for other in [city, t["world_box"]] + [u["world_box"] for u in towns if u is not t]:
            pieces = [q for p in pieces for q in rect_minus(p, other)]
        pieces = [p for p in pieces if p[2] - p[0] >= MIN_EXTRA_SIDE and p[3] - p[1] >= MIN_EXTRA_SIDE]
        if pieces:
            out[t.get("key")] = pieces
    return out


def load(path=None) -> Region:
    path = Path(path) if path else DEFAULT_PATH
    with open(path, encoding="utf-8") as fh:
        return Region(json.load(fh), path)
