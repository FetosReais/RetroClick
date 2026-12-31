"""Register a locally built binary for the current user on Linux or macOS."""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--remove", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if sys.platform not in ("darwin", "linux"):
        parser.error("Use windows.ps1 on Windows")
    home = Path.home()
    exe = home / ".retroclick/bin/retroclick"
    source = (
        Path(
            os.environ.get(
                "CARGO_TARGET_DIR", Path(__file__).resolve().parent.parent / "target"
            )
        ).resolve()
        / "release/retroclick"
    )
    mac = sys.platform == "darwin"
    base = (
        home / "Library/Application Support"
        if mac
        else Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    )
    chrome = (
        [
            "Google/Chrome",
            "Chromium",
            "BraveSoftware/Brave-Browser",
            "Microsoft Edge",
            "com.operasoftware.Opera",
        ]
        if mac
        else [
            "google-chrome",
            "chromium",
            "BraveSoftware/Brave-Browser",
            "microsoft-edge",
            "opera",
        ]
    )
    roots = [(base / x / "NativeMessagingHosts", False) for x in chrome]
    roots.append(
        (
            base / "Mozilla/NativeMessagingHosts"
            if mac
            else home / ".mozilla/native-messaging-hosts",
            True,
        )
    )
    name = "app.retroclick.local"
    os.umask(0o077)
    for folder, _ in roots:
        f = folder / (name + ".json")
        if f.exists() and json.loads(f.read_text()).get("path") != str(exe):
            raise RuntimeError("Different registration at " + str(f))
    if not (args.remove or args.check):
        exe.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source, exe)
        exe.chmod(0o700)
    for folder, firefox in roots:
        f = folder / (name + ".json")
        print(f)
        if args.check:
            continue
        if args.remove:
            f.unlink(missing_ok=True)
            continue
        folder.mkdir(exist_ok=True, parents=True)
        manifest = dict(
            name=name,
            path=str(exe),
            type="stdio",
            description="RetroClick local history",
        )
        if firefox:
            manifest["allowed_extensions"] = ["retroclick@retroclick.local"]
        else:
            manifest["allowed_origins"] = [
                "chrome-extension://lgchdcpcjlffojcfehlnnpmblnpcdnng/"
            ]
        f.write_text(json.dumps(manifest))
    if args.remove and not args.check:
        exe.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
