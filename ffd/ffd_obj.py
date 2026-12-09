import numpy as np
from ncca.ngl import Obj, Vec3

from lattice import Lattice


class FFDObj(Obj):
    def __init__(self, file_name):
        super().__init__()
        self.load(file_name)
        self._bbox_min = Vec3(self.min_x, self.min_y, self.min_z)
        self._bbox_max = Vec3(self.max_x, self.max_y, self.max_z)
        self._rest = np.array([[v.x, v.y, v.z] for v in self.vertex], dtype=np.float32)
        self._positions = self._rest.copy()
        self._stu: np.ndarray | None = None
        self._weights: np.ndarray | None = None
        self._vertex_data: np.ndarray | None = None
        self._corner_index: np.ndarray | None = None

        # extent = self._bbox_max - self._bbox_min
        # # axis aligned edges for now, the stu maths below works for any edges
        # self._s = Vec3(extent.x, 0.0, 0.0)
        # self._t = Vec3(0.0, extent.y, 0.0)
        # self._u = Vec3(0.0, 0.0, extent.z)

    @property
    def bbox_min(self) -> Vec3:
        return self._bbox_min

    @property
    def bbox_max(self) -> Vec3:
        return self._bbox_max

    @property
    def positions(self) -> np.ndarray:
        """The current vertex positions as a (V, 3) numpy array."""
        return self._positions

    @property
    def vertex_data(self) -> np.ndarray:
        """
        The current positions packed as (corners, 8) float32 data, the same layout OpenGLMesh uploads.
        Like OpenGLMesh this only works for triangle meshes.
        """
        if self._vertex_data is None:
            # The GPU wants an expanded triangle list of [x, y, z, nx, ny, nz, u, v] per corner,
            # pack it once and keep the obj vertex index of each corner so after that we only
            # have to overwrite the first three columns.
            self._vertex_data = self.triangle_vertex_data(flip_v=True).reshape(-1, 8)
            self._corner_index = np.array([index for face in self.faces for index in face.vertex], dtype=np.int64)
        self._vertex_data[:, :3] = self._positions[self._corner_index]
        return self._vertex_data

    def bind(self, lattice: Lattice) -> None:
        """
        Embed every rest vertex in the lattice and cache the control point weights.
        This only needs to run again if the rest lattice changes (new shape or bounding box),
        moving the control points does not change the stu values.
        """
        self._stu = np.clip(lattice.embed(self._rest), 0.0, 1.0)
        self._weights = lattice.weights(self._stu)

    def deform(self, lattice: Lattice) -> None:
        """
        Set the mesh vertices from the current lattice cps
        """
        if self._weights is None:
            raise RuntimeError("bind must be called before deform")
        self._positions = lattice.evaluate(self._weights)
