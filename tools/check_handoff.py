"""Check this local Tela installation without starting Studio, CUDA or a render."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from h3_regenerate_workflow import TURBO_8STEP_LORA, recipe_paths  # noqa: E402

_V_SCENE = Path(r"V:\Tela_Output\Monociclo_Compare\Sofia_Spark_OFF_06_08_09")
SCENE = _V_SCENE if _V_SCENE.is_dir() else ROOT / "Monociclo_Compare/Sofia_Spark_OFF_06_08_09"
SERIES = SCENE / "Seeds_10_FP16"
V_MODELS = Path(r"V:\Tela_Models")
LIVE_EXTRA_MODELS = (
    ("controlnet_union_2.0", V_MODELS / "model_patches/minimax_h3_fun_controlnet_union_2.0_pruned_int8_convrot.safetensors"),
    ("codecopsd", V_MODELS / "loras/codecopsd_minimax_h3_ref2va.safetensors"),
    ("relayvsr_x2", V_MODELS / "diffusion_models/relayvsr_x2_lightx2v_int8_convrot.safetensors"),
    ("relayvsr_x4", V_MODELS / "diffusion_models/relayvsr_x4_int8_convrot.safetensors"),
    ("seedvr2_3b", V_MODELS / "diffusion_models/seedvr2_3b_int8_convrot.safetensors"),
    ("relayvsr_flash_vae_x2", V_MODELS / "vae/relayvsr_flash_vae_x2_fp32.safetensors"),
    ("relayvsr_flash_vae_x4", V_MODELS / "vae/relayvsr_flash_vae_x4_fp32.safetensors"),
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def verify(path, expected=None):
    with path.open("rb") as source:
        if expected is None:
            if not source.read(1):
                raise ValueError(f"Empty file: {path}")
            return
        digest = hashlib.sha256()
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"SHA-256 differs from recorded run: {path}")


def check_runtime(run):
    verify(ROOT / "bin/h3_draft_cfg.dll", run["dll_sha256"])
    for name in ("studio/app.py", "studio/static/index.html", "start_tela_studio.bat",
                 "tools/h3_regenerate_workflow.py", "tools/h3_generate_latent.py",
                 "tools/open_h3_regenerate.py", "tools/h3_regenerate_tiles.py",
                 "bin/tela.exe", "bin/h3.dll", "bin/ffmpeg.exe", "bin/ffprobe.exe"):
        verify(ROOT / name)


def check_bundle(run, settings):
    seed = run["seed"]
    bundle = SERIES / f"Sofia_10_{seed}.regenerate"
    manifest = read_json(bundle / "workflow.json")
    expected = dict(settings, draft_seed=seed, draft_preview=run["file"], latent_sha256=run["latent_sha256"])
    if manifest != expected:
        raise ValueError(f"Manifest differs from verification.json for {seed}")
    verify(SERIES / run["file"], run["mp4_sha256"])
    verify(bundle / "draft.mp4", run["mp4_sha256"])
    verify(bundle / "draft.safetensors", run["latent_sha256"])
    verify(bundle / "inputs/prompt.txt", settings["draft_prompt_sha256"])
    for ref in settings["references"]:
        verify(bundle / "inputs" / ref["file"], ref["sha256"])


def probe_storage(folder):
    # Windows tempfile.mkstemp can retry permission failures as name collisions.
    name = folder / f"tela_check_{uuid4().hex}.tmp"
    stream = name.open("xb")
    try:
        with stream:
            stream.write(b"Tela")
        if name.read_bytes() != b"Tela":
            raise ValueError(f"Readback failed: {name}")
    finally:
        name.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-storage", action="store_true",
                        help="Create, read and remove one temporary file in each V: output/cache directory.")
    args = parser.parse_args()
    failures = []

    def check(label, action, *values, optional=False):
        try:
            action(*values)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"{'WARN' if optional else 'CHECK'}  {label}  {exc}")
            if not optional:
                failures.append(label)
        else:
            print(f"OK     {label}")

    print(ROOT)
    try:
        report = read_json(SERIES / "verification.json")
        settings = report["shared_settings"]
        runs = {run["seed"]: run for run in report["runs"]}
        check("Workflow and draft DLL hashes, Studio and CLI files", check_runtime, runs[24107])
        check("Workflow matches FP16 24107 archive hash", verify,
              ROOT / "tools/h3_regenerate_workflow.py", runs[24107]["workflow_sha256"], optional=True)
        for seed in (24107, 24108, 24109):
            check(f"FP16 {seed} manifest, video, latent and inputs", check_bundle, runs[seed], settings)
        check("Three-seed comparison", verify, SERIES / report["comparison"])
        live_models = recipe_paths(Path(r"M:\Models"), "hf8")
        for name, path in live_models.items():
            check(f"Readable: {name}", verify, Path(path))
        check("Readable: draft LoRA", verify, Path(r"M:\Models") / TURBO_8STEP_LORA)
        for name, path in LIVE_EXTRA_MODELS:
            check(f"Readable: {name}", verify, path)
        archive = read_json(SCENE / "_runs/10_Dynamic_CFG_only.json")
        check("Approved #10 MP4", verify, SCENE / archive["output"]["file"], archive["output"]["sha256"])
        check("Approved #10 latent", verify, SCENE / "_runs/10_Dynamic_CFG_only.regenerate/draft.safetensors",
              archive["latent_sha256"], optional=True)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        failures.append("records")
        print(f"CHECK  Project records  {exc}")
    if args.probe_storage:
        for folder in (Path("V:/Tela_Output"), Path("V:/Tela_Cache")):
            check(f"Write/read/delete {folder}", probe_storage, folder)
    else:
        print("SKIP   V: write tests (use --probe-storage)")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
