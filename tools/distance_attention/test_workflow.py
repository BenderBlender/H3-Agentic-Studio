"""CPU-only integration check of stage isolation, references and latent wiring with mocked render calls."""
from pathlib import Path
import sys
import os
import json
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workflow
from run import SOURCE, DEST, STUDY, BIN, prepare, VARIANTS, digest


def check():
    prepare()
    sys.path.insert(0, str(DEST))
    import h3_regenerate_workflow as h3
    ref = json.loads((SOURCE/"workflow.json").read_text(encoding="utf8"))
    refs = [SOURCE/"inputs"/image["file"] for image in ref["references"]]
    argv = ["workflow.py","--frames","240","--seed","24107","--aspect","21:9",
            "--models",r"M:\Models", "--prompt-file",str(SOURCE/"inputs/prompt.txt"),
            *[arg for p in refs for arg in ["--ref",str(p)]]]
    for draft in workflow.DRAFT:
        for ic in workflow.IC:
            with tempfile.TemporaryDirectory(dir=STUDY/"scratch") as tmp:
                seen = []
                def render(cmd, check, env):
                    assert check and Path(cmd[cmd.index("--bin")+1]) == BIN
                    assert all(digest(Path(cmd[i+1]))==img["sha256"] for i,img in
                               zip([i for i, arg in enumerate(cmd) if arg=="--ref"], ref["references"], strict=True))
                    assert digest(Path(cmd[cmd.index("--prompt-file")+1])) == ref["prompt_sha256"]
                    if not seen:
                        case = VARIANTS[workflow.DRAFT[draft]]
                        assert ("spark=off" in cmd) == (not case[1])
                        folder = Path(cmd[cmd.index("--output")+1])
                        folder.mkdir()
                        for leaf in ("draft.safetensors","draft.mp4"):
                            (folder/leaf).write_bytes(b"test")
                    else:
                        case = VARIANTS[workflow.IC[ic]]
                        assert Path(cmd[3]) == DEST/"open_h3_regenerate.py"
                        assert Path(cmd[cmd.index("--latent")+1]).read_bytes()==b"test"
                        assert cmd[cmd.index("--ic-sampler")+1]=="hf8"
                    assert env.get("TELA_H3_DISTANCE")==(" ".join(map(str,case[2])) if case[2] else None)
                    seen.append(case[0])
                args = argv+["--distance-draft",draft,"--distance-ic",ic,"--output",str(Path(tmp)/"test.mp4")]
                with patch.dict(os.environ, TELA_H3_DISTANCE="inherited", TELA_IC_DISTANCE="inherited"), \
                     patch.object(sys,"argv",args), patch.object(h3.subprocess,"run",render), \
                     patch.object(workflow.ThermalController,"start",lambda self, enabled:None):
                    workflow.main()
                assert seen==["draft","ic"]
    print("PASS: independent distance presets, 10 combinations, six original references, prompt and latent transfer")


if __name__ == "__main__":
    check()
