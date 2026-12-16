"""CPU-only checks. Simulated temperatures never change device settings."""
from pathlib import Path
import json
import mmap
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from studio import app, thermal


class ThermalTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name)
        self.ctrl = thermal.ThermalController(lambda: {0: 72})
        self.addCleanup(self.ctrl.close)

    def test_thresholds_and_hysteresis(self):
        policy = thermal.ThermalPolicy()
        self.assertEqual([policy.sample(t) for t in [81, 82, 83, 86, 89, 82, 82, None, 85, 85, 85, 85]],
                         [100, 75, 75, 60, 45, 45, 45, 45, 45, 45, 45, 60])
        self.assertEqual([policy.sample(t) for t in [82]*4 + [78]*4], [60, 60, 60, 75, 75, 75, 75, 100])

    def test_no_device_or_failed_poll(self):
        with patch("studio.thermal.subprocess.run") as run, patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": ""}):
            run.return_value.stdout = "0, 71\n1, N/A\n2, 89\n3, 255\n"
            self.assertEqual(thermal.temperatures("smi"), {0: 71, 2: 89})
            with patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": "2,0"}):
                self.assertEqual(thermal.temperatures("smi"), {1: 71, 0: 89})
            run.side_effect = subprocess.TimeoutExpired("smi", 1)
            self.assertEqual(thermal.temperatures("smi"), {})
        file = self.path / "file"
        file.touch()
        self.assertEqual(self.ctrl.connect(0, file), {})
        self.assertFalse(self.ctrl.snapshot(0)["available"])

    def test_live_channels_and_manual_limit(self):
        paths = [Path(self.ctrl.connect(i, self.path)[thermal.DUTY_FILE]) for i in (0, 1)]
        with paths[0].open("rb") as src, mmap.mmap(src.fileno(), 1, access=mmap.ACCESS_READ) as view:
            self.assertEqual(view[0], 100)
            self.ctrl.update({0: 87, 1: 70})
            self.assertEqual(view[0], 60)
            self.assertEqual(paths[1].read_bytes()[0], 100)
            self.ctrl.update({})
            self.assertIsNone(self.ctrl.snapshot(0)["temperature"])
            self.assertEqual(view[0], 60)
            self.ctrl.toggle(False)
            self.assertEqual(view[0], 100)
            self.assertEqual(self.ctrl.snapshot(0, 50)["effective_limit"], 50)
            self.ctrl.toggle(True)
            self.assertEqual(view[0], 60)
        self.ctrl.close()
        self.assertFalse(any(p.exists() for p in paths))

    def test_settings_and_native_environment(self):
        config = self.path / "cfg.json"
        stub = self.path / "worker"
        stub.touch()
        with patch.object(app, "CONFIG_FILE", config), patch.object(app, "ROOT_DIR", self.path), \
             patch.object(app, "THERMAL", self.ctrl), patch.object(app, "THERMAL_WORKERS", (stub,)), \
             patch.dict(os.environ, {"TELA_GPU_LIMIT": "75"}):
            self.assertTrue(app.api_thermal()["enabled"])
            env = app._thermal_env({"gpu_limit": 85})
            self.assertTrue(Path(env[thermal.DUTY_FILE]).is_file())
            self.assertEqual(env["TELA_GPU_LIMIT"], "75")
            self.assertEqual(app._thermal_env({"gpu_limit": 50})["TELA_GPU_LIMIT"], "50")
            app.api_save_settings(app.SettingsReq(gpu_auto_thermal=False))
            self.assertFalse(json.loads(config.read_text(encoding="utf8"))["gpu_auto_thermal"])
            self.assertFalse(app.api_thermal()["enabled"])
            app.api_save_settings(app.SettingsReq(gpu_auto_thermal=True))
            self.assertTrue(app.api_thermal()["enabled"])

    @unittest.skipUnless((app.ROOT_DIR / "work/studio_thermal/thermal_live.exe").is_file(), "optional MSVC probe")
    def test_running_native_process(self):
        exe = app.ROOT_DIR / "work/studio_thermal/thermal_live.exe"
        env = dict(os.environ, PATH=str(app.BIN_DIR) + os.pathsep + os.environ["PATH"])
        shared = self.ctrl.connect(0, self.path)[thermal.DUTY_FILE]
        with subprocess.Popen([str(exe), shared], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True, env=env) as p:
            try:
                for temp, enabled, expected in [(70, True, 100), (82, True, 75), (87, True, 60),
                                                (90, True, 45), (90, False, 100), (90, True, 45)]:
                    self.ctrl.update({0: temp})
                    self.ctrl.toggle(enabled)
                    p.stdin.write("1\n")
                    p.stdin.flush()
                    value, manual, delay = p.stdout.readline().split()
                    self.assertEqual(int(value), expected)
                    self.assertEqual(int(manual), min(expected, 70))
                    self.assertEqual(float(delay) > 0, expected < 100)
            finally:
                p.stdin.close()
                p.wait(timeout=5)
        self.assertEqual(p.returncode, 0)

    @unittest.skipUnless(os.getenv("TELA_TEST_THERMAL_CUDA") == "1", "opt-in when CUDA is idle")
    def test_live_cuda_switch(self):
        """Use real Studio settings and the stream boundary with synthetic sensor readings."""
        exe = app.ROOT_DIR / "work/studio_thermal/thermal_live.exe"
        env = dict(os.environ, PATH=str(app.BIN_DIR) + os.pathsep + os.environ["PATH"])
        with patch.object(app, "CONFIG_FILE", self.path / "settings.json"), \
             patch.object(app, "ROOT_DIR", self.path), patch.object(app, "THERMAL", self.ctrl), \
             patch.object(self.ctrl, "start"), patch.dict(os.environ, {"TELA_GPU_LIMIT": "100"}):
            channel = app._thermal_env(app.load_config())[thermal.DUTY_FILE]
            env[thermal.DUTY_FILE] = channel
            with subprocess.Popen([str(exe), channel, "--stream"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, env=env) as p:
                try:
                    for t, enabled, wanted in [(70, True, 100), (82, True, 75), (86, True, 60),
                                               (89, True, 45), (89, False, 100), (89, True, 45)]:
                        self.ctrl.update({0: t})
                        app.api_save_settings(app.SettingsReq(gpu_auto_thermal=enabled))
                        self.assertEqual(app.api_thermal()["effective_limit"], wanted)
                        p.stdin.write("1\n")
                        p.stdin.flush()
                        value, manual, pause = p.stdout.readline().split()
                        print(f"sensor={t} enabled={enabled} native={value} manual70={manual} pause_ms={pause}")
                        self.assertEqual(int(value), wanted)
                        self.assertEqual(int(manual), min(70, wanted))
                        if wanted == 100:
                            self.assertLess(float(pause), 15)
                        else:
                            self.assertGreaterEqual(float(pause), 120 * (100 - wanted) / wanted - 18)
                finally:
                    p.stdin.close()
                    p.wait(timeout=5)
            self.assertEqual(p.returncode, 0)
