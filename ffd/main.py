#!/usr/bin/env -S uv run --script
"""
A template for creating a PySide6 application with an OpenGL viewport using py-ngl.

This script sets up a basic window, initializes an OpenGL context, and provides
standard mouse and keyboard controls for interacting with a 3D scene (rotate, pan, zoom).
It is designed to be a starting point for more complex OpenGL applications.
"""

import argparse
import cProfile
import pstats
import sys
import traceback
from pathlib import Path

import OpenGL.GL as gl
from ncca.ngl import Mat4, Prims, Transform, Vec3, logger, look_at, perspective
from ncca.ngl.opengl import DefaultShader, IndexVertexData, OpenGLMesh, Primitives, ShaderLib, VAOFactory, VAOType
from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow

from animation_control import AnimationControl
from AnimationData import AnimationData
from FFDWidget import FFDWidget
from ui_loader import load_ui


class MainWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__()
        load_ui("main_window.ui", self)
        self.ffd = FFDWidget(self)
        self.main_grid_layout.addWidget(self.ffd, 0, 0)
        self.current_mesh = None
        self.control = AnimationControl(loop=True)
        self.animation_data = AnimationData(self.control.start, self.control.end)
        self.main_grid_layout.addWidget(self.control, 1, 0)
        self._connect_signals_and_slots()

    def _connect_signals_and_slots(self):
        self.load_mesh.clicked.connect(self._load_mesh)
        self.u_divisions.valueChanged.connect(self._reset_mesh)
        self.v_divisions.valueChanged.connect(self._reset_mesh)
        self.n_divisions.valueChanged.connect(self._reset_mesh)
        self.select_all.clicked.connect(self.ffd.select_all)
        self.select_none.clicked.connect(self.ffd.deselect_all)
        self.key_all.clicked.connect(self._key_all)
        self.key_selected.clicked.connect(self._key_selected)
        self.save_animation.clicked.connect(self._save_animation)
        self.control.keyReached.connect(self._update_keys)

    def _key_all(self):
        self.control.set_key()
        keys = []
        for i, cp in enumerate(self.ffd.lattice.cvs):
            keys.append({i: cp.pos})
        self.animation_data.set_key(self.control.frame, keys)

    def _key_selected(self):
        self.control.set_key()
        keys = []
        for i, cp in enumerate(self.ffd.lattice.cvs):
            if cp.selected:
                keys.append({i: cp.pos})
        self.animation_data.set_key(self.control.frame, keys)

    def _update_keys(self):
        keys = self.animation_data.keys[self.control.frame]

        for entry in keys:
            for index, position in entry.items():
                self.ffd.lattice.cvs[index].pos = position
        self.ffd._lattice_changed()
        self.ffd.update()

    def _save_animation(self):
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Animation",
            "",  # start directory
            "Json files (*.json);;All files (*)",
            "Json files (*.json)",
        )
        if selected:
            self.animation_data.save(selected)

    def _load_mesh(self):
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "load obj mesh",
            "",  # start directory
            "OBJ files (*.obj);;All files (*)",
            "OBJ files (*.obj)",
        )
        if selected:
            self.current_mesh = selected
            self._reset_mesh()

    def _reset_mesh(self):
        if self.current_mesh:
            u = self.u_divisions.value()
            v = self.v_divisions.value()
            n = self.n_divisions.value()
            self.ffd.load_mesh_and_lattice(self.current_mesh, u, v, n)


class DebugApplication(QApplication):
    """
    A custom QApplication subclass for improved debugging.

    By default, Qt's event loop can suppress exceptions that occur within event handlers
    (like paintGL or mouseMoveEvent), making it very difficult to debug as the application
    may simply crash or freeze without any error message. This class overrides the `notify`
    method to catch these exceptions, print a full traceback to the console, and then
    re-raise the exception to halt the program, making the error immediately visible.
    """

    def __init__(self, argv):
        super().__init__(argv)
        logger.info("Running in full debug mode")

    def notify(self, receiver, event):
        """
        Overrides the central event handler to catch and report exceptions.
        """
        try:
            # Attempt to process the event as usual
            return super().notify(receiver, event)
        except Exception:
            # If an exception occurs, print the full traceback
            traceback.print_exc()
            # Re-raise the exception to stop the application
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--smoketest",
        nargs="?",
        const=200,
        default=None,
        type=int,
        metavar="MS",
        help="run for MS milliseconds (default 200), print SMOKETEST OK and exit",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="run with DebugApplication (tracebacks from Qt event handlers)",
    )
    args = parser.parse_args()

    # --- Application Entry Point ---

    format: QSurfaceFormat = QSurfaceFormat()
    # Request 4x multisampling for anti-aliasing
    format.setSamples(4)
    # Request OpenGL version 4.1 as this is the highest supported on macOS
    format.setMajorVersion(4)
    format.setMinorVersion(1)
    # Request a Core Profile context, which removes deprecated, fixed-function pipeline features
    format.setProfile(QSurfaceFormat.CoreProfile)
    # Request a 24-bit depth buffer for proper 3D sorting
    format.setDepthBufferSize(24)
    # Set default format for all new OpenGL contexts
    QSurfaceFormat.setDefaultFormat(format)

    if args.debug:
        app = DebugApplication(sys.argv)
    else:
        app = QApplication(sys.argv)

    window = MainWindow()
    # Set the initial window size
    # Show the window
    window.show()
    window.resize(1024, 720)

    if args.smoketest is not None:
        QTimer.singleShot(args.smoketest, lambda: (print("SMOKETEST OK"), app.quit()))

    # Start the application's event loop
    sys.exit(app.exec())
