"""The main lattice and control point module for the FFD algorithm

This module contains the `ControlPoint` and `Lattice` classes

Typical usage will be that Lattice is constructed and uses the Control points.

Notes :
    Does CP need to be public? Lattice will create so perhaps could be private


"""

import numpy as np
from ncca.ngl import Vec3

from bernstein import bernstein_array
from colour_generator import RGB, colour_generator

colour_generator.reserve((255, 0, 0))
colour_generator.reserve((0, 255, 0))
colour_generator.reserve((0, 0, 255))


class ControlPoint:
    """Single Control Point for the Lattice.
    Args :
        pos : initial position of the CP : Vec3
        pos_store : optional (3,) numpy array to keep the position in
        selected_store : optional (1,) bool numpy array to keep the selection in

    Attributes :
        pos : Vec3 the current cp position
        selected : bool if the cp is active
    """

    def __init__(self, pos: Vec3, pos_store: np.ndarray | None = None, selected_store: np.ndarray | None = None):
        if not isinstance(pos, Vec3):
            raise ValueError("need Vec3 only")
        # The Lattice passes in views into its own numpy arrays so moving or selecting a cp
        # changes the lattice data directly, on its own a cp just makes small arrays.
        self._pos = np.zeros(3, dtype=np.float32) if pos_store is None else pos_store
        self._pos[:] = pos.to_numpy()
        self._selected = np.zeros(1, dtype=bool) if selected_store is None else selected_store
        self._colour_id = colour_generator.get_next_colour_id()

    @property
    def colour_id(self) -> RGB:
        return self._colour_id

    @property
    def pos(self) -> Vec3:
        return Vec3(*self._pos)

    @pos.setter
    def pos(self, value: Vec3):
        self._pos[:] = value.to_numpy()

    @property
    def selected(self) -> bool:
        return bool(self._selected[0])

    def toggle_selected(self) -> None:
        """toggle if the control point is selected"""
        self._selected[0] = not self._selected[0]

    def move(self, delta: Vec3):
        self._pos += delta.to_numpy()


