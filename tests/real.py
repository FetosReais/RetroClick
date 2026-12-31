"""Opt-in Windows integration test against public HTTPS sites. No signed-in profiles."""

import asyncio
import base64
import hashlib
import json
import os
import shutil
import tempfile
import time
import winreg
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from browser import BRAVE, EXT, HOST, REG, ROOT, exe
from PIL import Image, ImageChops, ImageStat
from playwright.async_api import async_playwright

URLS = """https://www.nasa.gov/
https://github.com/trending
https://pt.wikipedia.org/wiki/Marte_(planeta)
https://www.theguardian.com/international
https://www.esa.int/
https://godotengine.org/
https://www.smashingmagazine.com/
https://www.mozilla.org/en-US/
https://science.nasa.gov/solar-system/
https://www.python.org/
https://www.theverge.com/
https://www.metmuseum.org/art/collection
https://web.dev/blog
https://www.nationalgeographic.com/
https://www.nasa.gov/missions/
https://commons.wikimedia.org/wiki/Main_Page
https://godotengine.org/showcase/
https://science.nasa.gov/mars/
https://www.smashingmagazine.com/articles/
https://www.nasa.gov/humans-in-space/
""".split()


def origin(url):
    return urlsplit(url).scheme + "://" + urlsplit(url).netloc


# Ground truth is sampled from the real document. No modifications or repeat image requests.
MEASURE = r"""()=>{
 const rect=el=>{
  const r=el.getBoundingClientRect()
  const l=Math.max(0,r.left),t=Math.max(0,r.top),w=Math.min(innerWidth,r.right)-l,h=Math.min(innerHeight,r.bottom)-t
  if(w<3||h<3||!el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}))return
  const hit=document.elementFromPoint(l+w/2,t+h/2)
  if(!hit||(!el.contains(hit)&&!hit.contains(el)))return
  return r
 }
 const links=[...new Set([...document.querySelectorAll('a[href]')].filter(a=>rect(a)&&/^https?:/.test(a.href)).map(a=>a.href))]
 const images=[]
 for(const img of document.images){
   if(!img.complete||!img.naturalWidth)continue
   const r=rect(img)
   if(!r||r.width<24||r.height<24)continue
   let readable=false,jpeg=''
   try{const c=document.createElement('canvas');const scale=Math.min(1,400/Math.max(img.naturalWidth,img.naturalHeight));c.width=Math.max(1,Math.round(img.naturalWidth*scale));c.height=Math.max(1,Math.round(img.naturalHeight*scale));c.getContext('2d').drawImage(img,0,0,c.width,c.height);jpeg=c.toDataURL('image/jpeg',0.78);readable=true}catch{}
   const excluded=!!img.closest('form,[data-private],[data-rc-private],[data-sensitive],[aria-hidden=true],[hidden],dialog,[role=dialog]')
   images.push({nw:img.naturalWidth,nh:img.naturalHeight,jpeg,excluded,src:img.currentSrc,x:r.x,y:r.y,w:r.width,h:r.height,readable})
 }
 const dialogs=[...document.querySelectorAll('dialog[open],[aria-modal="true"],[role="dialog"]:not([aria-hidden="true"])')]
 return {links,images,cssImages:[...document.querySelectorAll('a,article,figure,div,span')].filter(el=>rect(el)&&getComputedStyle(el).backgroundImage.includes('url(')).length,dom:document.getElementsByTagName('*').length,dialogs:dialogs.length,boxes:dialogs.filter(el=>el.getClientRects().length>0).length,displayed:dialogs.filter(el=>el.getClientRects().length>0&&el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})).length,shown:dialogs.filter(el=>rect(el)).length,
 sensitive:!!document.querySelector('input[type=password i],input[autocomplete*="cc-" i],input[autocomplete*="one-time-code" i],iframe[src*="payment" i],iframe[src*="checkout" i],iframe[src*="stripe" i],iframe[src*="paypal" i]'),y:Math.round(scrollY)}
}"""


