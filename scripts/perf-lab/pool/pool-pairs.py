"""Alternate fresh processes. Leave the CSV usable if a later run fails."""
import csv
import os
from pathlib import Path
import subprocess
import sys

from check import COLUMNS, matrix, check_runs

executable = Path(sys.argv[1]).resolve()
mode = {
    (): "normal",
    ("--cold",): "cold",
    ("--sustained",): "sustained",
    ("--confirm",): "confirm",
}[tuple(sys.argv[3:])]
destination = Path(sys.argv[2]) / ("measurements.csv" if mode == "normal" else f"{mode}.csv")
env = {**os.environ, "DYLD_LIBRARY_PATH": os.environ["CAP_NATIVE_LIBRARY_PATH"]}

with destination.open("x", newline="", buffering=1) as output:
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(COLUMNS)
    for case, pair, side in matrix(mode):
        width, mirror, blur, held, frames = case
        command = [
            str(executable), side, str(width), str(int(mirror)),
            str(int(blur)), str(held), str(frames), "30",
        ]
        print(f"pair {pair} {' '.join(command[1:])}", flush=True)
        result = subprocess.check_output(command, env=env, text=True).strip()
        row = [pair, *result.split(",")]
        if len(row) != len(COLUMNS):
            raise ValueError(result)
        writer.writerow(row)

check_runs(destination)
