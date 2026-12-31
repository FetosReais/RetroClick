<div align="center">
  <img src="extension/ui/mark.svg" width="76" height="76" alt="">
  <h1>RetroClick</h1>
  <p><strong>Open the link you saw but never clicked.</strong></p>
  <p>Hold <kbd>Alt</kbd> and scroll up to rewind a feed. Click the story where it used to be.</p>
  <p>
    <a href="https://github.com/FetosReais/RetroClick/actions/workflows/ci.yml"><img src="https://github.com/FetosReais/RetroClick/actions/workflows/ci.yml/badge.svg?branch=main" alt="Checks"></a>
    <a href="https://github.com/FetosReais/RetroClick/releases"><img src="https://img.shields.io/github/v/release/FetosReais/RetroClick?include_prereleases&label=beta&color=bda5ff" alt="Latest beta"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-83e2c0" alt="MIT license"></a>
  </p>
  <p><a href="https://github.com/FetosReais/RetroClick/releases/download/v0.5.2-beta.1/RetroClick-Windows-x64.zip"><strong>Download for Windows x64</strong></a> · <a href="#releases">Releases</a> · <a href="docs/pt-BR.md">Português</a> · <a href="PRIVACY.md">Privacy</a></p>
  <img src="docs/demo.gif" width="820" alt="A feed replaces the northern lights with a lighthouse. RetroClick brings back the earlier card and opens the aurora story.">
  <p><sub>Captured in the built-in practice feed. No website access required.</sub></p>
</div>

## Releases

**[0.5.2 beta · Release notes](https://github.com/FetosReais/RetroClick/releases/tag/v0.5.2-beta.1)** · [All releases](https://github.com/FetosReais/RetroClick/releases)

The first rewind in the demo now skips repeated captures of the same edition, even if fonts or images finish loading late.

| Get RetroClick | What's included |
|---|---|
| [Windows x64 ZIP](https://github.com/FetosReais/RetroClick/releases/download/v0.5.2-beta.1/RetroClick-Windows-x64.zip) | Rust app, Chromium and Firefox extensions, setup instructions |
| [Source ZIP](https://github.com/FetosReais/RetroClick/releases/download/v0.5.2-beta.1/RetroClick-source.zip) | Build scripts, tests and source for all platforms |
| [SHA-256 checksums](https://github.com/FetosReais/RetroClick/releases/download/v0.5.2-beta.1/SHA256SUMS) | Verify either ZIP before opening it |

> [!IMPORTANT]
> This beta is unsigned. Use a separate browser profile and avoid confidential pages. Both the desktop app and the extension are required.

## Try it on Windows

1. Extract `RetroClick-Windows-x64.zip` from the release assets or [build it](#build-from-source). Check the ZIP against `SHA256SUMS` before running it.
2. Open `retroclick.exe`. The Portuguese installer asks to copy the native host to your local app folder and register it for this Windows user. It leaves startup and website permissions unchanged. Alternatively, review and run `.\windows.ps1` from the extracted directory.
3. Open `brave://extensions` or `chrome://extensions`, enable **Developer mode**, choose **Load unpacked** and select the extracted `chromium` folder. Keep it in place.
4. Pin RetroClick and choose **Try demo**. Refresh the practice feed. Hold **Alt**, scroll up and click the aurora while holding Alt. You can also use **Rewind** in the demo.
5. Close the practice feed. Open **Off screen** in the toolbar and search for “northern lights” before the history expires.

**Offline?** Check that the app and extension are from the same build. Reload the extension and open its panel again. For removal, clear history, close the test browser, exit the Windows tray app, remove the extension and run `.\windows.ps1 -Uninstall` in the extracted folder.

## Find a lost link

| What happened | What to do |
|---|---|
| The feed refreshed | Hold **Alt**, scroll up, then click the old card while holding Alt. |
| You closed the tab | Choose **Off screen** in the toolbar and search for a word from the headline. |
| Two results look alike | Choose **Preview** to highlight the link in its original layout. Press **Esc** to return to your search. |
| You remember the page but not the title | Search the **Timeline** by site, then use the arrow keys to step through recent moments. |

## What stays on your device

On a public page, choose **Enable on this site**. Only content captured after permission is granted can be recovered. The toolbar can search across tabs in the same profile. The in-page overlay stays on the current tab and origin.

The Rust app keeps up to **two minutes** of history in RAM by default. The default **128 MiB** budget covers stored history. Memory pressure can shorten the window. Settings and local pairing files persist. External image recovery is off by default and can send extra HTTPS requests to image servers when enabled. [Read the privacy notes](PRIVACY.md).

<details>
<summary>Capture modes and limits</summary>

Capture the active tab, include selected tabs, or include all authorized tabs. Exclude individual sites in Settings. Off screen shows up to 80 missing links, including links that scrolled out of view. The app verifies a destination against its saved scene before opening it.

The replay approximates a page. It cannot restore an account state, undo actions, play saved scripts or guarantee that an old URL still works. Dialogs, nested frames, video, hidden tabs, complex CSS and cross-origin images can cause gaps. Review a destination before opening it.

</details>

## Build from source

Use stable Rust, Node.js 24 with npm and Python 3.11+ for tests and packaging.

```sh
npm ci --ignore-scripts
npm run build
cargo build --release --locked
cargo test --locked
python tests/native.py
```

On Windows x64, run `python packaging/pack.py` from a clean commit or an extracted source ZIP. It rebuilds both components in a new temporary directory using npm and Rust MSVC, then writes the two ZIPs and checksums to `dist/`. Staged or unstaged tracked edits block release packaging. Untracked files are excluded from Git builds. On Linux and macOS, inspect `python3 packaging/unix.py --check` before running it without flags to install the native host for your user. Use `--remove` to unregister it. Browser packaging and sandboxing can affect native messaging.

The extension builds are in `dist/chromium` and `dist/firefox`. For Firefox development, use **This Firefox → Load Temporary Add-on** in `about:debugging` and choose the Firefox manifest. Temporary add-ons disappear on restart.

## Project status

Windows is the primary target. The offline demo has run in Chromium on Windows and Linux under WSL. On Windows the demo also passed on Brave and in a temporary Firefox add-on. The Firefox check opens the destination via extension messaging. Public-page tests cover Chromium and Brave. The macOS job checks the native build and tests. Browser use on macOS, store builds, Zen, Edge and Opera still need validation. [Test results](docs/results.md) · [See the test procedure](docs/testing.md) before comparing results.

The extension lives in [extension](extension). The Rust [history engine](src/history.rs) handles compression, indexing, thumbnail reuse and expiry. [Native messaging](src/main.rs) connects browser profiles to the local process.

[MIT licensed](LICENSE). To help, start with a [small reproducible case](CONTRIBUTING.md). Please keep personal browsing data out of reports.
