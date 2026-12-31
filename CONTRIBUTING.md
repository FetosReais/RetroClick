# Contributing to RetroClick

Start with the [offline demo](README.md) in a fresh browser profile. For an end-to-end check run `python tests/practice.py` after the build and Playwright setup in [Testing](docs/testing.md).

## Good first experiments

- **A disappearing card.** Add a fictional fixture where a short section label and a headline point at the same destination. Verify that search finds the headline and opens the right card after a refresh.
- **A layout bug.** Reproduce one sticky header, background or clipping problem in a small HTML file with your own artwork. Check the replay and the clickable area at two zoom levels.
- **A browser port.** Verify a clean install, demo, site grant, revocation and removal on one untested browser. Report versions and the first failing step.
- **Accessibility.** Try the full recovery flow using only the keyboard or a screen reader. Include expected focus and actual focus.

## Pull requests

Keep one behavior change per PR. Explain what someone can now recover or which failure is prevented. Add a regression check for changes affecting URLs, permissions, expiry or profile isolation. Include a before and after measurement for performance changes using the same input.

Run `npm run build`, `cargo fmt --check`, `cargo clippy --locked --all-targets -- -D warnings`, `cargo test --locked` and the relevant integration tests. State which OS and browsers you used. Public website tests are optional.

Use only synthetic pages and original, redistributable assets. Keep histories, local paths, connection files, cookies, screenshots of real browsing and temporary profiles out of commits and reports. See [Security](SECURITY.md) for confidential issues. Contributions are under the MIT license.
