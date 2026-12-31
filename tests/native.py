"""Run from repo root after cargo build --release."""

import base64
import json
import os
import pathlib
import struct
import subprocess
import tempfile
import time
import uuid

exe = (
    pathlib.Path(os.environ.get("CARGO_TARGET_DIR", "target")).resolve()
    / "release"
    / ("retroclick.exe" if os.name == "nt" else "retroclick")
)
profile = str(uuid.uuid4())


def ask(proc, op, **kwargs):
    packet = json.dumps(dict(rid=1, op=op, **kwargs)).encode()
    proc.stdin.write(struct.pack("=I", len(packet)) + packet)
    proc.stdin.flush()
    parts = []
    while True:
        header = proc.stdout.read(4)
        assert len(header) == 4, proc.poll()
        v = json.loads(proc.stdout.read(struct.unpack("=I", header)[0]))
        assert v["rid"] == 1
        if "value" in v:
            assert not parts
            return v["value"]
        assert v["seq"] == len(parts)
        parts.append(base64.b64decode(v["data"]))
        if v["last"]:
            return json.loads(b"".join(parts))


def start(direct=False):
    p = subprocess.Popen(
        [str(exe)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env={**os.environ, "RETROCLICK_HOME": folder},
    )
    assert ask(p, "hello", v=1, profile=profile, direct=direct)["version"] == 1
    return p


def stop(p):
    p.stdin.close()
    assert p.wait(timeout=5) == 0


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(
        prefix="rc-", dir="tests" if os.name == "nt" else "/tmp"
    ) as tmp:
        folder = str(pathlib.Path(tmp).resolve())
        p = start()
        scene = {"blocks": [{"label": "x" * 1_080_000}]}
        assert ask(
            p,
            "put",
            tab="t",
            site="https://example.org",
            at=int(time.time() * 1000),
            scene=scene,
        )["ok"]
        assert ask(p, "close", tab="t")["ok"]
        stop(p)
        p = start(True)
        # Simulate an older client splitting a UTF-16 pair. A bad packet
        # must not take down the connection for the next valid request.
        packet = rb'{"rid":2,"op":"list","query":"\ud83d"}'
        p.stdin.write(struct.pack("=I", len(packet)) + packet)
        p.stdin.flush()
        size = struct.unpack("=I", p.stdout.read(4))[0]
        assert json.loads(p.stdout.read(size)) == {
            "rid": 0,
            "value": {"error": "invalid"},
        }
        items = ask(p, "list")["items"]
        assert items[0]["closed"]
        assert ask(p, "seek", id=items[0]["id"])["scene"] == scene
        assert ask(p, "clear")["ok"]
        assert not ask(p, "list")["items"]
        stop(p)
        print(
            "PASS 1.08 MB snapshot, chunked reply, close, reconnect, purge", flush=True
        )
        time.sleep(3.5)
