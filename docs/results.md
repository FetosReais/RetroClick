# RetroClick 0.5.1 beta checks

## Search and capture regressions

The Windows Chromium fixture checks an emoji split at the old 360-unit boundary, malformed text and queries, and a subsequent capture using the same panel. It verifies that a private dialog leaves visibility unchanged and an empty feed moves the previous links to Off screen without recording a blank preview.

On Windows x64, `python tests/dense.py` inserted 1,000 synthetic scenes with over 16 KiB of text each. For a query found only in a URL parameter, the median of five timeline lookups was 0.09 ms after adding a substring filter, compared with 562 ms for an intermediate build that decompressed all candidate frames. Both correctly returned zero matches. This deliberately repetitive input favors the filter. Short terms and varied text can require more decompression. These are local messaging times, excluding rendering.

## Earlier public pages on Windows x64

These measurements precede the Off screen preview and long-page search fix. The new checks below use the bundled demo and fixtures.

Each run opened the [same list of 20 URLs](../tests/real.py) in a fresh profile, enabled optional image recovery and sampled three scroll positions. No signed-in content was used. Each recorded tab was queried once per position, for 57 timed requests per run.

| Build and browser | Visible link matches | Exact thumbnails | Median lookup | 95th percentile | Tabs with links after close | Destinations loaded |
|---|---:|---:|---:|---:|---:|---:|
| 0.4 Chromium reference | 904/976 | 101/138 | 12.17 ms | 32.72 ms | 19/20 | 4/4 |
| 0.5 Chromium first run | 866/937 | 79/125 | 16.45 ms | 48.88 ms | 19/20 | 4/4 |
| 0.5 Chromium ZIP | 862/936 | 88/122 | 11.53 ms | 39.61 ms | 19/20 | 4/4 |
| 0.5 Brave ZIP | 865/934 | 69/125 | 13.41 ms | 67.15 ms | 19/20 | 2/4 |
| 0.5 Brave ZIP repeat | 866/934 | 68/125 | 11.78 ms | 53.39 ms | 19/20 | 4/4 |

The Verge had a visible dialog and no recorded scene. The first Brave run timed out on the Wikipedia check and failed the combined page check on Godot. The repeat checked the same four destinations individually for matching URL, HTTP 200 and page text. All four passed. The original Godot failure remains unexplained. Clearing the history left an empty list in every run.

The counts aggregate observations across scroll positions. A link counts when the sampled visible URL appears in the latest recorded scene. Thumbnail matching requires the same position and JPEG bytes. It excludes CSS backgrounds from the comparison. A recovered image can look correct and still fail this strict check.

Lookup measures the round trip from the test page through the extension to the app and back, excluding painting. Changing pages, network and machine load limit comparisons. The higher 95th percentile warrants more profiling. These runs do not establish an overall speed or image-quality improvement.

## Native message timing

On Windows, `python tests/transport.py` alternated the legacy and direct encodings for the same stored scene with 100 links and a 360,000-byte synthetic payload. Across 50 measured requests per mode after warmup, median retrieval time went from 3.664 ms to 2.163 ms. Both decodings were checked against the full input. This isolates native messaging and Python decoding. It does not measure a real browser or include rendering.

## Reproducible checks

- Rust unit tests passed on Windows (17) and Linux under WSL (16). Windows includes an installation test.
- Chromium on both systems and Brave on Windows completed the bundled practice flow with no website permissions or observed HTTP requests. This includes a context preview, keyboard navigation, an Alt + wheel rewind, a real click, a closed tab, rejecting a mismatched destination and clearing history.
- Firefox 162 on Windows used a temporary add-on to check native messaging, the practice feed, the missing headline, context preview and opening the corresponding URL through the extension API.
- Windows Chromium fixtures covered a hidden menu, a visible dialog, a password field, tokenized URLs, pause and resume, clearing an open overlay, selected tabs, image request settings, CSS layering and cache reuse.
- Linux registration and removal ran under a temporary home. No macOS or store build has been verified.

See [Testing](testing.md) for commands, instrumentation and limitations. The public-page run is optional and excluded from CI.
