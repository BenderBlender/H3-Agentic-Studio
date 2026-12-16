"""Run CPU verification and publish the comparison after the already running workers finish."""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import time
from compare import JOB, load
from status import update


def wait_for(case):
    while True:
        try:
            path=JOB/(case+".json")
            if path.exists():
                state=load(path)
                if state["status"]!="running":
                    if state["status"]!="done":
                        raise RuntimeError(f"Check {case}.log")
                    print(datetime.now(),case,"done",flush=True)
                    return
            if time.time()-(JOB/"temperature.csv").stat().st_mtime>240:
                raise RuntimeError("No current readings. Review the render before verification.")
        except json.JSONDecodeError:
            pass
        time.sleep(12)


def run(script,*args):
    subprocess.run([sys.executable,"-B",str(Path(__file__).with_name(script)),*args],check=True)


if __name__=="__main__":
    wait_for("04_ic_control")
    run("compare.py","4")
    wait_for("05_ic_early")
    run("compare.py","4","5")
    run("report.py")
    update()
    print("PASS",datetime.now())
