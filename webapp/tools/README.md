# Vendoring tools (build-time only)

These scripts regenerate the two checked-in static assets that the running
app depends on. **The Windows workstation running HEDI Web never needs
Node/npm** — these are one-off build steps run wherever Node is available,
with the output committed to the repo.

## `material-web-entry.js` → `app/static/vendor/material-web.bundle.js`

Bundles the specific `@material/web` (Material 3 web components) custom
elements HEDI Web uses into one self-contained ES module — no import map or
bundler needed at runtime.

```bash
npm install @material/web@2.4.1 esbuild@0.28.1
npx esbuild material-web-entry.js --bundle --format=esm --minify \
  --outfile=../app/static/vendor/material-web.bundle.js
```

To use a different/newer component, add its import to `material-web-entry.js`
and re-run the command above.

## `gen_theme.mjs` → `app/static/css/m3-theme.css`

Generates the M3 color-role tokens (`--md-sys-color-*`, light + dark) from
the mbits brand seed colors using Google's `@material/material-color-utilities`
(the same tonal-palette algorithm behind Material Theme Builder). Primary is
seeded from mbits' gold/amber CTA color, secondary from its teal accent
(both sampled from the live mbits.info site's computed styles — no brand
guide exists in this repo).

```bash
npm install @material/material-color-utilities@0.4.0 esbuild@0.28.1
npx esbuild gen_theme.mjs --bundle --platform=node --format=esm \
  --outfile=gen_theme.bundle.mjs
node gen_theme.bundle.mjs   # writes m3-theme.css in the cwd; move it into app/static/css/
```

(The esbuild bundling step works around `@material/material-color-utilities`
shipping some internal imports without a `.js` extension, which Node's
native ESM resolver rejects but a bundler resolves fine.)

To change the seed colors, edit `PRIMARY_HEX`/`SECONDARY_HEX` in
`gen_theme.mjs` and re-run. Neutral/neutral-variant (backgrounds, surfaces,
outlines) are overridden to a cool, low-chroma blue-gray (`NEUTRAL_HUE = 250`
in `gen_theme.mjs`) rather than the algorithm's default warm derivation from
the gold seed — change `NEUTRAL_HUE` (and the two chroma values passed to
`TonalPalette.fromHueAndChroma`) to shift that.

## Fonts → `app/static/fonts/*.woff2` + `app/static/css/fonts.css`

Self-hosted `Inter` (variable weight, UI text) and `JetBrains Mono` (400/500/700,
numeric/technical values via the `.mono` utility class), Latin subset only,
vendored from `@fontsource-variable/inter` / `@fontsource/jetbrains-mono` —
no Google Fonts CDN.

```bash
npm install @fontsource-variable/inter@5.3.0 @fontsource/jetbrains-mono@5.3.0
# copy these into app/static/fonts/, filenames referenced directly in fonts.css:
#   node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2
#   node_modules/@fontsource/jetbrains-mono/files/jetbrains-mono-latin-{400,500,700}-normal.woff2
```

`fonts.css` is hand-written (not copied from the package) to keep only the
Latin-subset `@font-face` rules actually used — see it for the exact
`unicode-range`.
