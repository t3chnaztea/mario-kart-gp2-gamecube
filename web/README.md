# Browser patcher

The browser reads your supported USA dump, builds a separate image and checks
its SHA-256 against the accepted hardware-test candidate. No game data is
bundled. A worker handles patching. SHA-256 reads 4 MiB chunks so the browser
doesn't need a single buffer for the complete image.

## Stage locally

You'll need the accepted compiler output in `build/shim/`, its matching image
manifest in `dist/` and the local M4 acceptance record. Staging refuses stale
shim sources, changed compiled bytes or a different patch table.

```sh
python3 tools/build-web-patcher.py
python3 -m http.server 8765 --bind 127.0.0.1 --directory build/web-patcher
```

Open `http://127.0.0.1:8765`. Stop the server when you're done.

The generated site stays in ignored `build/web-patcher/`. Its recipe contains
the project's own compiled shim and loader, numeric patch rows, input/output
hashes and source hashes. It contains no executable bytes extracted from the
game. The selected dump supplies the original executable and all game assets.

## Checks

Node 22+ runs the synthetic tests. `--integration` also reads the local USA ISO
and checks the complete output against the accepted image hash.

```sh
node tests/test_web_patcher.mjs
node tests/test_web_patcher.mjs --integration
```

Bad-input errors come from the shared catalog in `patcher-errors.js` (a vendored
copy; don't edit it here). `diagnose.mjs` configures it from `recipe.json` and
adds this repo's rules. These run every error case through the page's real path:

```sh
node web/patcher-errors.test.js
node tests/test_web_errors.mjs
```

Before publishing a staged site, review its exact player-facing text. Only the project-built shim and loader may be bundled. No game data, GitHub
Actions or automatic deployment scripts.
