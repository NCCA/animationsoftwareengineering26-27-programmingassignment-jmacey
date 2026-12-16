import json
from pathlib import Path

import numpy as np
from ncca.ngl import Vec3


class NGLEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Vec3):
            return [obj.x, obj.y, obj.z]

        if isinstance(obj, np.generic):
            return obj.item()

        if isinstance(obj, np.ndarray):
            return obj.tolist()

        return super().default(obj)


class AnimationData:
    def __init__(self, start_frame: int, end_frame: int, fps: int = 24):
        self._frame_data = dict()
        self._start_frame = start_frame
        self._end_frame = end_frame
        self._fps = fps

    @property
    def keys(self):
        return self._frame_data

    @property
    def start_frame(self):
        return self._start_frame

    @start_frame.setter
    def start_frame(self, frame):
        self._start_frame = frame

    @property
    def end_frame(self):
        return self._end_frame

    @start_frame.setter
    def end_frame(self, frame):
        self._end_frame = frame

    @property
    def fps(self):
        return self._fps

    @fps.setter
    def start_frame(self, fps: int):
        self._fps = fps

    def set_key(self, frame, keys):
        self._frame_data[frame] = keys

    def remove_key(self, frame, keys): ...

    def save(self, filename: str | Path) -> None:
        """Save the animation data to a JSON file."""
        output = {
            "start_frame": self.start_frame,
            "end_frame": self.end_frame,
            "fps": self.fps,
            "anim_data": self._frame_data,
        }

        with open(filename, "w", encoding="utf-8") as anim_data:
            json.dump(output, anim_data, indent=4, cls=NGLEncoder)

    def load(self, filename): ...
