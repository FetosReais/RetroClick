"""Measure local IPC and storage of 100 synthetic feed changes, excluding rendering."""

import statistics
import tempfile
import time
from pathlib import Path

import native

with tempfile.TemporaryDirectory(
    prefix="rc-", dir="tests" if native.os.name == "nt" else "/tmp"
) as dest:
    native.folder = str(Path(dest).resolve())
    p = native.start()

    def req(op, **data):
        return native.ask(p, op, **data)

    try:
        for quality in ["balanced", "fast", "max"]:
            req("settings", mb=64, quality=quality, mode="auto", seconds=120)
            samples = []
            for n in range(100):
                blocks = [
                    dict(
                        label=f"Item {n}-{k}",
                        url=f"https://example.org/{n}/{k}",
                        x=100,
                        y=k * 20,
                        w=230,
                        h=20,
                    )
                    for k in range(40)
                ]
                assert req(
                    "put",
                    tab="tab",
                    site="https://example.org",
                    scene=dict(width=960, height=800, blocks=blocks),
                    at=int(time.time() * 1000),
                )["ok"]
            items = req("list")["items"]
            assert len(items) == 100
            for n, item in enumerate(reversed(items)):
                start = time.perf_counter()
                scene = req("seek", id=item["id"])["scene"]
                samples.append((time.perf_counter() - start) * 1000)
                assert scene["blocks"][0]["url"] == f"https://example.org/{n}/0"
            print(
                quality,
                "100/100",
                "median_ms",
                round(statistics.median(samples), 2),
                "p95_ms",
                round(sorted(samples)[94], 2),
            )
            req("clear")
    finally:
        native.stop(p)
        time.sleep(3.3)
