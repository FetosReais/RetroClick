# Testing RetroClick

Build the extension and release-mode native app as described in the [README](../README.md). Use Python 3.11 or newer in a virtual environment. Clear test environment variables between experiments.

## Offline checks

```sh
python tests/native.py
python tests/dense.py
python tests/packaging_test.py
python tests/transport.py
python -m pip install playwright
python -m playwright install chromium
python tests/practice.py
```

The practice check launches Chromium with an isolated profile and temporary native host. It verifies the demo, title selection, destination validation, the Alt gesture, closing a tab, clearing, zero website permissions and no HTTP(S) requests observed from the demo. Set `RC_PRACTICE_SHOTS` to a local directory for screenshots. The transport test alternates two encodings against the same native process using synthetic data. Neither benchmark includes time to paint the overlay.

## Windows browser checks

```powershell
python -m pip install playwright
python -m playwright install chromium
python tests/browser.py
$env:RETROCLICK_BRAVE = "$env:ProgramFiles\BraveSoftware\Brave-Browser\Application\brave.exe"
python tests/browser.py
```

The browser test generates a temporary test host name and registry entry, uses a fresh profile, grants localhost access in the test copy, checks the visual result and exercises the recovered URL. It removes the test registration on exit. The benchmark measures native transport and decoding using text-only records. Browser rendering and production page latency are separate measurements.

Set `RETROCLICK_STRESS=1` before running the browser test to exercise 100 successive replacements of a card and its link, one every 750 ms. The test selects the stored records, checks the association between image, title and URL, and reports the time to retrieve each scene, excluding painting. Leave `RETROCLICK_BRAVE` unset to use the Playwright Chromium build.

Use `RC_NO_ACCESS=1` for a separate run without preapproved hosts, or `RC_PRIVACY=1` to exercise the payment dialog, URL filtering, reload, pause, resume and clearing during review. Set `RC_PACKAGE` to the absolute path of an extracted Windows build to use the packaged assets and executable. Set `RC_DESKTOP=1` for a 140-second interactive inspection with temporary data.

For a separate Firefox smoke check on Windows, install Selenium 4.55 or newer in a virtual environment and run `python tests/firefox.py`. Set `RC_FIREFOX` and `RC_DRIVER` to local Firefox and geckodriver executables if needed. Selenium Manager may download missing binaries. A temporary extension copy opens its own toolbar page in a tab, verifies the missing headline after a refresh and requests the displayed destination via extension messaging. The Firefox check does not exercise a trusted physical click or public websites.

## Repeatable visual and multi-tab checks

Install Pillow with `python -m pip install pillow` next to Playwright. Set `RC_LAB` to an absolute output directory and run `python -u tests/browser.py` on Windows. Leave other flags unset for the default experiment. To compare a previous version with the same harness, set `RC_PACKAGE` to its extracted Windows ZIP. Clear these environment variables for regular tests.

The test saves the original page and the Alt + wheel replay (1024 × 720). It compares the first 640 rows, leaving out the time badge, and reports mean absolute channel error from 0 to 255. For 1, 5 and 20 tabs, it broadcasts four visible changes and three hidden mutations 1.05 seconds apart. It verifies image, label and destination associations per tab. It counts capture eligibility queries and submitted scenes, and records the native storage estimate. ScriptDuration is the sum of CDP script times across the pages, including the feed code. It is neither total CPU nor an independent measure of the extension. The repeated images and small local fixture favor reuse. Real sites, videos, fonts, third-party images and background throttling can produce different results.

## Opt-in public website test on Windows

Run `python -u tests/real.py path-to-new-report-directory` with the same Windows setup as tests/browser.py. This visits a fixed set of 20 public pages from the URL list in tests/real.py. It makes live requests, can load third-party content and may reopen a small number of public article links. Review that list first. The temporary profile grants the test extension access only to the listed hosts, does not use personal browser data, and records across allowed tabs. Results depend on network, locale, viewport, changing content, consent overlays and image origin restrictions. No prompts are answered. The report contains public URLs and aggregate statistics. Image bytes, labels and full histories are not written to that report. The temporary browser profile may cache site content during the run.

The same opt-in extends to simple HTTPS CSS backgrounds already listed by Resource Timing, including same-origin ones. Decorative photos under transparent overlays, CSS gradients, foreground and sticky elements use approximate paint layers. Complex masks, pseudo-elements, nested stacking contexts and videos can still differ. Wide background images can use a 720 px thumbnail in balanced mode. Hidden documents coalesce rapid changes (850 ms target). Short per-document reuse is bounded by 18 thumbnails, 280k encoded characters and eight seconds. Scene digests suppress repeated native submissions within the refresh interval. These buffers are outside the native history estimate.
The public test instruments the copied content script. The cumulative work counters track snapshot calls, encode attempts including tainted canvases, recovery fetch calls including cache hits, and put submissions. These are not network transfer or CPU measurements.

Settings includes an opt-in external image retry. The default is off. On authorized HTTPS pages only, eligible visible images that taint canvas may be requested again using the normal CORS policy, omitted credentials, no Referer, no redirects and a cache preference. The image provider can see the client IP, Origin and requested URL. Only JPEG, WebP, PNG and AVIF responses up to 4 MiB are accepted. A maximum of 18 candidates per snapshot share three workers and a 1.4 second fetch timeout per tab. Decoding can take longer. The existing per-scene thumbnail budget still applies. There are no new host permissions. The result may differ if the server changes an image.

For the optional public test install Pillow and set RC_EXTERNAL=1 to exercise this mode. With RC_SHOTS=1 the harness also saves local full viewport PNGs of public pages and replay, outside the normal product. These can include areas deliberately skipped by the extension. The harness exposes the bundled paint function in the isolated popup copy to compare full-size reconstruction at the first position. It uses RGB mean absolute error for pages with a stored scene and no displayed dialog. For unreadable images it attempts to re-encode the original browser image response at DOM natural dimensions, independently of the extension request. The external_errors array reports mean absolute channel errors between equal-sized external thumbnail pairs at matching coordinates, independently of exact JPEG byte matches. No replacement pages are selected on errors.

The harness samples visible anchors and loaded images at least 24 by 24 pixels, at three scroll positions. The latest stored scene for each tab is compared with the current DOM. A thumbnail counts only if the location and independently encoded JPEG match. The browser can display remote images that its canvas rules prevent the extension from reading. Background images in CSS are outside the image count. A dialog can block further captures even if an earlier scene exists. The dialog gate now ignores non-rendered ARIA dialog templates. Sensitive fields and open native modal dialogs still stop capture.
