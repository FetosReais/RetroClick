"""Search a thousand index-overflowing frames without retaining browser data."""

import statistics
import tempfile
import time
from pathlib import Path

import native

with tempfile.TemporaryDirectory(
    prefix="rc-", dir="tests" if native.os.name == "nt" else "/tmp"
) as tmp:
    native.folder = str(Path(tmp).resolve())
    p = native.start(True)
    try:
        blocks = [
            {"label": ("A public page with sample text. " * 12)[:350]}
            for _ in range(50)
        ]
        for i in range(1000):
            link = {
                "label": "A story about tides " + str(i),
                "url": f"https://example.org/{i}?ref=secretword",
            }
            assert native.ask(
                p,
                "put",
                tab="tab",
                site="https://example.org",
                scene={"blocks": [*blocks, link]},
                at=int(time.time() * 1000),
            )["ok"]
        listing = native.ask(p, "list")
        assert len(listing["items"]) == 1000
        print("1000 scenes, stored estimate", listing["used"], "bytes")
        for op in ("list", "missing"):
            for query, expected in (
                ("tides 999", 1 if op == "list" else 0),
                ("tides 777", 1),
                ("secretword", 0),
            ):
                samples = []
                for _ in range(5):
                    t = time.perf_counter()
                    items = native.ask(p, op, query=query)["items"]
                    samples.append((time.perf_counter() - t) * 1000)
                    assert len(items) == expected, (op, query, len(items))
                print(
                    op,
                    query,
                    "median_ms",
                    round(statistics.median(samples), 2),
                    flush=True,
                )
    finally:
        native.ask(p, "clear")
        native.stop(p)
        time.sleep(3.5)
