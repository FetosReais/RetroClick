"""Exercise release inputs in a disposable checkout, without changing the user's index."""

import importlib.util
import subprocess
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "rc_pack", Path(__file__).resolve().parents[1] / "packaging/pack.py"
)
pack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)

with tempfile.TemporaryDirectory(prefix="rc-inputs-") as tmp:
    work = Path(tmp).resolve()
    root = work / "checkout"
    root.mkdir()
    for name in pack.ROOT_FILES:
        (root / name).write_text("original")

    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True)

    git("init", "-q")
    git("add", "--", *pack.ROOT_FILES)
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "Fixture",
    )
    (root / "extension").mkdir()
    (root / "extension" / "untracked.ts").write_text("local")
    (root / "dist").mkdir()
    (root / "dist" / "retroclick.exe").write_text("stale")
    src = work / "export"
    pack.snapshot(root, src)
    assert (src / "README.md").read_text() == "original"
    assert not (src / "dist").exists() and not (src / "extension").exists()
    (root / "README.md").write_text("edited")
    for staged in [False, True]:
        if staged:
            git("add", "README.md")
        try:
            pack.snapshot(root, work / "rejected")
        except ValueError as e:
            assert "Tracked changes" in str(e)
        else:
            raise AssertionError("Included edited sources in a release")
    pack.snapshot(src, work / "from-zip")
    assert (work / "from-zip" / "README.md").read_text() == "original"
    print(
        "PASS clean export, ignored build outputs, staged and unstaged changes, Git-free sources"
    )
