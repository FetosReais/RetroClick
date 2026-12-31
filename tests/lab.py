"""Run with RC_LAB set to an output directory. See README.md."""

import json
import os
from pathlib import Path

from PIL import Image, ImageChops, ImageStat


def run(ctx, page, worker, ext, port):
    out = Path(os.environ["RC_LAB"])
    out.mkdir(exist_ok=True, parents=True)
    root = f"http://127.0.0.1:{port}/visual.html"
    panel = ctx.new_page()
    panel.goto(f"chrome-extension://{ext}/popup.html")

    def ask(op, **args):
        return panel.evaluate("m=>chrome.runtime.sendMessage(m)", dict(op=op, **args))

    def new_tab(pg, i):
        pg.set_viewport_size({"width": 1024, "height": 720})
        pg.goto(root + f"?tab={i}")
        pg.wait_for_function(
            "document.images[0].complete && document.images[1].complete"
        )
        return pg

    page.bring_to_front()
    new_tab(page, 0)
    page.wait_for_timeout(1500)
    page.mouse.move(6, 6)
    page.screenshot(path=out / "original.png")
    page.evaluate("update(42)")
    page.wait_for_timeout(1050)
    page.keyboard.down("Alt")
    page.mouse.wheel(0, -100)
    page.wait_for_timeout(500)
    assert page.evaluate("document.documentElement.lastElementChild.tagName") == "DIV"
    page.screenshot(path=out / "replay.png")
    page.keyboard.up("Alt")
    images = [
        Image.open(out / f"{name}.png").convert("RGB").crop((0, 0, 1024, 640))
        for name in ["original", "replay"]
    ]
    diff = ImageChops.difference(*images)
    mae = sum(ImageStat.Stat(diff).mean) / 3
    print("visual MAE", round(mae, 3))
    rows = []
    tabs = [page]

    def durations():
        return sum(
            next(
                x["value"]
                for x in c.send("Performance.getMetrics")["metrics"]
                if x["name"] == "ScriptDuration"
            )
            for c in sessions
        )

    try:
        for size in (1, 5, 20):
            while len(tabs) < size:
                tabs.append(new_tab(ctx.new_page(), len(tabs)))
            page.bring_to_front()
            sessions = [ctx.new_cdp_session(t) for t in tabs]
            for c in sessions:
                c.send("Performance.enable")
            page.wait_for_timeout(1200)
            for mode in ("active", "all"):
                assert ask("save", changes=dict(capture=mode))["ok"]
                assert ask("clear")["ok"]
                page.wait_for_timeout(450)
                worker.evaluate("globalThis.traffic={gate:0,put:0}")
                before = durations()
                for n in [1, -1, -2, -3, 2, 3, 4]:
                    page.evaluate("n=>emit(n)", n)
                    page.wait_for_timeout(1050)
                cost = (durations() - before) * 1000
                counts = worker.evaluate("traffic")
                r = ask("list")
                seen = set()
                for item in r["items"]:
                    scene = ask("seek", id=item["id"])["scene"]
                    for b in scene["blocks"]:
                        if b["label"].startswith("Jornal de bordo · "):
                            i, n = map(int, b["label"].split(" · ")[1:])
                            assert any(
                                x.get("img")
                                and x.get("url", "").endswith(f"/rocket?tab={i}&n={n}")
                                for x in scene["blocks"]
                            )
                            seen.add((i, n))
                expected = {
                    (i, n)
                    for i in range(size if mode == "all" else 1)
                    for n in range(1, 5)
                }
                row = dict(
                    tabs=size,
                    mode=mode,
                    **counts,
                    script_ms=round(cost, 2),
                    records=len(r["items"]),
                    bytes=r["used"],
                    seen=len(seen & expected),
                    expected=len(expected),
                    unexpected=len(seen - expected),
                )
                rows.append(row)
                print(row, flush=True)
                (out / "report.json").write_text(
                    json.dumps(dict(mae=mae, rows=rows), indent=2)
                )
            for c in sessions:
                c.detach()
    finally:
        ask("clear")
    assert all(x["seen"] == x["expected"] and not x["unexpected"] for x in rows)
