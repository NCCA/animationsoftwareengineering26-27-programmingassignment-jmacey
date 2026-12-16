from pathlib import Path

import numpy as np
from ncca.ngl import Vec3

from ffd_obj import FFDObj
from lattice import Lattice

TEST_DIR = Path(__file__).resolve().parent


def test_contruct():
    obj = FFDObj(f"{TEST_DIR}/unit_cube.obj")
    assert obj
    assert obj.bbox_min == Vec3(-0.5, -0.5, -0.5)
    assert obj.bbox_max == Vec3(0.5, 0.5, 0.5)


def test_keyed_control_point_deforms_mesh() -> None:
    obj = FFDObj(f"{TEST_DIR}/unit_cube.obj")
    lattice = Lattice((2, 2, 2), obj.bbox_min, obj.bbox_max)
    obj.bind(lattice)
    corner = np.all(obj.positions == obj.bbox_min.to_numpy(), axis=1)
    assert corner.any()

    for position in (Vec3(-1, -1, -1), obj.bbox_min):
        lattice.cvs[0].pos = position
        obj.deform(lattice)
        np.testing.assert_allclose(obj.positions[corner][0], position.to_numpy())
