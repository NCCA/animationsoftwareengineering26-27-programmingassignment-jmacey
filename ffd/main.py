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
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtOpenGL import QOpenGLWindow
from PySide6.QtWidgets import QApplication

from ffd_obj import FFDObj
from lattice import Lattice
from manipulator import Manipulator
from picking import PickBuffer, colour_to_float, colours_in_pixels, nearest_colour, pick_region

# half size of the block read around the cursor for a single click pick
PICK_RADIUS = 3


class MainWindow(QOpenGLWindow):
    """
    The main window for the OpenGL application.

    Inherits from QOpenGLWindow to provide a canvas for OpenGL rendering within a PySide6 GUI.
    It handles user input (mouse, keyboard) for camera control and manages the OpenGL context.
    """

    def __init__(self, parent: object = None) -> None:
        super().__init__()
        # --- Camera and Transformation Attributes ---
        self.mouse_global_tx: Mat4 = Mat4()  # Global transformation matrix controlled by the mouse
        self.view: Mat4 = Mat4()
        self.project: Mat4 = Mat4()
        self.model_position: Vec3 = Vec3()  # Position of the model in world space

        # --- Window and UI Attributes ---
        self.window_width: int = 1024  # Window width¦
        self.window_height: int = 720  # Window height
        self.setTitle("Simple FFD Demo")

        # --- Mouse Control Attributes for Camera Manipulation ---
        self.rotate: bool = False  # Flag to check if the scene is being rotated
        self.translate: bool = False  # Flag to check if the scene is being translated (panned)
        self.spin_x_face: int = 0  # Accumulated rotation around the X-axis
        self.spin_y_face: int = 0  # Accumulated rotation around the Y-axis
        self.original_x_rotation: int = 0  # Initial X position of the mouse when a rotation starts
        self.original_y_rotation: int = 0  # Initial Y position of the mouse when a rotation starts
        self.original_x_pos: int = 0  # Initial X position of the mouse when a translation starts
        self.original_y_pos: int = 0  # Initial Y position of the mouse when a translation starts
        self.INCREMENT: float = 0.01  # Sensitivity for translation
        self.ZOOM: float = 0.1  # Sensitivity for zooming
        self.obj = FFDObj("Helix.obj")

        self.lattice: Lattice = Lattice((6, 4, 3), self.obj.bbox_min, self.obj.bbox_max)
        self.obj.bind(self.lattice)
        # It looks from (0, 1, 4) towards (0, 0, 0) with the 'up' direction along the Y-axis.
        self.view = look_at(self.obj.bbox_max * 2.0, self.obj.bbox_min - self.obj.bbox_max, Vec3(0, 1, 0))
        # --- Picking Attributes ---
        self.pick_buffer: PickBuffer | None = None
        self.press_pos = None  # where the left button went down
        self.current_pos = None  # where the mouse is now during a left drag
        self.manipulator = Manipulator()
        self.dragging: bool = False

    def initializeGL(self) -> None:
        """
        Called once when the OpenGL context is first created.
        This is the place to set up global OpenGL state, load shaders, and create geometry.
        """
        self.makeCurrent()  # Make the OpenGL context current in this thread
        # Set the background color to a dark grey
        gl.glClearColor(0.4, 0.4, 0.4, 1.0)
        # Enable depth testing, which ensures that objects closer to the camera obscure those further away
        gl.glEnable(gl.GL_DEPTH_TEST)
        # Enable multisampling for anti-aliasing, which smooths jagged edges
        gl.glEnable(gl.GL_MULTISAMPLE)
        # make sure vao is created before we build it as it used in the re-usable method build_vao
        self.vao = VAOFactory.create_vao(VAOType.SIMPLE_INDEX, gl.GL_LINES)
        self._build_vao()
        ShaderLib.use(DefaultShader.COLOUR)
        ShaderLib.set_uniform("Colour", 1.0, 1.0, 1.0, 1.0)
        Primitives.load_default_primitives()
        Primitives.create(Prims.SPHERE, "sphere", 0.5, 20)
        self.mesh_opengl = OpenGLMesh(self.obj)
        self.mesh_opengl.upload()
        self.pick_buffer = PickBuffer()
        Manipulator.create_geometry()

    def _build_vao(self):
        """Create the lattice line VAO, the edges never change so this is only done once."""
        indices = self.lattice.edges().ravel()
        with self.vao:
            data = IndexVertexData(
                data=self.lattice.points, size=len(indices), indices=indices, index_type=gl.GL_UNSIGNED_SHORT
            )
            self.vao.set_data(data)
            self.vao.set_vertex_attribute_pointer(0, 3, gl.GL_FLOAT, 0, 0)

    def _lattice_changed(self):
        # the stu cords only depend on the rest lattice so bind is done once in __init__
        self._update_buffer(self.vao.get_buffer_id(), self.lattice.points)

        # profiler = cProfile.Profile()
        # profiler.enable()
        self.obj.deform(self.lattice)
        self._update_buffer(self.mesh_opengl.vao.get_buffer_id(), self.obj.vertex_data)
        # profiler.disable()
        # with open("stats.txt", "w") as stream:
        #     stats = pstats.Stats(profiler, stream=stream)
        #     stats.sort_stats("cumulative")
        #     stats.print_stats()

    def _update_buffer(self, buffer_id: int, data) -> None:
        """
        Copy new data into a buffer we already have on the GPU, this is much cheaper than
        making a new VAO as long as the data is the same size as the original.
        """
        self.makeCurrent()
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, buffer_id)
        gl.glBufferSubData(gl.GL_ARRAY_BUFFER, 0, data.nbytes, data)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, 0)

    def paintGL(self) -> None:
        """
        Called every time the window needs to be redrawn.
        This is the main rendering loop where all drawing commands are issued.
        """
        self.makeCurrent()
        # Set the viewport to cover the entire window
        gl.glViewport(0, 0, self.window_width, self.window_height)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        rot_x = Mat4.rotate_x(self.spin_x_face)
        rot_y = Mat4().rotate_y(self.spin_y_face)
        self.mouse_global_tx = rot_y @ rot_x
        # update position
        self.mouse_global_tx[3, 0] = self.model_position.x
        self.mouse_global_tx[3, 1] = self.model_position.y
        self.mouse_global_tx[3, 2] = self.model_position.z

        mvp: Mat4 = self.project @ self.view @ self.mouse_global_tx
        ShaderLib.set_uniform("MVP", mvp)
        gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_FILL)
        with self.vao:
            ShaderLib.set_uniform("Colour", 1.0, 1.0, 1.0, 1.0)
            self.vao.draw()
        self._draw_control_points()
        gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_LINE)

        ShaderLib.set_uniform("MVP", mvp)
        ShaderLib.set_uniform("Colour", 0.6, 0.6, 0.6, 1.0)
        self.mesh_opengl.draw()
        self._draw_manipulator()

    def _update_manipulator(self) -> bool:
        center = self.lattice.selected_center()
        if center is None:
            return False
        self.manipulator.position = center
        return True

    def _draw_manipulator(self) -> None:
        if self._update_manipulator():
            self.manipulator.draw(self.mouse_global_tx, self.view, self.project)

    def _move_selected(self, delta: Vec3) -> None:
        """Move all the selected control points and re-deform the mesh."""
        if self.lattice.move_selected(delta):
            self._lattice_changed()

    def _render_pick_buffer(self) -> None:
        self.makeCurrent()
        with self.pick_buffer:
            gl.glDisable(gl.GL_MULTISAMPLE)
            gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_FILL)
            ShaderLib.use(DefaultShader.COLOUR)
            tx = Transform()
            tx.set_scale(0.05, 0.05, 0.05)
            # this is the same for every control point so only work it out once
            vp = self.project @ self.view @ self.mouse_global_tx
            for cvs in self.lattice:
                pos = cvs.pos
                tx.set_position(pos.x, pos.y, pos.z)
                ShaderLib.set_uniform("MVP", vp @ tx.matrix())
                ShaderLib.set_uniform("Colour", *colour_to_float(cvs.colour_id))
                Primitives.draw(Prims.CUBE)
            if self._update_manipulator():
                self.manipulator.draw_pick(self.mouse_global_tx, self.view, self.project)

    def _end_pick(self) -> None:
        """Put the GL state back how paintGL expects it."""
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.defaultFramebufferObject())
        gl.glEnable(gl.GL_MULTISAMPLE)
        gl.glClearColor(0.4, 0.4, 0.4, 1.0)

    def _pick_handle(self, x: float, y: float) -> None:
        if not self.lattice.selected:
            return None
        region = pick_region(
            x - PICK_RADIUS,
            y - PICK_RADIUS,
            x + PICK_RADIUS,
            y + PICK_RADIUS,
            self.window_width,
            self.window_height,
            self.devicePixelRatio(),
        )
        if region is None:
            return
        self._render_pick_buffer()
        handle = Manipulator.handle_in_pixels(self.pick_buffer.read(*region))
        self._end_pick()
        return handle

    def _pick_point(self, x: float, y: float) -> None:
        """Toggle the selection of the control point under the cursor.

        The rest of the selection is left alone, clicking on nothing does nothing.
        """
        region = pick_region(
            x - PICK_RADIUS,
            y - PICK_RADIUS,
            x + PICK_RADIUS,
            y + PICK_RADIUS,
            self.window_width,
            self.window_height,
            self.devicePixelRatio(),
        )
        if region is None:
            return
        self._render_pick_buffer()
        colour = nearest_colour(self.pick_buffer.read(*region))
        self._end_pick()
        cp = self.lattice.find_by_colour(colour) if colour is not None else None
        if cp is not None:
            self.lattice.toggle([cp])

    def _draw_control_points(self):
        gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_FILL)
        tx = Transform()
        tx.set_scale(0.05, 0.05, 0.05)
        # this is the same for every control point so only work it out once
        vp = self.project @ self.view @ self.mouse_global_tx
        for cvs in self.lattice:
            pos = cvs.pos
            tx.set_position(pos.x, pos.y, pos.z)
            mvp = vp @ tx.matrix()
            ShaderLib.set_uniform("MVP", mvp)
            if cvs.selected:
                ShaderLib.set_uniform("Colour", 1.0, 0.0, 0.0, 0.0)
                Primitives.draw("sphere")
            else:
                ShaderLib.set_uniform("Colour", 1.0, 1.0, 0.0, 0.0)
                Primitives.draw(Prims.CUBE)

    def resizeGL(self, w: int, h: int) -> None:
        """
        Called whenever the window is resized.
        It's crucial to update the viewport and projection matrix here.

        Parameters
        ----------
            w : int
                The new width of the window.
            h : int
                The new height of the window.
        """
        # Update the stored width and height, considering high-DPI displays
        self.window_width = int(w * self.devicePixelRatio())
        self.window_height = int(h * self.devicePixelRatio())
        self.project = perspective(45.0, float(w) / h, 0.01, 350.0)
        self.pick_buffer.resize(self.window_width, self.window_height)

    def keyPressEvent(self, event) -> None:
        """
        Handles keyboard press events.

        Parameters
        ----------
            event
                The QKeyEvent object containing information about the key press.
        """
        key = event.key()
        if key == Qt.Key_Escape:
            self.close()
        elif key == Qt.Key_W:
            gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_LINE)
        elif key == Qt.Key_S:
            gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_FILL)
        elif key == Qt.Key_Space:
            # Reset camera rotation and position
            self.spin_x_face = 0
            self.spin_y_face = 0
            self.model_position.set(0, 0, 0)

        elif key == Qt.Key_A:
            self.lattice.select_all()
        elif key == Qt.Key_N:
            self.lattice.deselect_all()

        elif key == Qt.Key_P:
            self.pick_buffer.save_png("pick_buffer.png")

        elif key == Qt.Key_Up:
            self._move_selected(Vec3(0.0, 0.1, 0.0))
        elif key == Qt.Key_Down:
            self._move_selected(Vec3(0.0, -0.1, 0.0))
        elif key == Qt.Key_Left:
            self._move_selected(Vec3(-0.1, 0.0, 0.0))
        elif key == Qt.Key_Right:
            self._move_selected(Vec3(0.1, 0.0, 0.0))
        elif key == Qt.Key_I:
            self._move_selected(Vec3(0.0, 0.0, -0.1))
        elif key == Qt.Key_O:
            self._move_selected(Vec3(0.0, 0.0, 0.1))

        # Trigger a redraw to apply changes
        self.update()
        super().keyPressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        """
        Handles mouse movement events for camera control.

        Parameters
        ----------
            event
                The QMouseEvent object containing the new mouse position.
        """
        # Rotate the scene if the left mouse button is pressed
        if self.dragging:
            position = event.position()
            dpr = self.devicePixelRatio()
            self._move_selected(self.manipulator.drag(position.x() * dpr, position.y() * dpr))
            self.update()
        if self.rotate and event.buttons() == Qt.LeftButton:
            position = event.position()
            diff_x = position.x() - self.original_x_rotation
            diff_y = position.y() - self.original_y_rotation
            self.spin_x_face += int(0.5 * diff_y)
            self.spin_y_face += int(0.5 * diff_x)
            self.original_x_rotation = position.x()
            self.original_y_rotation = position.y()
            self.update()
        # Translate (pan) the scene if the right mouse button is pressed
        elif self.translate and event.buttons() == Qt.RightButton:
            position = event.position()
            diff_x = int(position.x() - self.original_x_pos)
            diff_y = int(position.y() - self.original_y_pos)
            self.original_x_pos = position.x()
            self.original_y_pos = position.y()
            self.model_position.x += self.INCREMENT * diff_x
            self.model_position.y -= self.INCREMENT * diff_y
            self.update()

    def mousePressEvent(self, event) -> None:
        """
        Handles mouse button press events to initiate rotation or translation.

        Parameters
        ----------
            event
                The QMouseEvent object.
        """
        position = event.position()
        # Left button initiates rotation
        if event.button() == Qt.LeftButton:
            handle = self._pick_handle(position.x(), position.y())
            if handle is not None:
                dpr = self.devicePixelRatio()
                self.manipulator.start_drag(
                    handle,
                    position.x() * dpr,
                    position.y() * dpr,
                    self.mouse_global_tx,
                    self.view,
                    self.project,
                    self.window_width,
                    self.window_height,
                )
                self.dragging = True
                self.update()
                return
            self.press_pos = position
            self.original_x_rotation = position.x()
            self.original_y_rotation = position.y()
            self.rotate = True
        # Right button initiates translation
        elif event.button() == Qt.RightButton:
            self.original_x_pos = position.x()
            self.original_y_pos = position.y()
            self.translate = True

    def mouseReleaseEvent(self, event) -> None:
        """
        Handles mouse button release events to stop rotation or translation.

        Parameters
        ----------
            event
                The QMouseEvent object.
        """
        # Stop rotating when the left button is released
        if event.button() == Qt.LeftButton and self.dragging:
            self.dragging = False
            self.manipulator.end_drag()

        elif event.button() == Qt.LeftButton:
            self._pick_point(self.press_pos.x(), self.press_pos.y())
            self.rotate = False
            self.press_pos = None

        # Stop translating when the right button is released
        elif event.button() == Qt.RightButton:
            self.translate = False
        self.update()

    def wheelEvent(self, event) -> None:
        """
        Handles mouse wheel events for zooming.

        Parameters
        ----------
            event
                The QWheelEvent object.
        """
        # Use the vertical wheel delta (angleDelta().y()) -- .x() is only
        # populated by horizontal scroll gestures, which left plain vertical
        # wheel/trackpad scrolling doing almost nothing and made stray
        # horizontal trackpad noise cause small unintended zoom jumps.
        # Scaling by the delta magnitude (120 = one standard wheel notch)
        # instead of a fixed step also makes fast scrolling zoom
        # proportionally rather than being capped to one step per event.
        delta = event.angleDelta().y()
        self.model_position.z += self.ZOOM * (delta / 120.0)
        self.update()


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
