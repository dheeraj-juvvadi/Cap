"""Compare all 120 open PR merge orders with the tree used in the published compatibility run.
Run from the Cap repository. Temporary commits and trees are isolated from the checkout.
"""

import csv
import itertools
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

heads = {
    int(number): sha
    for number, sha in {
        "5503": "21fa37ad9ab968d0ca79acd149e7c48b5e316f4d",
        "5515": "94e11320e688c91f34ad38100a3fa57884ca0a94",
        "5523": "e8e20bbb32eafcdeba270999d333611b1450349d",
        "5530": "4644f969f590937b741f189b4638f98f918effd4",
        "5565": "85c90c1a9aba7e9e675e60434e77ad4f9a99dcfd",
    }.items()
}
here = Path(__file__).resolve().parent
base = "1ffb28ab4b0121ad0495eab91bd667daaf1bb176"
git_objects = Path(
    subprocess.check_output(
        ["git", "rev-parse", "--git-path", "objects"], text=True
    ).strip()
).resolve()
assert len(heads) == 5
assert all(
    subprocess.run(["git", "cat-file", "-e", sha + "^{commit}"], check=False).returncode
    == 0
    for sha in heads.values()
)
with tempfile.TemporaryDirectory(prefix="cap-order-check-") as tmp:
    env = dict(
        os.environ,
        GIT_OBJECT_DIRECTORY=tmp,
        GIT_ALTERNATE_OBJECT_DIRECTORIES=str(git_objects),
    )
    for role in ("AUTHOR", "COMMITTER"):
        env[f"GIT_{role}_NAME"] = "Isolated merge check"
        env[f"GIT_{role}_EMAIL"] = "test@example.invalid"
        env[f"GIT_{role}_DATE"] = "2026-12-17T06:36:00Z"

    def git(*args, data=b""):
        return subprocess.run(
            ["git", *args], input=data, env=env, stdout=subprocess.PIPE, check=True
        ).stdout

    def commit(job):
        left, right, tree = job
        return (
            git(
                "commit-tree",
                tree,
                "-p",
                left,
                "-p",
                right,
                data=b"local merge check\n",
            )
            .decode()
            .strip()
        )

    tips = {(): base}
    counts = 0
    with ThreadPoolExecutor(max_workers=4) as workers:
        for depth in range(1, 6):
            orders = list(itertools.permutations(heads, depth))
            parents = [(tips[order[:-1]], heads[order[-1]]) for order in orders]
            batch = "".join(f"{a} {b}\n" for a, b in parents).encode()
            output = git("merge-tree", "--write-tree", "--stdin", data=batch)
            trees = []
            for order in orders:
                flag, tree, output = output.split(b"\x00", 2)
                assert flag == b"1" and re.fullmatch(b"[a-f0-9]{40}", tree), (
                    order,
                    flag,
                    tree,
                    output[:200],
                )
                assert output.startswith(b"\x00"), (order, output[:200])
                output = output[1:]
                trees.append(tree.decode())
            assert not output
            counts += len(trees)
            print(
                "Depth",
                depth,
                "clean",
                len(trees),
                "unique trees",
                len(set(trees)),
                flush=True,
            )
            if depth < 5:
                jobs = [
                    (a, b, tree) for (a, b), tree in zip(parents, trees, strict=True)
                ]
                tips = dict(zip(orders, workers.map(commit, jobs), strict=True))
    assert len(set(orders)) == 120 and len(set(trees)) == 1
    expected = trees[0]
    assert counts == 325
    with (here / "all-orders.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["first", "second", "third", "fourth", "fifth", "tree"])
        writer.writerows(
            [*order, tree] for order, tree in zip(orders, trees, strict=True)
        )
    print("Verified", len(orders), "orders against", expected)

    if "--extract" in __import__("sys").argv:
        out = here / "combined"
        out.mkdir()
        with subprocess.Popen(
            ["git", "archive", expected], stdout=subprocess.PIPE, env=env
        ) as source:
            subprocess.run(
                ["tar", "-xf", "-", "-C", str(out)], stdin=source.stdout, check=True
            )
        assert source.returncode == 0
        (here / "combined.tree").write_text(expected + "\n")
