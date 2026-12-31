# RetroClick

**Open the link you saw but never clicked.**

A feed refreshes just as you reach for a story. Hold **Alt**, scroll up, and click the story where it used to be. Already closed the tab? Search **Off screen** from the toolbar.

![The practice feed replaces the aurora with a lighthouse. RetroClick brings back the earlier card and opens the aurora story.](docs/demo.gif)

*Actual captures from the built-in demo. Try it without granting access to any website.*

[Português](packaging/LEIA-ME.txt) · [Privacy](PRIVACY.md) · [Test results](docs/results.md) · [Testing](docs/testing.md) · [Contributing](CONTRIBUTING.md)

## Try it on Windows

**0.5.1 beta** · Requires both the Rust app and the extension. The app and development extensions are unsigned. Use a separate browser profile with non-sensitive data.

1. Extract `RetroClick-Windows-x64.zip` from the release assets or [build it](#build-from-source). Check the ZIP against `SHA256SUMS` before running it.
2. Open `retroclick.exe`. The Portuguese installer asks to copy the native host to your local app folder and register it for this Windows user. It leaves startup and website permissions unchanged. Alternatively, review and run `.\windows.ps1` from the extracted directory.
3. Open `brave://extensions` or `chrome://extensions`, enable **Developer mode**, choose **Load unpacked** and select the extracted `chromium` folder. Keep it in place.
4. Pin RetroClick and choose **Try demo**. Refresh the practice feed. Hold **Alt**, scroll up and click the aurora while holding Alt. You can also use **Rewind** in the demo.
5. Close the practice feed. Open **Off screen** in the toolbar and search for “northern lights” before the history expires.

**Offline?** Check that the app and extension are from the same build. Reload the extension and open its panel again. For removal, clear history, close the test browser, exit the Windows tray app, remove the extension and run `.\windows.ps1 -Uninstall` in the extracted folder.

## How it works

Choose **Enable on this site** on a public page. Reload if necessary. RetroClick starts collecting eligible visible links after permission is granted. It cannot recover anything from before capture started.

- **Timeline** reconstructs recent layouts using text, selected styles and small images. The in-page overlay stays within the current tab and origin. The toolbar can search across tabs in this profile.
- **Off screen** lists up to 80 destinations absent from each tab’s latest preview, including links scrolled out of view. An empty feed also moves the previous links here. Closed tabs keep their links until expiry. Search can find earlier headlines for the same missing link. Choose **Preview** to see the link highlighted in its original layout without visiting the destination. Press **Esc** to return to the same search, or **Open link** to visit it. The app verifies the destination against the stored scene before opening a new tab.
- **Settings** defaults to active tabs, 120 seconds, a 128 MiB history budget and adaptive compression. You can include selected tabs or all authorized tabs, exclude sites and choose a different app lifetime. The time window can shrink under load. The budget excludes browser and process overhead.
- **Privacy** matters here. The Rust app keeps history in memory. Settings and local pairing files persist. Optional external image recovery can send extra HTTPS requests to image servers. It starts off. Read the [privacy notes](PRIVACY.md) before granting broad access. Avoid sensitive pages even with filters enabled.

The replay approximates a page. It cannot restore an account state, undo actions, play saved scripts or guarantee that an old URL still works. Dialogs, nested frames, video, hidden tabs, complex CSS and cross-origin images can cause gaps. Review a destination before opening it.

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

Windows is the primary target. The offline demo has run in Chromium on Windows and Linux under WSL. On Windows the demo also passed on Brave and in a temporary Firefox add-on. The Firefox check opens the destination via extension messaging. Public-page tests cover Chromium and Brave. Browser-store builds, macOS, Zen, Edge and Opera still need validation. [See the test procedure](docs/testing.md) before comparing results.

The extension lives in [extension](extension). The Rust [history engine](src/history.rs) handles compression, indexing, thumbnail reuse and expiry. [Native messaging](src/main.rs) connects browser profiles to the local process.

[MIT licensed](LICENSE). To help, start with a [small reproducible case](CONTRIBUTING.md). Please keep personal browsing data out of reports.
