"""Studio GPU temperature monitoring and cooperative pacing of its native workers."""
from __future__ import annotations

import mmap
import os
from pathlib import Path
import subprocess
import tempfile
import threading

DUTY_FILE = "TELA_STUDIO_DUTY_FILE"


class ThermalPolicy:
    # (enter at, leave at, percent of compute time). Cool down one level at a time.
    levels = ((0, 0, 100), (82, 78, 75), (86, 82, 60), (89, 85, 45))
    cool_samples = 4

    def __init__(self):
        self.level = self.cool = 0

    @property
    def duty(self):
        return self.levels[self.level][2]

    def sample(self, temp):
        if temp is None:
            self.cool = 0  # Never infer cooling from a failed sensor.
        elif self.level + 1 < len(self.levels) and temp >= self.levels[self.level + 1][0]:
            while self.level + 1 < len(self.levels) and temp >= self.levels[self.level + 1][0]:
                self.level += 1
            self.cool = 0
        elif self.level and temp <= self.levels[self.level][1]:
            self.cool += 1
            if self.cool >= self.cool_samples:
                self.level -= 1
                self.cool = 0
        else:
            self.cool = 0
        return self.duty


def temperatures(smi):
    readings = {}
    if not smi:
        return readings
    try:
        result = subprocess.run(
            [smi, "--query-gpu=index,temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, encoding="ascii", errors="replace", timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return readings
    for line in result.stdout.splitlines():
        try:
            device, value = map(int, line.split(","))
            if device >= 0 and 0 <= value <= 125:
                readings[device] = value
        except ValueError:
            continue
    visible = os.environ.get("CUDA_VISIBLE_DEVICES", "").strip()
    if visible in {"NoDevFiles", "-1"}:
        return {}
    if visible:
        devices = [tok.strip() for tok in visible.split(",") if tok.strip()]
        if all(tok.isdigit() for tok in devices):
            return {i: readings[int(dev)] for i, dev in enumerate(devices) if int(dev) in readings}
    return readings


class ThermalController:
    """One sampler per Studio, one shared byte per device. The UI never drives the loop."""

    def __init__(self, read, interval=3):
        self.read = read
        self.interval = interval
        self.enabled = True
        self.policies = {}
        self.channels = {}
        self.values = {}
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread = None

    def start(self, enabled):
        with self.lock:
            if self.thread is None:
                self.enabled = bool(enabled)
                self.thread = threading.Thread(target=self._loop, name="tela-temperature", daemon=True)
                self.thread.start()

    def _loop(self):
        while not self.stop.is_set():
            self.update(self.read())
            if self.stop.wait(self.interval):
                return

    def update(self, readings):
        with self.lock:
            self.values = dict(readings)
            for device in self.policies.keys() | readings.keys():
                self.policies.setdefault(device, ThermalPolicy()).sample(readings.get(device))
            self._publish()

    def _publish(self):
        for device, (_, shared) in self.channels.items():
            shared[0] = self.policies[device].duty if self.enabled else 100

    def toggle(self, enabled):
        with self.lock:
            self.enabled = bool(enabled)
            self._publish()

    def connect(self, device, directory):
        with self.lock:
            self.policies.setdefault(device, ThermalPolicy())
            if device not in self.channels:
                path = None
                try:
                    directory = Path(directory)
                    directory.mkdir(exist_ok=True, parents=True)
                    with tempfile.NamedTemporaryFile(dir=directory, prefix=f"tela-gpu{device}-",
                                                     suffix=".duty", delete=False) as output:
                        path = Path(output.name)
                        output.write(bytes([100]))
                        output.flush()
                        shared = mmap.mmap(output.fileno(), 1, access=mmap.ACCESS_WRITE)
                except OSError:
                    if path:
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            pass
                    return {}
                self.channels[device] = (path, shared)
                self._publish()
            return {DUTY_FILE: str(self.channels[device][0])}

    def snapshot(self, device, manual=100):
        with self.lock:
            available = device in self.channels
            duty = self.policies[device].duty if available and self.enabled else 100
            return dict(device=device, temperature=self.values.get(device), enabled=self.enabled,
                        available=available, auto_limit=duty, manual_limit=manual,
                        effective_limit=min(duty, manual))

    def close(self):
        self.stop.set()
        with self.lock:
            for path, shared in self.channels.values():
                shared.close()
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            self.channels.clear()