class Lattice:
    """
    FFD control lattice of ControlPoints emebedded in a bounding box

    Args :
        shape : number of control points in s,t,u
        bbox_min the min corner of the Lattice : Vec3
        bbox_max the max corner of the lattice : Vec3
    """

    def __init__(self, shape: tuple[int, int, int], bbox_min: Vec3, bbox_max: Vec3):
        if len(shape) != 3 or any(int(n) < 2 for n in shape):
            raise ValueError("Lattice must have more than 2 control points in each direction")
        if not isinstance(bbox_min, Vec3) or not isinstance(bbox_max, Vec3):
            raise ValueError("Need Vec3 only")
        self._shape = shape
        self._origin = bbox_min.copy()
        extent = bbox_max - bbox_min
        # axis aligned edges used later for the actual maths
        self._s = Vec3(extent.x, 0.0, 0.0)
        self._t = Vec3(0.0, extent.y, 0.0)
        self._u = Vec3(0.0, 0.0, extent.z)
        self._volume = float(self._t.cross(self._u).dot(self._s))
        self._embed_matrix = self._build_embed_matrix()
        # (N, 3) rest positions, the live positions and a selection mask, all in index() order
        self._rest = self._build_grid()
        self._points = self._rest.copy()
        self._selected = np.zeros(len(self._rest), dtype=bool)
        # each cp gets a view of its row so cp.move() writes straight into self._points
        self._cvs = [
            ControlPoint(Vec3(*p), self._points[i], self._selected[i : i + 1]) for i, p in enumerate(self._rest)
        ]
        self._edges = self._build_edges()
        # reverse lookup so a picked colour gives us the control point back
        self._by_colour = {cp.colour_id: cp for cp in self._cvs}

    @property
    def shape(self) -> tuple[int, int, int]:
        return self._shape

    @property
    def cvs(self) -> tuple[ControlPoint, ...]:
        return tuple(self._cvs)

    @property
    def points(self) -> np.ndarray:
        """The live (N, 3) float32 control point positions, change them via the cvs or move_selected."""
        return self._points

    @property
    def origin(self) -> Vec3:
        return self._origin

    @property
    def s(self) -> Vec3:
        return self._s

    @property
    def t(self) -> Vec3:
        return self._t

    @property
    def u(self) -> Vec3:
        return self._u

    @property
    def volume(self) -> float:
        return self._volume

    def toggle(self, cvs) -> None:
        """Flip the selection of the given control points, leaving the rest alone."""
        for cp in cvs:
            cp.toggle_selected()

    def find_by_colour(self, colour: RGB) -> ControlPoint | None:
        """Return the control point drawn with this picking colour, or None."""
        return self._by_colour.get(tuple(colour))

    def _build_grid(self) -> np.ndarray:
        """
        Evenly spaced points X0  + i/(l-1)S + j/(m-1) T + k/(n-1) U as an (N, 3) array
        """
        l, m, n = self._shape
        # indexing="ij" keeps k changing fastest so row (i * m + j) * n + k matches index()
        i, j, k = np.meshgrid(np.linspace(0, 1, l), np.linspace(0, 1, m), np.linspace(0, 1, n), indexing="ij")
        grid = (
            self._origin.to_numpy()
            + i[..., None] * self._s.to_numpy()
            + j[..., None] * self._t.to_numpy()
            + k[..., None] * self._u.to_numpy()
        )
        return grid.reshape(-1, 3).astype(np.float32)

    def __len__(self) -> int:
        return len(self._cvs)

    def index(self, i: int, j: int, k: int) -> int:
        """Convert (i,j,k) lattice cords into flat list index"""
        l, m, n = self._shape
        if not (0 <= i < l and 0 <= j < m and 0 <= k < n):
            raise IndexError(f"({i},{j},{k}) outside lattice of shape {self._shape}")
        return (i * m + j) * n + k

    def __getitem__(self, ijk: tuple[int, int, int]) -> ControlPoint:
        return self._cvs[self.index(*ijk)]

    def __iter__(self):
        return iter(self._cvs)

    @property
    def selected(self) -> list[ControlPoint]:
        return [self._cvs[i] for i in np.flatnonzero(self._selected)]

    def selected_center(self) -> Vec3 | None:
        if not self._selected.any():
            return None
        return Vec3(*self._points[self._selected].mean(axis=0))

    def move_selected(self, delta: Vec3) -> bool:
        """Move every selected control point by delta, returns False if nothing is selected."""
        if not self._selected.any():
            return False
        self._points[self._selected] += delta.to_numpy()
        return True

    def select_all(self):
        self._selected[:] = True

    def deselect_all(self):
        self._selected[:] = False

    def _build_edges(self) -> np.ndarray:
        """(E, 2) pairs of cv indices joined by a lattice line, these only depend on the shape."""
        l, m, n = self._shape
        index = np.arange(l * m * n).reshape(l, m, n)
        # neighbours along i, j and k are found by slicing the index grid one step apart
        pairs = (
            (index[:-1, :, :], index[1:, :, :]),
            (index[:, :-1, :], index[:, 1:, :]),
            (index[:, :, :-1], index[:, :, 1:]),
        )
        return np.concatenate([np.column_stack((a.ravel(), b.ravel())) for a, b in pairs])

    def edges(self) -> np.ndarray:
        return self._edges

    def _build_embed_matrix(self) -> np.ndarray:
        """
        The 3x3 matrix M so that stu = (point - origin) @ M (see Sederberg and Parry paper).
        Each column is one of the TxU / (TxU . S) terms, they only depend on the lattice
        edges so we work them out once here rather than for every vertex.
        """
        s = self._s.to_numpy()
        t = self._t.to_numpy()
        u = self._u.to_numpy()
        tu = np.cross(t, u)
        su = np.cross(s, u)
        st = np.cross(s, t)
        return np.column_stack((tu / tu.dot(s), su / su.dot(t), st / st.dot(u)))

    def embed(self, points: np.ndarray) -> np.ndarray:
        """
        Find the local (s,t,u) cords of an (V, 3) array of world space points.
        This is the bit where the Maths comes into play see the notebook section Embedding the object for details.
        """
        return (np.asarray(points, dtype=np.float32) - self._origin.to_numpy()) @ self._embed_matrix

    def weights(self, stu: np.ndarray) -> np.ndarray:
        """
        Build the (V, N) table of how much each control point pulls on each vertex.

        The weight of cp (i,j,k) on a vertex is Bi(s) * Bj(t) * Bk(u), this only depends on
        the stu cords so it can be worked out once at bind time.
        """
        l, m, n = self._shape
        bs = bernstein_array(l - 1, stu[:, 0])  # (V, l)
        bt = bernstein_array(m - 1, stu[:, 1])  # (V, m)
        bu = bernstein_array(n - 1, stu[:, 2])  # (V, n)
        # outer product per vertex gives (V, l, m, n), flattening ijk gives the same order as index()
        table = np.einsum("vi,vj,vk->vijk", bs, bt, bu)
        return table.reshape(len(stu), -1).astype(np.float32)

    def evaluate(self, weights: np.ndarray) -> np.ndarray:
        """
        This calculates the deformed positions, (V, N) weights @ (N, 3) points gives (V, 3).
        It is the same triple sum as the paper, just done for every vertex in one go.
        """
        return weights @ self._points
