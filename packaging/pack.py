"""Build both Windows release archives from one clean source snapshot."""

import json
import os
import shutil
import subprocess
import tempfile
import tomllib
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = "README.md PRIVACY.md SECURITY.md CONTRIBUTING.md LICENSE .gitignore .gitattributes Cargo.toml Cargo.lock package.json package-lock.json build.mjs tsconfig.json".split()
PATTERNS = [
    "src/*.rs",
    "tests/*.py",
    "packaging/*.py",
    "packaging/*.txt",
    "packaging/*.ps1",
    "extension/*.ts",
    "extension/ui/*",
    "fixtures/**/*.svg",
    "fixtures/**/*.html",
    ".github/**/*.md",
    ".github/**/*.yml",
    "docs/*.md",
    "docs/demo.gif",
]
ASSETS = "manifest.json content.js background.js popup.js try.js popup.css try.css popup.html try.html found.html icon.png mark.svg tide.svg orbit.svg aurora.svg".split()


def inputs(root):
    names = set(ROOT_FILES)
    for pattern in PATTERNS:
        names.update(
            p.relative_to(root).as_posix()
            for p in root.glob(pattern)
            if p.is_file() and not p.name.startswith(".")
        )
    return names


def snapshot(root, dest):
    if (root / ".git").exists():

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root)

        commit = git("rev-parse", "--verify", "HEAD").decode().strip()
        if git("status", "--porcelain=v1", "--untracked-files=no"):
            raise ValueError("Tracked changes detected. Build from a clean commit.")
        # Export the pinned tree, never read tracked files from the working
        # directory after checking it. Untracked and ignored files stay out.
        archive = dest.parent / "snapshot.zip"
        git("archive", "--format=zip", "-o", str(archive), commit)
        with ZipFile(archive) as z:
            names = {i.filename for i in z.infolist() if not i.is_dir()}
            z.extractall(dest)
        if names != inputs(dest):
            raise ValueError(f"Unexpected source tree: {sorted(names ^ inputs(dest))}")
        print("Building commit", commit, flush=True)
    else:
        # An extracted source ZIP does not require Git. Copy only build inputs.
        names = inputs(root)
        for name in names:
            src = root / name
            if src.is_symlink() or not src.resolve().is_relative_to(root):
                raise ValueError(f"Unexpected input: {name}")
            dst = dest / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    return {"RetroClick/" + name: dest / name for name in names}


def build(out, name, files):
    archive = out / name
    with ZipFile(archive, "w") as z:
        for entry, path in sorted(files.items()):
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Unexpected input: {path}")
            info = ZipInfo(entry, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(
                info, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9
            )
    with ZipFile(archive) as z:
        if z.testzip() is not None:
            raise ValueError(f"Corrupt ZIP: {name}")
    print(name, len(files), "files")
    return sha256(archive.read_bytes()).hexdigest() + "  " + name + "\n"


def compile_windows(src, target):
    triple = "x86_64-pc-windows-msvc"
    npm = shutil.which("npm.cmd")
    if os.name != "nt" or not npm:
        raise SystemExit("Use Windows x64 with npm and the Rust MSVC toolchain.")
    env = {
        **os.environ,
        "CARGO_TARGET_DIR": str(target),
        "CARGO_ENCODED_RUSTFLAGS": f"--remap-path-prefix={Path.home()}=~",
    }
    for cmd in (
        [npm, "ci", "--ignore-scripts"],
        [npm, "run", "build"],
        ["cargo", "build", "--locked", "--release", "--target", triple],
    ):
        subprocess.run(cmd, cwd=src, env=env, check=True)
    exe = target / triple / "release/retroclick.exe"
    version = tomllib.loads((src / "Cargo.toml").read_text())["package"]["version"]
    native = subprocess.check_output([exe, "--version"], text=True).strip()
    if (
        native != "RetroClick " + version
        or json.loads((src / "package.json").read_text())["version"] != version
    ):
        raise ValueError("Package versions differ")
    windows = {
        "retroclick.exe": exe,
        "windows.ps1": src / "packaging/windows.ps1",
        "LEIA-ME.txt": src / "packaging/LEIA-ME.txt",
        "LICENSE": src / "LICENSE",
        "PRIVACY.md": src / "PRIVACY.md",
    }
    for engine in ("chromium", "firefox"):
        directory = src / "dist" / engine
        if json.loads((directory / "manifest.json").read_text())["version"] != version:
            raise ValueError(f"Unexpected {engine} version")
        for asset in ASSETS:
            windows[engine + "/" + asset] = directory / asset
    return windows


def main():
    out = Path(os.environ.get("RETROCLICK_OUTPUT", ROOT / "dist")).resolve()
    with tempfile.TemporaryDirectory(prefix="rc-build-") as tmp:
        work = Path(tmp).resolve()
        src = work / "src"
        sources = snapshot(ROOT, src)
        windows = compile_windows(src, work / "target")
        checksums = build(work, "RetroClick-Windows-x64.zip", windows) + build(
            work, "RetroClick-source.zip", sources
        )
        (work / "SHA256SUMS").write_text(checksums, encoding="ascii", newline="\n")
        out.mkdir(parents=True, exist_ok=True)
        for name in (
            "RetroClick-Windows-x64.zip",
            "RetroClick-source.zip",
            "SHA256SUMS",
        ):
            shutil.copyfile(work / name, out / name)
        print(checksums, end="")


if __name__ == "__main__":
    main()
