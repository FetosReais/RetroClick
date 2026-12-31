"""Compare native framing on the same scene. No network traffic or browser data."""

import base64
import json
import os
import random
import statistics
import tempfile
import time
from pathlib import Path

import native


def run():
    rng = random.Random(13)
    with tempfile.TemporaryDirectory(
        prefix="rc-", dir="tests" if native.os.name == "nt" else "/tmp"
    ) as dest:
        native.folder = str(Path(dest).resolve())
        procs = [native.start(False), native.start(True)]
        records = []
        try:
            for size in [0, 80_000, 360_000]:
                jpeg = (
                    "data:image/jpeg;base64,"
                    + base64.b64encode(rng.randbytes(size)).decode()
                )
                scene = {
                    "blocks": [
                        {
                            "label": f"Orbital flight {n}",
                            "url": f"https://example.org/{n}",
                        }
                        for n in range(100)
                    ]
                }
                if size:
                    scene["blocks"][0]["img"] = jpeg
                p = procs[0]
                assert native.ask(
                    p,
                    "put",
                    tab="t",
                    at=int(time.time() * 1000),
                    site="https://example.org",
                    scene=scene,
                )["ok"]
                item = native.ask(p, "list")["items"][0]
                samples = [[], []]
                for n in range(54):
                    for j in [n % 2, 1 - n % 2]:
                        start = time.perf_counter()
                        result = native.ask(procs[j], "seek", id=item["id"])
                        elapsed = 1000 * (time.perf_counter() - start)
                        assert result["scene"] == scene
                        if n >= 4:
                            samples[j].append(elapsed)
                record = {"photo_bytes": size}
                for label, values in zip(["legacy", "direct"], samples):
                    record[label] = {
                        "median_ms": round(statistics.median(values), 3),
                        "p95_ms": round(sorted(values)[47], 3),
                    }
                print(record, flush=True)
                records.append(record)
                assert native.ask(p, "clear")["ok"]
            if os.getenv("RC_TRANSPORT_REPORT"):
                Path(os.environ["RC_TRANSPORT_REPORT"]).write_text(
                    json.dumps(records, indent=2), encoding="utf8"
                )
        finally:
            for p in procs:
                native.stop(p)
            time.sleep(3.5)


if __name__ == "__main__":
    run()