async def run(dest, out, urls):
    package = os.getenv("RC_PACKAGE")
    ext = dest / "ext"
    shutil.copytree((Path(package) if package else ROOT / "dist") / "chromium", ext)
    m = json.loads((ext / "manifest.json").read_text())
    m["host_permissions"] = sorted({origin(u) + "/*" for u in urls})
    (ext / "manifest.json").write_text(json.dumps(m))
    bg = ext / "background.js"
    bg.write_text(
        bg.read_text(encoding="utf8").replace("app.retroclick.local", HOST),
        encoding="utf8",
    )
    content = ext / "content.js"
    code = content.read_text(encoding="utf8")
    counts = {
        "snap": "async function snapshot(quality, external) {",
        "encode": "function encode(source, img, quality) {",
        "fetch": "const response = await fetch(src, {",
        "put": 'const response = await ask("put",',
    }
    for k, mark in counts.items():
        assert code.count(mark) == 1, mark
        inc = "globalThis.rcBench." + k + "++;"
        code = code.replace(mark, mark + inc if k in ("snap", "encode") else inc + mark)
    content.write_text(
        "globalThis.rcBench={snap:0,encode:0,fetch:0,put:0};\n" + code, encoding="utf8"
    )
    popup = ext / "popup.js"
    code = popup.read_text(encoding="utf8")
    assert "function paint(" in code
    popup.write_text(
        code.replace(
            "function paint(", "globalThis.testPaint=paint; function paint(", 1
        ),
        encoding="utf8",
    )
    external = os.getenv("RC_EXTERNAL") == "1"
    host = dest / "native.json"
    app = Path(package).resolve() / "retroclick.exe" if package else exe
    assert app.is_file()
    host.write_text(
        json.dumps(
            dict(
                name=HOST,
                description="RetroClick public test",
                path=str(app),
                type="stdio",
                allowed_origins=["chrome-extension://" + EXT + "/"],
            )
        )
    )
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG) as k:
        winreg.SetValueEx(k, None, 0, winreg.REG_SZ, str(host))
    report = {
        "external": external,
        "method": "exact JPEG + position",
        "version": m["version"],
        "browser": "Brave" if BRAVE else "Chromium",
        "pages": {},
        "rounds": [],
    }

    def save():
        out.mkdir(parents=True, exist_ok=True)
        (out / "metrics.json").write_text(json.dumps(report, indent=2))

    async with async_playwright() as p:
        opts = {"executable_path": BRAVE} if BRAVE else {"channel": "chromium"}
        ctx = await p.chromium.launch_persistent_context(
            dest / "profile",
            headless=True,
            **opts,
            viewport={"width": 1366, "height": 800},
            accept_downloads=False,
            args=[
                f"--disable-extensions-except={ext}",
                f"--load-extension={ext}",
                "--no-first-run",
                "--disable-background-networking",
            ],
            env={**os.environ, "RETROCLICK_HOME": str(dest / "runtime")},
            timeout=30000,
        )
        ctx.set_default_timeout(7000)
        panel = ctx.pages[0]

        async def ask(op, **args):
            return await panel.evaluate(
                "m=>chrome.runtime.sendMessage(m)", dict(op=op, **args)
            )

        try:
            sw = (
                ctx.service_workers[0]
                if ctx.service_workers
                else await ctx.wait_for_event("serviceworker")
            )
            assert EXT in sw.url
            await panel.goto("chrome-extension://" + EXT + "/popup.html")
            assert (await ask("status"))["connected"]
            assert (
                await ask(
                    "save",
                    changes={
                        "capture": "all",
                        "mode": "strict",
                        "seconds": 120,
                        "external": external,
                    },
                )
            )["ok"]
            await asyncio.sleep(1)
            preview = await ctx.new_page()
            await preview.goto(panel.url)
            await preview.evaluate(
                """()=>{const el=document.createElement("div");el.id="renderTest";el.style.cssText="position:fixed;inset:0;z-index:999;background:white";document.body.append(el)}"""
            )
            tabs = {}
            responses = {}

            def remember(r):
                if r.request.resource_type == "image" and r.status == 200:
                    responses.setdefault(r.url, r)

            ctx.on("response", remember)

            async def load(url):
                tab = await ctx.new_page()
                try:
                    r = await tab.goto(
                        url, wait_until="domcontentloaded", timeout=21000
                    )
                    code = r.status if r else 0
                    result = (
                        "ok"
                        if code == 200 and origin(tab.url) == origin(url)
                        else "redirect"
                        if origin(tab.url) != origin(url)
                        else "HTTP"
                    )
                    if result == "ok":
                        tabs[url] = tab
                except Exception as e:
                    code = 0
                    result = next(
                        (x for x in str(e).split() if x.startswith("net::")),
                        type(e).__name__,
                    )
                report["pages"][url] = dict(status=code, result=result)
                print(origin(url), code, result, flush=True)
                if url not in tabs:
                    await tab.close()

            i = 0
            while i < len(urls) and len(tabs) < 20:
                batch = urls[i : i + min(5, 20 - len(tabs))]
                i += len(batch)
                await asyncio.gather(*(load(u) for u in batch))
                save()
            if not tabs:
                raise RuntimeError("No pages loaded")
            await asyncio.sleep(3)
            report["open"] = len(tabs)
            if len(tabs) > 0:
                await next(iter(tabs.values())).bring_to_front()
            print("Public tabs", len(tabs))
            tab_ids = {}
            for tab in await sw.evaluate("chrome.tabs.query({})"):
                if tab.get("url", "").startswith("https://"):
                    tab_ids[tab["url"]] = (await ask("status", tabId=tab["id"]))["tab"]
            all_sources = set()
            all_thumbs = set()
            for step in range(3):
                if step:
                    await asyncio.gather(
                        *(
                            tab.evaluate(
                                "y=>window.scrollTo({top:y,behavior:'instant'})",
                                step * 710,
                            )
                            for tab in tabs.values()
                        ),
                        return_exceptions=True,
                    )
                await asyncio.sleep(3)
                started = time.monotonic()
                result = await ask("list")
                items = result["items"]
                measured = await asyncio.gather(
                    *(t.evaluate(MEASURE) for t in tabs.values()),
                    return_exceptions=True,
                )
                if step == 0:
                    originals = dict(
                        zip(
                            tabs,
                            await asyncio.gather(
                                *(t.screenshot(timeout=12000) for t in tabs.values())
                            ),
                        )
                    )
                row = dict(step=step, records=len(items), used=result["used"], sites={})
                times = []
                for (url, tab), ground in zip(tabs.items(), measured):
                    if not isinstance(ground, dict) or origin(tab.url) != origin(url):
                        print("unavailable", url)
                        continue
                    tabid = tab_ids.get(tab.url)
                    if tabid is None:
                        continue
                    subset = [
                        x
                        for x in items
                        if x["tab"] == tabid and x["site"] == origin(url)
                    ]
                    if not subset and ground["dialogs"]:
                        print(
                            "dialogs",
                            origin(url),
                            ground["dialogs"],
                            ground["boxes"],
                            ground["displayed"],
                            ground["shown"],
                        )
                    blocks = []
                    if subset:
                        t = time.perf_counter()
                        frame = await ask("seek", id=subset[0]["id"])
                        times.append(1000 * (time.perf_counter() - t))
                        blocks = frame.get("scene", {}).get("blocks", [])
                    expected = set(ground.pop("links"))
                    found = {b["url"] for b in blocks if "url" in b}
                    images = ground.pop("images")
                    mae = None
                    if blocks and step == 0 and not ground["displayed"]:
                        original = originals[url]
                        await preview.evaluate(
                            """async scene=>{
                           const el=document.getElementById('renderTest')
                           testPaint(el,scene,()=>{})
                           await Promise.allSettled([...el.querySelectorAll('img')].map(i=>i.decode()))
                        }""",
                            frame["scene"],
                        )
                        replay = await preview.screenshot(timeout=4500)
                        diff = ImageChops.difference(
                            *[
                                Image.open(BytesIO(x)).convert("RGB")
                                for x in (original, replay)
                            ]
                        )
                        mae = round(sum(ImageStat.Stat(diff).mean) / 3, 3)
                        if os.getenv("RC_SHOTS"):
                            for name, data in [("page", original), ("replay", replay)]:
                                (
                                    out / (str(urls.index(url)) + "-" + name + ".png")
                                ).write_bytes(data)
                    matches = remote = ref = 0
                    remote_errors = []
                    for img in images:
                        all_sources.add(img["src"])
                        if (
                            not img["readable"]
                            and img["src"] in responses
                            and any(
                                b.get("img")
                                and all(
                                    abs(b[k] - img[k]) < 2 for k in ["x", "y", "w", "h"]
                                )
                                for b in blocks
                            )
                        ):
                            try:
                                resp = responses[img["src"]]
                                data = await asyncio.wait_for(resp.body(), 2)
                                if len(data) <= 4194304:
                                    img["jpeg"] = await preview.evaluate(
                                        """async ([mime,data,nw,nh])=>{
                                        const i=new Image();i.src='data:'+mime+';base64,'+data;await i.decode()
                                        const c=document.createElement('canvas'), scale=Math.min(1,400/Math.max(nw,nh))
                                        c.width=Math.max(1,Math.round(nw*scale));c.height=Math.max(1,Math.round(nh*scale))
                                        c.getContext('2d').drawImage(i,0,0,c.width,c.height)
                                        return c.toDataURL('image/jpeg',0.78)
                                    }""",
                                        [
                                            resp.headers.get("content-type", "").split(
                                                ";"
                                            )[0],
                                            base64.b64encode(data).decode(),
                                            img["nw"],
                                            img["nh"],
                                        ],
                                    )
                                    ref += 1
                            except Exception:
                                pass
                        if not img["readable"] and img["jpeg"]:
                            candidates = [
                                b["img"]
                                for b in blocks
                                if not b.get("css")
                                and b.get("img")
                                and all(
                                    abs(b[k] - img[k]) < 2 for k in ["x", "y", "w", "h"]
                                )
                            ]

                            def rgb(uri):
                                return Image.open(
                                    BytesIO(base64.b64decode(uri.split(",", 1)[1]))
                                ).convert("RGB")

                            reference = rgb(img["jpeg"])
                            errors = [
                                sum(
                                    ImageStat.Stat(
                                        ImageChops.difference(reference, c)
                                    ).mean
                                )
                                / 3
                                for c in map(rgb, candidates)
                                if c.size == reference.size
                            ]
                            if errors:
                                remote_errors.append(round(min(errors), 6))
                        for b in blocks:
                            if (
                                not b.get("css")
                                and b.get("img")
                                and img["jpeg"] == b["img"]
                                and all(
                                    abs(b[k] - img[k]) < 2 for k in ["x", "y", "w", "h"]
                                )
                            ):
                                matches += 1
                                remote += int(not img["readable"])
                                all_thumbs.add(
                                    hashlib.sha256(b["img"].encode()).digest()
                                )
                                break
                    row["sites"][url] = dict(
                        **ground,
                        frames=len(subset),
                        backgrounds=sum(
                            bool(b.get("css") and b.get("img")) for b in blocks
                        ),
                        blocks=len(blocks),
                        links=len(expected),
                        matched=len(expected & found),
                        images=len(images),
                        excluded=sum(i["excluded"] for i in images),
                        readable=sum(i["readable"] for i in images),
                        thumbs=matches,
                        external_matches=remote,
                        external_refs=ref,
                        external_errors=remote_errors,
                        mae=mae,
                    )
                row["work"] = await sw.evaluate("""async ()=>{
                    const sums={tabs:0,snap:0,encode:0,fetch:0,put:0}
                    await Promise.all((await chrome.tabs.query({})).filter(t=>t.url?.startsWith('https://')).map(async t=>{
                      try{
                        const [r]=await chrome.scripting.executeScript({target:{tabId:t.id},func:()=>globalThis.rcBench})
                        if(r.result){sums.tabs++;for(const k of Object.keys(r.result))sums[k]+=r.result[k]}
                      }catch{}
                    }))
                    return sums
                }""")
                row["elapsed"] = round(time.monotonic() - started, 2)
                row["unique_sources"] = len(all_sources)
                row["unique_thumbs"] = len(all_thumbs)
                row["seek_ms"] = [round(t, 2) for t in times]
                report["rounds"].append(row)
                save()
                print(
                    "round",
                    step,
                    len(items),
                    result["used"],
                    "sites with scene",
                    sum(bool(x["blocks"]) for x in row["sites"].values()),
                    "distinct images",
                    len(all_sources),
                    "matched thumbnails",
                    len(all_thumbs),
                )
            await ask("save", changes={"paused": True})
            await asyncio.gather(
                *(t.close() for t in tabs.values()), return_exceptions=True
            )
            await asyncio.sleep(1)
            remaining = (await ask("list"))["items"]
            report["closed_sites"] = len(
                set(x["site"] for x in remaining if x["closed"])
            )
            report["closed_link_tabs"] = 0
            report["retrieved_after_close"] = []
            report["opened"] = []
            # Only known, public article paths. No query strings or external destinations.
            visit = {
                "https://pt.wikipedia.org": "/wiki/",
                "https://www.smashingmagazine.com": "/202",
                "https://godotengine.org": "/showcase/",
                "https://science.nasa.gov": "/solar-system/",
            }
            checked = set()
            for url, pg in tabs.items():
                key = tab_ids.get(pg.url)
                sample = next(
                    (x for x in remaining if x["tab"] == key and x["closed"]), None
                )
                if not sample:
                    continue
                scene = (await ask("seek", id=sample["id"])).get("scene", {})
                if any(b.get("url") for b in scene.get("blocks", [])):
                    report["closed_link_tabs"] += 1
                    report["retrieved_after_close"].append(url)
                site = origin(url)
                if site in visit and site not in checked:
                    target = next(
                        (
                            b["url"]
                            for b in scene.get("blocks", [])
                            if b.get("url", "").startswith(site + visit[site])
                            and not any(c in b["url"] for c in "?#")
                            and ":" not in b["url"][8:]
                            and b["url"] != url
                        ),
                        None,
                    )
                    if target:
                        checked.add(site)
                        record = {"from": url, "to": target, "loaded": False}
                        try:
                            record["stage"] = "open"
                            async with ctx.expect_page(timeout=6500) as opened:
                                assert (await ask("open", id=sample["id"], url=target))[
                                    "ok"
                                ]
                            pg = await opened.value
                            record["stage"] = "domcontentloaded"
                            try:
                                await pg.wait_for_load_state(
                                    "domcontentloaded", timeout=12000
                                )
                                record["stage"] = "destination"
                                record["same_url"] = pg.url.rstrip(
                                    "/"
                                ) == target.rstrip("/")
                                record.update(
                                    await pg.evaluate("""()=>({
                                    content:document.body.innerText.length>100,
                                    status:performance.getEntriesByType("navigation")[0]?.responseStatus??null
                                })""")
                                )
                                record["loaded"] = (
                                    record["same_url"]
                                    and record["content"]
                                    and record["status"] == 200
                                )
                            finally:
                                await pg.close()
                        except Exception as e:
                            record["error"] = type(e).__name__
                        report["opened"].append(record)
                        print("opened", site, record["loaded"])
            print("Closed", report["closed_sites"], report["closed_link_tabs"])
            save()
        finally:
            try:
                await ask("save", changes={"paused": True})
                await ask("clear")
                report["empty_after_clear"] = not (await ask("list"))["items"]
                save()
            finally:
                await ctx.close()


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        raise SystemExit(
            "Use python tests/real.py <output-dir> to visit public sites in an isolated browser"
        )
    with tempfile.TemporaryDirectory(
        dir=ROOT / "tests", ignore_cleanup_errors=True
    ) as tmp:
        try:
            asyncio.run(run(Path(tmp).resolve(), Path(sys.argv[1]), URLS))
        finally:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG)
            except FileNotFoundError:
                pass
            time.sleep(3.5)
