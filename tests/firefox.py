"""Optional Firefox smoke test on Windows using a temporary add-on and test host."""

import json
import os
import shutil
import tempfile
import time
import uuid
import winreg
from pathlib import Path

from native import exe
from selenium import webdriver
from selenium.webdriver.firefox.service import Service

ROOT = Path(__file__).resolve().parents[1]
ADDON = "retroclick@retroclick.local"
HOST = "app.retroclick.test_" + uuid.uuid4().hex
REG = "Software\\Mozilla\\NativeMessagingHosts\\" + HOST


def run(root):
    package = os.getenv("RC_PACKAGE")
    src = Path(package).resolve() if package else ROOT / "dist"
    app = src / "retroclick.exe" if package else exe
    ext = root / "ext"
    shutil.copytree(src / "firefox", ext)
    bg = ext / "background.js"
    bg.write_text(
        bg.read_text(encoding="utf8").replace("app.retroclick.local", HOST),
        encoding="utf8",
    )
    # Marionette forbids direct navigation to moz-extension: URLs.
    with bg.open("a", encoding="utf8") as f:
        f.write("\n;browser.tabs.create({url:browser.runtime.getURL('popup.html')});\n")
    path = root / "host.json"
    path.write_text(
        json.dumps(
            dict(
                name=HOST,
                path=str(app),
                type="stdio",
                description="RetroClick test",
                allowed_extensions=[ADDON],
            )
        )
    )
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG) as key:
        winreg.SetValueEx(key, None, 0, winreg.REG_SZ, str(path))
    opts = webdriver.FirefoxOptions()
    opts.add_argument("-headless")
    if os.getenv("RC_FIREFOX"):
        opts.binary_location = os.environ["RC_FIREFOX"]
    opts.set_preference("intl.locale.requested", "en-US")
    service = Service(
        executable_path=os.getenv("RC_DRIVER"),
        env={**os.environ, "RETROCLICK_HOME": str(root / "runtime")},
    )
    # WebDriver cannot inspect privileged extension documents. Drive the UI
    # from test-only scripts in the isolated build and report via URL fragments.
    for script, actions in {
        "popup.js": """
            await ready(()=>document.querySelector('#health[data-on=true]'),'offline')
            if(!(await browser.storage.local.get("testCaptured")).testCaptured){
                await browser.runtime.sendMessage({op:'save',changes:{mode:'strict',language:'en'}})
                document.querySelector('#try').click()
                return
            }
            await ready(async()=> (await browser.runtime.sendMessage({op:'missing'})).items?.length,'missing')
            document.querySelector('#missing').click()
            const row=await ready(()=>document.querySelector('.result'),'row')
            if(!row.innerText.includes("northern lights")) throw Error('label')
            document.querySelector('.inspect').click()
            await ready(()=>document.querySelector('#openResult:enabled'),'preview')
            if(!document.querySelector('#contextTitle').innerText.includes('northern lights')) throw Error('context')
            // Synthetic DOM clicks are intentionally ignored. Check the displayed
            // result and exercise the same destination validation over messaging.
            const {items}=await browser.runtime.sendMessage({op:'missing'})
            const hit=items.find(item=>item.url===row.title)
            if(!hit || !(await browser.runtime.sendMessage({op:'open',id:hit.id,url:hit.url})).ok)
                throw Error('open')
            """,
        "try.js": """
            if(location.pathname.endsWith('try.html')){
                const refresh=await ready(()=>document.querySelector('#refreshFeed:enabled'),'capture')
                refresh.click()
                await ready(()=>!document.querySelector('#rewind').hidden,'rewind')
                await browser.storage.local.set({testCaptured:true})
                await browser.tabs.create({url:browser.runtime.getURL('popup.html')})
            }else{
                await ready(()=>document.querySelector('#success').innerText.includes('Link recovered'),'replay')
                if(location.hash!=='#aurora') throw Error('destination')
                finish('pass')
            }
            """,
    }.items():
        with (ext / script).open("a", encoding="utf8") as f:
            f.write(
                """
;(async()=>{
    const finish=state=>location.hash='result-'+encodeURIComponent(state)
    const timer=setTimeout(()=>finish(document.querySelector('#hint')?.textContent||document.querySelector('#preview')?.textContent||'timeout'),5500)
    async function ready(predicate,label){
        for(let i=0;i<120;i++){
            const value=await predicate()
            if(value)return value
            await new Promise(resolve=>setTimeout(resolve,100))
        }
        throw Error(label)
    }
    try{ ACTIONS }catch(e){finish(e.message)}finally{clearTimeout(timer)}
})()
""".replace("ACTIONS", actions)
            )
    with webdriver.Firefox(service=service, options=opts) as driver:
        print("Firefox", driver.capabilities["browserVersion"])
        driver.install_web_extension(str(ext), permanent=False)
        end = time.monotonic() + 18
        while time.monotonic() < end:
            time.sleep(1)
            driver.switch_to.window(driver.window_handles[-1])
            result = driver.current_url
            if "#result-" in result:
                assert result.endswith("#result-pass"), result
                print("PASS Firefox native app, demo, off-screen link and recovery")
                return
        raise TimeoutError((result, len(driver.window_handles)))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(
        dir=ROOT / "tests", ignore_cleanup_errors=True
    ) as tmp:
        try:
            run(Path(tmp).resolve())
        finally:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG)
            except FileNotFoundError:
                pass
            time.sleep(3.5)
