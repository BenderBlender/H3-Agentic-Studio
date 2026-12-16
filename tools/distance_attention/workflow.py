"""Opt-in H3 distance trial for a custom scene. Use the Regenerate Python runtime."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import BIN, DEST, ROOT, VARIANTS, ThermalController, prepare, temperatures

DRAFT = dict(off="06_spark_control", early="03_spark_early",
             dense="00_dense_control", readme="01_dense_readme", local="02_dense_local")
IC = dict(off="04_ic_control", early="05_ic_early")


def configure(flags, args):
    if args.draft_profile != "turbo_v4" or args.draft_steps is not None or not args.draft_sigma_refiner:
        flags.error("The isolated workflow expects Turbo v4 and the standard 6+1 draft schedule")
    if args.ic_sampler != "hf8" or args.tail_first or args.tail_last or args.spatial_tiles or args.prompt_by_window:
        flags.error("Use full-frame IC hf8 with a single prompt")
    if args.draft_only and args.distance_ic != "off":
        flags.error("IC distance requires the second pass")
    args.bin = BIN
    os.environ["DISTANCE_DENSE"] = "0" if VARIANTS[DRAFT[args.distance_draft]][1] else "1"
    for stage, case in (("TELA_H3_DISTANCE", DRAFT[args.distance_draft]), ("TELA_IC_DISTANCE", IC[args.distance_ic])):
        params = VARIANTS[case][2]
        os.environ.pop(stage, None)
        if params:
            os.environ[stage] = " ".join(map(str,params))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
        epilog="Other flags follow tools/h3_regenerate_workflow.py. Run with --workflow-help for the list.")
    parser.add_argument("--distance-draft", choices=DRAFT, default="off", help="dense = full attention control")
    parser.add_argument("--distance-ic", choices=IC, default="off")
    parser.add_argument("--workflow-help", action="store_true")
    parser.add_argument("--check", action="store_true", help="Print the plan without loading the model")
    own, rest = parser.parse_known_args()
    if not all((BIN/name).is_file() for name in ("h3_thermal.dll", "tela_ic_thermal.exe")):
        parser.error("Build the isolated binaries first")
    prepare()
    sys.path.insert(0, str(DEST))
    import h3_regenerate_workflow as h3
    sys.argv[1:] = ["--help"] if own.workflow_help else rest
    args = h3.parse_args()
    args.distance_draft, args.distance_ic = own.distance_draft, own.distance_ic
    configure(parser, args)
    cfg = json.loads((ROOT/"studio_config.json").read_text(encoding="utf-8-sig"))
    if args.draft_lora_dir is None:
        args.draft_lora_dir = Path(cfg.get("models_dir") or args.models)/"loras"
    settings = h3.draft_settings(args.draft_profile, args.draft_sigma_refiner, args.models, args.draft_lora_dir)
    required = [args.prompt_file, *args.ref, *h3.recipe_paths(args.models, args.ic_sampler).values(),
                *(path for path, mode in settings.loras)]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        parser.error("Missing files " + ", ".join(missing))
    print(f"draft={args.distance_draft}  IC={args.distance_ic}  bin={args.bin}  output={args.output}", flush=True)
    if own.check:
        return
    scratch = args.output.parent / ".regenerate-cache" / "distance"
    scratch.mkdir(parents=True, exist_ok=True)
    for key in ("TEMP", "TMP", "TMPDIR"):
        os.environ[key] = str(scratch)
    os.environ.update(TELA_GPU_LIMIT="75", COMFYUI_MODELS="off")
    controller = ThermalController(lambda:temperatures(shutil.which("nvidia-smi")))
    controller.start(cfg.get("gpu_auto_thermal", True))
    try:
        channel = controller.connect(args.device, scratch)
        if not channel:
            raise OSError("Thermal channel unavailable")
        os.environ.update(channel)
        h3.run(args)
    finally:
        controller.close()


if __name__ == "__main__":
    main()
