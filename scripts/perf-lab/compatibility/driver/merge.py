"""Build temporary merge trees from the pinned Git objects, leaving refs and files alone."""

import itertools
import os
import subprocess as sp
import tempfile
from pathlib import Path

heads = {
    int(k): v
    for k, v in {
        "5503": "21fa37ad9ab968d0ca79acd149e7c48b5e316f4d",
        "5515": "94e11320e688c91f34ad38100a3fa57884ca0a94",
        "5523": "e8e20bbb32eafcdeba270999d333611b1450349d",
        "5528": "a4a461ca88d3c4c8efb9402b13956c88ac55c696",
        "5530": "f69eb2aeb89cbb630b28e6036cb6e702c162d9ab",
        "5565": "85c90c1a9aba7e9e675e60434e77ad4f9a99dcfd",
    }.items()
}


def git(*args, check=True, stdin=None):
    return sp.run(
        ["git", *map(str, args)],
        text=True,
        capture_output=True,
        check=check,
        input=stdin,
    )


base = "ab926cd3fcdbfd83e6f52e276f8e8ff03cf9153c"
print("main", base)
obj = Path(git("rev-parse", "--git-path", "objects").stdout.strip()).resolve()
with tempfile.TemporaryDirectory(prefix="cap-review-") as tmp:
    os.environ["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = str(obj)
    os.environ["GIT_OBJECT_DIRECTORY"] = tmp
    os.environ["GIT_AUTHOR_NAME"] = os.environ["GIT_COMMITTER_NAME"] = "Cap local check"
    os.environ["GIT_AUTHOR_EMAIL"] = os.environ["GIT_COMMITTER_EMAIL"] = (
        "test@example.invalid"
    )
    os.environ["GIT_AUTHOR_DATE"] = os.environ["GIT_COMMITTER_DATE"] = (
        "2026-12-15T22:45:00Z"
    )

    def trial(order):
        tip = base
        for num in order:
            m = git(
                "merge-tree",
                "--write-tree",
                "--name-only",
                tip,
                heads[num],
                check=False,
            )
            m.check_returncode()
            tree = m.stdout.splitlines()[0]
            tip = git(
                "commit-tree",
                tree,
                "-p",
                tip,
                "-p",
                heads[num],
                stdin="local merge check\n",
            ).stdout.strip()
        print("CLEAN", list(order), tree, flush=True)
        if len(order) == 6:
            assert tree == "607de2f719014cc4d7ea0f34530c4f94a97ba252"
            for tag, objid in [("combined", tree), ("baseline", base)]:
                destination = Path(os.environ["WORK"]).resolve() / tag
                destination.mkdir()
                with sp.Popen(["git", "archive", objid], stdout=sp.PIPE) as proc:
                    sp.run(
                        ["tar", "-x", "-C", str(destination)],
                        stdin=proc.stdout,
                        check=True,
                    )
                assert proc.returncode == 0
                print("Extracted", tag, flush=True)

    for n, sha in heads.items():
        assert git("rev-parse", sha + "^{commit}").stdout.strip() == sha
        trial((n,))
    for combo in itertools.combinations([5523, 5530, 5565], 2):
        trial(combo)
    for order in itertools.permutations([5523, 5530, 5565]):
        trial(order)
    trial([5503, 5515, 5528, 5523, 5530, 5565])
