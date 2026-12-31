"""Exercise the real packaged demo, without granting access to any web origin."""

import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

from native import exe
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
EXT = "lgchdcpcjlffojcfehlnnpmblnpcdnng"
BASE = "chrome-extension://" + EXT + "/"
HOST = "app.retroclick.test_" + uuid.uuid4().hex
REG = "Software\\Google\\Chrome\\NativeMessagingHosts\\" + HOST


def prepare(root, host_path, native_path):
    desc = json.dumps(
        dict(
            name=HOST,
            description="RetroClick isolated test",
            path=str(native_path),
            type="stdio",
            allowed_origins=[BASE],
        )
    )
    if os.name == "nt":
        import winreg

        host_path.write_text(desc)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG) as key:
            winreg.SetValueEx(key, None, 0, winreg.REG_SZ, str(host_path))
        return {}
    home = root / "home"
    config = home / ".config"
    directories = [
        config / vendor
        for vendor in ("google-chrome", "google-chrome-for-testing", "chromium")
    ]
    if sys.platform == "darwin":
        directories = [
            home / "Library/Application Support" / vendor
            for vendor in ("Google/Chrome", "Google/Chrome for Testing", "Chromium")
        ]
    directories.append(root / "profile")
    for folder in directories:
        target = folder / "NativeMessagingHosts" / (HOST + ".json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(desc)
    return {"HOME": str(home), "XDG_CONFIG_HOME": str(config)}


def test(root):
    package = os.environ.get("RC_PACKAGE")
    src = Path(package).resolve() if package else ROOT / "dist"
    app = (
        src / ("retroclick.exe" if os.name == "nt" else "retroclick")
        if package
        else exe
    )
    assert app.is_file(), app
    ext = root / "extension"
    shutil.copytree(src / "chromium", ext)
    manifest = json.loads((ext / "manifest.json").read_text())
    assert not manifest.get("host_permissions")
    bg = ext / "background.js"
    bg.write_text(
        bg.read_text(encoding="utf8").replace("app.retroclick.local", HOST),
        encoding="utf8",
    )
    paths = prepare(root, root / "native.json", app)
    extra = os.environ.get("RETROCLICK_BRAVE")
    options = {"executable_path": extra} if extra else {"channel": "chromium"}
    output = os.environ.get("RC_PRACTICE_SHOTS")

    def snap(page, name):
        if output:
            Path(output).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=Path(output) / (name + ".png"))

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            root / "profile",
            **options,
            headless=True,
            viewport={"width": 1120, "height": 760},
            env={**os.environ, **paths, "RETROCLICK_HOME": str(root / "runtime")},
            args=[
                f"--disable-extensions-except={ext}",
                f"--load-extension={ext}",
                "--no-first-run",
                "--disable-background-networking",
            ],
        )
        ctx.set_default_timeout(10000)
        errors = []
        outgoing = []
        ctx.on("weberror", lambda error: errors.append(str(error.error)))
        ctx.on(
            "request",
            lambda req: (
                outgoing.append(req.url)
                if req.url.startswith(("http:", "https:"))
                else None
            ),
        )
        try:
            sw = (
                ctx.service_workers[0]
                if ctx.service_workers
                else ctx.wait_for_event("serviceworker")
            )
            assert EXT in sw.url
            panel = ctx.pages[0]
            panel.goto(BASE + "popup.html")

            def ask(op, **kwargs):
                return panel.evaluate(
                    "m=>chrome.runtime.sendMessage(m)", dict(op=op, **kwargs)
                )

            assert ask("status")["connected"]
            assert ask("save", changes={"mode": "strict", "language": "en"})["ok"]
            panel.reload()
            panel.locator("#pause:enabled").wait_for()
            panel.locator(".empty .primary").wait_for()
            if output:
                panel.locator("body").screenshot(path=Path(output) / "empty.png")
            with ctx.expect_page() as opened:
                panel.locator("#try").click()
            demo = opened.value
            demo.wait_for_url(BASE + "try.html")
            demo.bring_to_front()
            demo.locator("#refreshFeed:enabled").wait_for()
            demo.wait_for_timeout(400)
            snap(demo, "first")
            assert ask("missing")["items"] == []
            demo.locator("#refreshFeed").click()
            demo.locator("#rewind").wait_for()
            demo.wait_for_timeout(400)
            demo.mouse.move(48, 36)
            snap(demo, "changed")
            links = ask("missing")["items"]
            assert len(links) == 1 and links[0]["url"].endswith("/aurora"), links
            assert not ask("open", id=links[0]["id"], url="https://example.org/").get(
                "ok"
            )
            assert ask("missing", query="northern")["items"] == links
            assert ask("missing", query="saturn")["items"] == []
            assert (
                not demo.locator("#feature").get_attribute("href").endswith("#aurora")
            )
            # Force an additional capture of the same edition after layout changes.
            before = ask("list")["items"][0]["id"]
            demo.evaluate("document.querySelector('#headline').textContent += ' • updated'")
            panel.wait_for_function(
                "async id => (await chrome.runtime.sendMessage({op:'list'})).items[0].id !== id",
                arg=before,
            )
            demo.keyboard.down("Alt")
            demo.mouse.wheel(0, -110)
            demo.wait_for_function(
                "document.documentElement.lastElementChild.tagName==='DIV'"
            )
            demo.wait_for_timeout(350)
            snap(demo, "rewind")
            with ctx.expect_page() as link:
                demo.mouse.click(280, 340)
            demo.keyboard.up("Alt")
            found = link.value
            found.wait_for_url(BASE + "found.html?rewound#aurora")
            found.get_by_text("✓ Link recovered", exact=True).wait_for()
            found.wait_for_timeout(250)
            snap(found, "found")
            panel.bring_to_front()
            panel.locator("#refresh").click()
            panel.locator("#preview img").first.wait_for()
            panel.locator("#missing").click()
            panel.locator(".result").get_by_text(
                "A night under the northern lights", exact=True
            ).wait_for()
            if output:
                panel.locator("body").screenshot(path=Path(output) / "missing.png")
            query = panel.locator("#query")
            query.fill("northern")
            panel.locator(".result").wait_for()
            query.press("ArrowDown")
            assert panel.locator(".result:focus").count() == 1
            panel.keyboard.press("Tab")
            assert panel.locator(".inspect:focus").count() == 1
            panel.keyboard.press("Enter")
            panel.locator("#openResult:enabled").wait_for()
            assert panel.locator("#preview button").count() == 0
            assert panel.locator("#preview img").count() >= 1
            assert "northern lights" in panel.locator("#contextTitle").inner_text()
            assert panel.locator("#contextDestination").inner_text() == "Practice feed"
            if output:
                panel.locator("body").screenshot(path=Path(output) / "context.png")
            panel.keyboard.press("Escape")
            panel.locator(".inspect:focus").wait_for()
            assert query.input_value() == "northern"
            with ctx.expect_page() as new:
                panel.locator(".result").first.click()
            new.value.wait_for_url(BASE + "found.html?rewound#aurora")
            demo.close()
            panel.bring_to_front()
            panel.wait_for_function(
                "async()=> (await chrome.runtime.sendMessage({op:'missing'})).items.some(x=>x.closed)"
            )
            all_links = ask("missing")["items"]
            assert len(all_links) == 3 and all(x["closed"] for x in all_links), (
                all_links
            )
            panel.locator("#refresh").click()
            panel.locator(".result").get_by_text("Closed tab", exact=False).wait_for()
            panel.locator(".inspect").click()
            panel.locator("#openResult:enabled").wait_for()
            with ctx.expect_page() as recovered:
                panel.locator("#openResult").click()
            recovered.value.wait_for_url(BASE + "found.html?rewound#aurora")
            panel.bring_to_front()
            assert ask("clear")["ok"] and not ask("missing")["items"]
            panel.locator("#contextBar").wait_for(state="hidden")
            assert not panel.locator("#contextTitle").text_content()
            assert not panel.locator("#contextDestination").get_attribute("title")
            assert not panel.locator("#preview img").count()
            assert panel.locator("#openResult").is_disabled()
            assert not sw.evaluate("chrome.scripting.getRegisteredContentScripts()")
            assert not (sw.evaluate("chrome.permissions.getAll()").get("origins") or [])
            assert not outgoing, outgoing
            assert not errors, errors
            print(
                "PASS packaged demo, real native history, off-screen search, rewind, click, close, no web permissions or requests",
                flush=True,
            )
        except Exception:
            print("Errors", errors, flush=True)
            for page in ctx.pages:
                print(page.url, page.locator("body").inner_text(timeout=2000)[:280])
                if output:
                    snap(page, "issue" + str(ctx.pages.index(page)))
            raise
        finally:
            ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(
        prefix="rc-",
        dir=ROOT / "tests" if os.name == "nt" else "/tmp",
        ignore_cleanup_errors=True,
    ) as tmp:
        try:
            test(Path(tmp).resolve())
        finally:
            if os.name == "nt":
                import winreg

                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG)
                except FileNotFoundError:
                    pass
            time.sleep(3.5)
