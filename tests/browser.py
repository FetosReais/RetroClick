"""Windows integration test. Isolated Chromium, test-only native host and localhost permission."""

import json
import os
import shutil
import tempfile
import threading
import time
import uuid
import winreg
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from native import exe
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
EXT = "lgchdcpcjlffojcfehlnnpmblnpcdnng"
HOST = "app.retroclick.test_" + uuid.uuid4().hex
REG = "Software\\Google\\Chrome\\NativeMessagingHosts\\" + HOST
BRAVE = os.environ.get("RETROCLICK_BRAVE")


class Feed(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT / "fixtures"), **kw)

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/visual.html") and os.getenv("RC_LAB"):
            html = (ROOT / "fixtures/jornal.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html)
            return
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()


def check_edges(ctx, view, srv):
    """Keep the same connector and panel alive through all changes."""

    def ask(op, **args):
        return view.evaluate("m=>chrome.runtime.sendMessage(m)", dict(op=op, **args))

    def until(js):
        end = time.monotonic() + 6
        while time.monotonic() < end:
            if view.evaluate(
                "async()=>{const ask=op=>chrome.runtime.sendMessage({op});" + js + "}"
            ):
                return
            view.wait_for_timeout(120)
        raise AssertionError((js, ask("list")))

    assert ask("clear")["ok"]
    page = ctx.new_page()
    page.goto("http://127.0.0.1:" + str(srv.server_port) + "/")
    until("return (await ask('list')).items.length>0")
    page.evaluate(r"""()=>{
        const p=document.createElement('p')
        p.textContent='a '.repeat(179)+'x'+'\u{1F600}'
        const alias=document.createElement('a')
        alias.href='/lost'
        alias.textContent='BEFORE_RC \uD800 after \u{1F600}'
        document.body.replaceChildren(p,alias)
    }""")
    until("""const {items}=await ask('list'); if(!items?.length)return false;
        const result=await chrome.runtime.sendMessage({op:'seek',id:items[0].id})
        return result.scene.blocks.some(b=>b.label.startsWith('BEFORE_RC'))""")
    previous = ask("list")["items"][0]["id"]
    labels = [b["label"] for b in ask("seek", id=previous)["scene"]["blocks"]]
    assert "a " * 179 + "x" in labels, labels
    assert "BEFORE_RC \ufffd after \U0001f600" in labels, labels
    for q in ("q" * 95 + "\U0001f600", "\ud800"):
        assert view.evaluate(
            r"""async q=>!!(await chrome.runtime.sendMessage({op:'list',query:JSON.parse(q)})).items""",
            json.dumps(q),
        )
    page.evaluate("document.querySelector('p').textContent='AFTER_RC'")
    until("""const {items}=await ask('list'); if(!items?.length)return false;
        const result=await chrome.runtime.sendMessage({op:'seek',id:items[0].id})
        return result.scene.blocks.some(b=>b.label==='AFTER_RC')""")
    assert ask("seek", id=previous)["scene"]
    assert ask("list", query="AFTER_RC")["items"]
    print("PASS Unicode boundary, malformed text and query, subsequent scene")
    frames = ask("list")["items"]

    def lost():
        return [x for x in ask("missing")["items"] if x["url"].endswith("/lost")]

    page.evaluate("""()=>{
        const d=document.createElement('dialog')
        d.textContent='PRIVATE_RC'
        document.body.replaceChildren(d)
        d.showModal()
    }""")
    page.wait_for_timeout(950)
    assert not lost() and ask("list")["items"] == frames
    page.evaluate("document.body.replaceChildren()")
    until("return (await ask('missing')).items.some(x=>x.url.endsWith('/lost'))")
    assert len(ask("list")["items"]) == len(frames)
    assert lost()[0]["id"] == frames[0]["id"] and not lost()[0]["closed"]
    page.close()
    until(
        "return (await ask('missing')).items.some(x=>x.url.endsWith('/lost') && x.closed)"
    )
    assert ask("clear")["ok"]
    print("PASS blocked modal, empty feed, no blank frame, close")


def check_privacy(ctx, view, srv):
    page = ctx.new_page()
    root = "http://127.0.0.1:" + str(srv.server_port) + "/"

    def count():
        return view.evaluate(
            "async()=> (await chrome.runtime.sendMessage({op:'list'})).items.length"
        )

    def data():
        return str(
            view.evaluate(
                """async()=>{const r=await chrome.runtime.sendMessage({op:'list'});return Promise.all(r.items.map(x=>chrome.runtime.sendMessage({op:'seek',id:x.id})))}"""
            )
        )

    page.goto(root + "?%2574oken=TEST_PRIVATE")
    page.wait_for_timeout(1100)
    assert count() == 0
    page.goto(root)
    page.wait_for_timeout(1100)
    assert count() >= 1
    page.evaluate("""()=>{
        const a=document.querySelector('#card')
        a.href='/rocket?%2574oken=HIDDEN_RC'
        a.lastElementChild.textContent='BAD_LINK_RC'
        const dialog=document.createElement('dialog')
        dialog.innerHTML='<input autocomplete="cc-number">MODAL_RC'
        document.body.append(dialog)
        document.querySelector('h1').textContent='BEHIND_MODAL_RC'
        dialog.showModal()
    }""")
    page.wait_for_timeout(1200)
    page.evaluate("""()=>{document.querySelector('dialog').remove()
      document.querySelector('h1').textContent='PUBLIC_RC'}""")
    page.wait_for_timeout(1050)
    snapshot = data()
    assert "PUBLIC_RC" in snapshot and not any(
        k in snapshot for k in ["MODAL_RC", "BAD_LINK_RC", "HIDDEN_RC"]
    )
    page.evaluate("""()=>{
        const d=document.createElement("div")
        d.setAttribute("role","dialog")
        d.hidden=true
        d.textContent="PRIVATE_TEMPLATE"
        document.body.append(d)
        document.querySelector("h1").textContent="VISIBLE_OUTSIDE"
    }""")
    page.wait_for_timeout(950)
    assert "VISIBLE_OUTSIDE" in data() and "PRIVATE_TEMPLATE" not in data()
    page.evaluate("""()=>{
        document.querySelector("[role=dialog]").hidden=false
        document.querySelector("h1").textContent="STOP_MODAL"
    }""")
    page.wait_for_timeout(950)
    assert "STOP_MODAL" not in data()
    page.evaluate("""()=>{
        const d=document.querySelector("[role=dialog]")
        d.hidden=true
        d.innerHTML='<input type="password">'
        document.querySelector("h1").textContent="STOP_FIELD"
    }""")
    page.wait_for_timeout(950)
    assert "STOP_FIELD" not in data()
    print("PASS hidden menu, visible dialog, hidden password")
    page.reload()
    page.wait_for_timeout(1200)
    assert "PUBLIC_RC" in data()
    print("PASS encoded token, payment dialog, unsafe destination, reload")
    view.bring_to_front()
    view.locator("#pause").click()
    view.get_by_text("Retomar", exact=True).wait_for()
    page.bring_to_front()
    page.evaluate("document.querySelector('h1').textContent='PAUSED_RC'")
    page.wait_for_timeout(1100)
    assert "PAUSED_RC" not in data()
    page.evaluate("document.querySelector('h1').textContent='RESUMED_RC'")
    view.bring_to_front()
    view.locator("#pause").click()
    view.get_by_text("Pausar", exact=True).wait_for()
    page.bring_to_front()
    page.wait_for_timeout(1200)
    assert "RESUMED_RC" in data()
    page.keyboard.down("Alt")
    page.mouse.wheel(0, -100)
    page.wait_for_timeout(450)
    assert page.evaluate("document.documentElement.lastElementChild.tagName") == "DIV"
    assert view.evaluate(
        "async()=> (await chrome.runtime.sendMessage({op:'clear'})).ok"
    )
    page.wait_for_timeout(1250)
    assert page.evaluate("document.documentElement.lastElementChild.tagName") != "DIV"
    page.keyboard.up("Alt")
    assert count() == 0, data()[:240]
    page.evaluate("document.querySelector('h1').textContent='NEW_RC'")
    page.wait_for_timeout(1000)
    assert "NEW_RC" in data() and "RESUMED_RC" not in data()
    print("PASS pause, resume, purge while overlay open")
    page.close()
    assert view.evaluate(
        "async()=> (await chrome.runtime.sendMessage({op:'clear'})).ok"
    )


def check_external(ctx, view):
    def ask(op, **args):
        return view.evaluate("m=>chrome.runtime.sendMessage(m)", dict(op=op, **args))

    assert not ask("status")["prefs"]["external"]
    page = ctx.new_page()
    fetches = []

    def handle(route):
        req = route.request
        if req.resource_type == "document":
            return route.fulfill(
                content_type="text/html",
                body="".join(
                    f'<img width="90" height="90" alt="{label}" src="https://cdn.sample.test/{path}">'
                    for label, path in [
                        ("allowed", "a.png"),
                        ("blocked", "b.png"),
                        ("skip", "c.png?token=HIDDEN_RC"),
                    ]
                ),
            )
        if req.resource_type == "fetch":
            fetches.append((req.url, req.all_headers()))
        headers = (
            {"Access-Control-Allow-Origin": "*"}
            if req.url.endswith("a.png")
            else {"Access-Control-Allow-Origin": "https://other.test"}
        )
        route.fulfill(
            content_type="image/png",
            body=(ROOT / "extension/ui/icon.png").read_bytes(),
            headers=headers,
        )

    page.route("**/*", handle)
    ctx.add_cookies([dict(name="test", value="dummy", url="https://cdn.sample.test")])
    page.goto("https://www.sample.test/")

    def blocks():
        latest = ask("list")["items"][0]
        return {
            b["label"]: bool(b.get("img"))
            for b in ask("seek", id=latest["id"])["scene"]["blocks"]
        }

    page.wait_for_timeout(1200)
    assert not fetches and blocks() == {"allowed": False, "blocked": False}, blocks()
    assert ask("save", changes={"external": True})["ok"]
    page.wait_for_timeout(1900)
    assert blocks() == {"allowed": True, "blocked": False}, (
        blocks(),
        [u for u, h in fetches],
    )
    assert {u.split("/")[-1] for u, h in fetches} == {"a.png", "b.png"}
    assert all("cookie" not in h and "referer" not in h for u, h in fetches)
    page.evaluate("""()=>{
      document.body.insertAdjacentHTML("beforeend",`
        <section style="position:relative;height:350px;background:url('https://cdn.sample.test/decor-a.png') center / cover no-repeat">
        <div style="position:absolute;inset:0;background:linear-gradient(90deg,rgb(0,0,0),rgba(0,0,0,0))"></div>
        <a href="/read" style="position:relative;color:white">Read more</a></section>
        <div data-private style="height:110px;background-image:url('https://cdn.sample.test/private-a.png')"></div>`)
    }""")
    page.wait_for_timeout(1800)

    def latest_scene():
        return ask("seek", id=ask("list")["items"][0]["id"])["scene"]

    scene = latest_scene()
    bg = next(b for b in scene["blocks"] if b.get("css"))
    shade = next(s for s in scene["surfaces"] if s.get("gradient"))
    title = next(b for b in scene["blocks"] if b.get("url", "").endswith("/read"))
    assert (
        bg["img"]
        and bg["sizing"] == "cover"
        and bg["layer"] < shade["layer"] < title["layer"]
    )
    assert "cdn.sample.test" not in str(scene)
    assert not any("private-a" in u for u, h in fetches)
    assert sum("decor-a" in u for u, h in fetches) == 1
    page.evaluate("document.querySelector('a').innerText='Read again'")
    page.wait_for_timeout(850)
    assert sum("decor-a" in u for u, h in fetches) == 1
    assert any(b.get("css") for b in latest_scene()["blocks"])
    print("PASS CSS background, gradient, foreground, privacy and cache reuse")
    page.evaluate("document.querySelector('section').remove()")
    assert ask("save", changes={"external": False})["ok"]
    page.wait_for_timeout(950)
    assert blocks() == {"allowed": False, "blocked": False}
    page.close()
    assert ask("clear")["ok"]
    print("PASS opt-in, anonymous request, CORS deny, token URL skipped, off again")


def check_selected(ctx, view, srv):
    root = f"http://127.0.0.1:{srv.server_port}/"

    def ask(op, **args):
        return view.evaluate("m=>chrome.runtime.sendMessage(m)", dict(op=op, **args))

    def labels():
        return {
            block["label"]
            for item in ask("list")["items"]
            for block in ask("seek", id=item["id"])["scene"]["blocks"]
        }

    chosen = ctx.new_page()
    chosen.goto(root + "?t=chosen")
    other = ctx.new_page()
    other.goto(root + "?t=other")
    active = ctx.new_page()
    active.goto(root + "?t=active")
    chosen_id = view.evaluate(
        "async()=> (await chrome.tabs.query({})).find(t=>t.url?.endsWith('?t=chosen')).id"
    )
    assert ask("save", changes={"capture": "selected"})["ok"]
    assert ask("pick", tabId=chosen_id)["picked"]
    active.wait_for_timeout(750)
    assert ask("clear")["ok"]
    active.wait_for_timeout(300)
    for i, tab in enumerate([chosen, other, active]):
        tab.evaluate("i=>document.querySelector('h1').textContent='TAB_RC_'+i", i)
    active.wait_for_timeout(1200)
    found = labels()
    assert "TAB_RC_0" in found and "TAB_RC_1" not in found and "TAB_RC_2" in found, (
        found
    )
    assert not ask("pick", tabId=chosen_id)["picked"]
    other.bring_to_front()
    other.wait_for_timeout(1000)
    assert "TAB_RC_1" in labels()
    assert ask("save", changes={"capture": "active"})["ok"]
    for tab in [active, other, chosen]:
        tab.close()
    assert ask("clear")["ok"]
    print("PASS selected tab, dormant tab and reactivation")


def test(dest):
    ext = dest / "ext"
    package = os.getenv("RC_PACKAGE")
    shutil.copytree(
        Path(package) / "chromium" if package else ROOT / "dist/chromium", ext
    )
    manifest = json.loads((ext / "manifest.json").read_text())
    if not os.getenv("RC_NO_ACCESS"):
        manifest["host_permissions"] = [
            "http://127.0.0.1/*",
            "https://www.sample.test/*",
        ]
    (ext / "manifest.json").write_text(json.dumps(manifest))
    bg = ext / "background.js"
    bg.write_text(
        bg.read_text(encoding="utf-8").replace("app.retroclick.local", HOST),
        encoding="utf-8",
    )
    if os.getenv("RC_LAB"):
        with bg.open("a", encoding="utf8") as out:
            out.write(
                "\nglobalThis.traffic={gate:0,put:0};chrome.runtime.onMessage.addListener(m=>{if(m.op in traffic)traffic[m.op]++})"
            )
    host = dest / "native.json"
    host.write_text(
        json.dumps(
            dict(
                name=HOST,
                description="RetroClick test",
                path=str(
                    Path(package).resolve() / "retroclick.exe" if package else exe
                ),
                type="stdio",
                allowed_origins=["chrome-extension://" + EXT + "/"],
            )
        )
    )
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG) as k:
        winreg.SetValueEx(k, None, 0, winreg.REG_SZ, str(host))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Feed)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        opts = {"executable_path": BRAVE} if BRAVE else {"channel": "chromium"}
        ctx = p.chromium.launch_persistent_context(
            dest / "browser",
            headless=not bool(os.getenv("RC_DESKTOP")),
            **opts,
            args=[
                f"--disable-extensions-except={ext}",
                f"--load-extension={ext}",
                "--no-first-run",
                "--disable-background-networking",
            ],
            env={**os.environ, "RETROCLICK_HOME": str(dest / "runtime")},
            timeout=20000,
        )
        try:
            ctx.set_default_timeout(8000)
            ctx.set_default_navigation_timeout(25000)
            worker = (
                ctx.service_workers[0]
                if ctx.service_workers
                else ctx.wait_for_event("serviceworker")
            )
            print("Worker", worker.url)
            assert EXT in worker.url
            page = ctx.pages[0]
            # Exercise the language selector, independently of the runner's locale.
            settings = ctx.new_page()
            settings.goto("chrome-extension://" + EXT + "/popup.html")
            settings.locator("#pause:enabled").wait_for()
            settings.locator("#settings").click()
            settings.locator("#language").select_option("pt")
            settings.locator("#save").click()
            settings.get_by_text("Pausar", exact=True).wait_for()
            settings.close()
            page.bring_to_front()
            ctx.on("console", lambda msg: print("console:", msg.type, msg.text[:140]))
            print(
                "Registration",
                worker.evaluate("chrome.scripting.getRegisteredContentScripts()"),
            )
            errors = []
            for pg in [page]:
                pg.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("http://127.0.0.1:" + str(srv.server_port) + "/")
            page.wait_for_timeout(2200)
            print(
                "After navigation",
                worker.evaluate("chrome.scripting.getRegisteredContentScripts()"),
            )
            if os.getenv("RC_DEMO"):
                page.goto(f"http://127.0.0.1:{srv.server_port}/jornal.html")
                page.wait_for_timeout(1400)
                page.get_by_text("Trocar edição").click()
                page.wait_for_timeout(1200)
                assert page.locator('a[href="/rocket"]').count() == 0
                page.keyboard.down("Alt")
                page.mouse.wheel(0, -100)
                page.wait_for_timeout(500)
                assert (
                    page.evaluate("document.documentElement.lastElementChild.tagName")
                    == "DIV"
                )
                with ctx.expect_page() as recovered:
                    page.mouse.click(220, 285)
                page.keyboard.up("Alt")
                recovered.value.get_by_text(
                    "Você recuperou o foguete.", exact=True
                ).wait_for()
                print(
                    "PASS demo edition change, rewind, overlay click opens original rocket"
                )
                panel = ctx.new_page()
                panel.goto("chrome-extension://" + EXT + "/popup.html")
                assert panel.evaluate(
                    "async()=> (await chrome.runtime.sendMessage({op:'clear'})).ok"
                )
                return
            if os.getenv("RC_LAB"):
                from lab import run

                run(ctx, page, worker, EXT, srv.server_port)
                return
            if os.getenv("RC_NO_ACCESS"):
                assert not worker.evaluate(
                    "chrome.scripting.getRegisteredContentScripts()"
                )
                panel = ctx.new_page()
                panel.goto("chrome-extension://" + EXT + "/popup.html")
                assert panel.evaluate(
                    "async()=> (await chrome.runtime.sendMessage({op:'list'})).items.length===0"
                )
                print("PASS no scripts and no history before access")
                return
            page.get_by_text("Atualizar feed").click()
            page.wait_for_timeout(1300)
            page.keyboard.down("Alt")
            page.mouse.wheel(0, -100)
            page.wait_for_timeout(600)
            overlay = (
                page.evaluate("document.documentElement.lastElementChild.tagName")
                == "DIV"
            )
            print("Overlay", overlay, errors)
            page.keyboard.up("Alt")
            view = ctx.new_page()
            page.close()
            view.on("pageerror", lambda e: errors.append(str(e)))
            view.goto("chrome-extension://" + EXT + "/popup.html")
            view.wait_for_timeout(1000)
            print("Popup", view.locator("body").inner_text()[:320], errors)
            assert overlay
            if os.getenv("RC_DESKTOP"):
                view.evaluate(
                    "document.title='RetroClick Test '+location.host.slice(0,8)"
                )
                print("Desktop review ready")
                view.wait_for_timeout(140000)
                return
            view.locator("#older").click()
            view.wait_for_timeout(300)
            view.locator("#preview button").first.wait_for()
            assert "A viagem" in view.locator("#preview").inner_text()
            assert view.locator("#preview img").count() >= 1
            assert "Aba fechada" in view.locator("#source").inner_text()
            all_data = view.evaluate(
                """async()=>{const r=await chrome.runtime.sendMessage({op:'list'});return Promise.all(r.items.map(x=>chrome.runtime.sendMessage({op:'seek',id:x.id})))}"""
            )
            assert "PRIVATE_RC" not in str(all_data) and "HIDDEN_RC" not in str(
                all_data
            )
            output = os.environ.get("RETROCLICK_SCREENSHOT")
            if output:
                view.locator("body").screenshot(path=output)
            view.locator("#query").fill("mares")
            view.get_by_text("Marés do Atlântico", exact=True).wait_for()
            assert view.locator("#count").inner_text() == "1 / 1"
            view.locator("#query").fill("impossivel_xyz")
            view.get_by_text("Nenhum registro encontrado.", exact=False).wait_for()
            assert view.locator("#older").is_disabled()
            view.locator("#query").fill("viagem")
            view.get_by_text("A viagem de oito minutos", exact=True).wait_for()
            view.locator("#links").click()
            assert view.locator(".result").count() == 2
            assert (
                view.locator(".result").first.get_attribute("title").endswith("/rocket")
            )
            if output:
                view.locator("body").screenshot(
                    path=Path(output).with_name(Path(output).stem + "-links.png")
                )
            print("PASS search, accent folding, no results, grouped links")
            with ctx.expect_page() as info:
                view.locator(".result").first.click()
            opened = info.value
            opened.wait_for_url("**/rocket/")
            opened.get_by_text("Você recuperou o foguete.", exact=True).wait_for()
            print(
                "PASS Alt + wheel, visual thumbnail, privacy markers, closed tab, recovered URL"
            )
            view.bring_to_front()
            view.locator("#missing").click()
            view.get_by_role("button", name="Ver prévia", exact=False).click()
            view.locator("#openResult:enabled").wait_for()
            assert view.locator("#openResult").inner_text().startswith("Abrir link")
            assert view.locator("#contextDestination").inner_text().endswith("/rocket")
            if output:
                view.locator("body").screenshot(
                    path=Path(output).with_name(Path(output).stem + "-context.png")
                )
            view.locator("#returnResults").click()
            view.locator(".inspect:focus").wait_for()
            view.locator("#timelineView").click()
            view.locator("#query").fill("")
            view.locator("#links").click()
            view.locator("#settings").click()
            if output:
                view.locator("body").screenshot(
                    path=Path(output).with_name(Path(output).stem + "-settings.png")
                )
            view.locator("#settings").click()
            view.locator("#clear").click()
            view.get_by_text("Histórico deste perfil apagado.").wait_for()
            assert not view.evaluate(
                "async()=> (await chrome.runtime.sendMessage({op:'list'})).items.length"
            )
            print("PASS clear")
            if os.getenv("RC_PRIVACY"):
                check_edges(ctx, view, srv)
                check_privacy(ctx, view, srv)
                check_selected(ctx, view, srv)
                check_external(ctx, view)
            if os.environ.get("RETROCLICK_STRESS") == "1":
                view.bring_to_front()
                awaitable = """async()=>{const res=await chrome.runtime.sendMessage({op:'list'});return res.items.length}"""
                page = ctx.new_page()
                page.goto("http://127.0.0.1:" + str(srv.server_port) + "/")
                page.wait_for_timeout(1200)
                for n in range(100):
                    page.evaluate(
                        """n=>{
                      const card=document.querySelector('#card')
                      card.href='/rocket?test='+n
                      card.lastElementChild.textContent='Foguete '+n
                    }""",
                        n,
                    )
                    page.wait_for_timeout(750)
                    if n % 20 == 19:
                        print(
                            "Feed", n + 1, "of 100, snapshots", view.evaluate(awaitable)
                        )
                page.close()
                view.bring_to_front()
                view.reload()
                view.wait_for_timeout(700)
                summary = view.evaluate("""async()=>{
                    const r=await chrome.runtime.sendMessage({op:'list'})
                    const found=new Set(), times=[]
                    let wrong=0
                    for(const item of r.items){
                       const t=performance.now()
                       const result=await chrome.runtime.sendMessage({op:'seek',id:item.id})
                       if(!result.scene)continue
                       const blocks=result.scene.blocks
                       const text=blocks.find(b=>/^Foguete [0-9]+$/.test(b.label))
                       if(!text)continue
                       const n=Number(text.label.split(' ')[1])
                       const image=blocks.find(b=>b.img&&b.label==='Foguete')
                       if(!image || text.url!==image.url || !text.url.endsWith('/rocket?test='+n))wrong++
                       else found.add(n)
                       times.push(performance.now()-t)
                    }
                    times.sort((a,b)=>a-b)
                    return {unique:found.size,wrong,bytes:r.used,p95_seek_ms:times[Math.ceil(times.length*0.95)-1]}
                }""")
                print("STRESS", summary)
                view.locator("#clear").click()
                assert summary["wrong"] == 0 and summary["unique"] == 100
            assert not errors, errors
        except Exception:
            import traceback

            traceback.print_exc()
            raise
        finally:
            print("Closing isolated browser")
            ctx.close()
            srv.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(
        dir=ROOT / "tests", ignore_cleanup_errors=True
    ) as tmp:
        try:
            test(Path(tmp).resolve())
        finally:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG)
            except FileNotFoundError:
                pass
            time.sleep(3.4)
