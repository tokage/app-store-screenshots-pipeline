# App Store Screenshots — Editor Template

A pre-built Next.js + ShadCN editor for generating App Store and Google Play screenshots. Scaffolded by the `app-store-screenshots` skill.

## Quick start

```bash
bun install       # or pnpm / yarn / npm
bun run check:presets   # validates preset geometry across devices
bun dev           # http://localhost:3000
```

## What's inside

- **Connected canvas editor** (`src/components/editor/`) — every screen sits on one horizontal canvas, so phones, captions, and other elements can be dragged across screen boundaries and exported as split crops when Connected mode is enabled.
- **Screen controls** — drag-to-reorder screens, click-to-edit text, screenshot drop targets, per-screen layout switcher, dark/light toggle.
- **Presets** (`src/lib/presets.ts` + the toolbar's **Presets** button) — eight ready-made compositions (Clean Studio, Midnight Aurora, Warm Editorial, Bold Pop, Paper & Ink, Tablet Split, Duo Unfolded, Watch Focus). Applying one changes theme, background, frame style, and device composition while preserving copy, screenshots, overlays, and screen count. The gallery filters presets by device and orientation.
- **Per-screen backgrounds** — follow the theme, or override one screen with a solid color, two-stop gradient, or an image/photo. Image backgrounds support a focus point, a legibility scrim, and a **panorama** mode that stretches one photo across the connected deck. Drop photos in `public/backgrounds/` (the three bundled SVGs are abstract, license-free placeholders).
- **Device frames** (`src/components/editor/device-frames.tsx`) — iPhone (PNG mockup), iPad, Android phone, Android tablet (portrait + landscape), feature graphic. Each screen can use `real` (measured bezel), `solid` (flat silhouette with a configurable fill), or `none` (frameless rounded card).
- **Multi-device layers** — beyond the primary and back device, add any number of extra device layers from the inspector. Each layer has its own screenshot (falls back to the primary), frame style, opacity, rotation, and z-order; use it for fan-outs, peeks, and layered compositions.
- **Auto-save (git-trackable)** — every change is persisted within ~600ms to **`app-store-screenshots.json`** at the project root (via `/api/project`) **and** mirrored to `localStorage` as an instant-paint cache. Commit `app-store-screenshots.json` and you can `git clone` to another machine and resume exactly where you left off.
- **Multi-device decks** — iOS and Android slide decks live side by side; switching the platform tab preserves both.
- **One-click export** — bulk PNG export at any required App Store / Play Store resolution using `html-to-image`; each PNG is rendered from the current connected or isolated deck mode.
- **Project migration** — older `app-store-screenshots.json` files are migrated on load. Existing per-slide transforms remain valid, and connected crops become available without rewriting the deck by hand.
- **Legacy-safe mode** — pre-v2 projects opened directly in the editor start in isolated-screen mode first, then can opt into connected crops with the toolbar's Connected/Isolated control. Skill-run in-place migrations keep legacy decks isolated unless the project had already explicitly opted into connected canvas.

## Adding screenshots

Two ways:

1. **Drop a file in the inspector** — drag-and-drop or click Pick. The file is sent to `/api/upload`, hashed, and written to `public/screenshots/uploaded/<hash>.png`. The slide stores the resulting `/screenshots/uploaded/...` path, so commit those files alongside `app-store-screenshots.json` and the screenshots survive a `git clone`.
2. **Reference a static file** — put PNGs under `public/screenshots/{platform}/{device}/{locale}/` and reference them by path. Default sample slides expect:
   - `public/screenshots/apple/iphone/en/...`
   - `public/screenshots/android/phone/en/...`
   - `public/screenshots/apple/ipad/en/...`

Update the matching `screenshot` fields in `app-store-screenshots.json` to point at whatever filenames you choose.

## Exporting

The toolbar dropdown lists every Apple/Google-required size for the current device. Click **Export bundle** to download a zip. In Connected mode, each PNG is clipped from the connected canvas, so an element that straddles two screens appears split exactly where you placed it. In Isolated mode, each screen clips its own elements and legacy offscreen content cannot leak into neighboring exports.

## Customizing

| Where | What |
|-------|------|
| `src/lib/constants.ts` | Canvas dimensions, export sizes, frame ratios, themes, locales |
| `app-store-screenshots.json` | Canonical starter project: app name, current device, connected-canvas mode, slide copy, screenshots, and transforms |
| `src/lib/defaults.ts` | Fallback/reset state used when no project file or local cache exists |
| `src/lib/presets.ts` | Preset recipes. Geometry is normalized (`x`/`w` are canvas fractions; `bottom`/`centerY` anchor vertically), so a recipe survives iPhone/iPad/Android/watch aspect changes. |
| `src/components/editor/slide-canvas.tsx` | Add new layouts and connected-canvas element rendering |
| `src/components/editor/slide-background.tsx` | Background renderer (theme, solid, gradient, image, panorama, scrim) |
| `src/components/editor/device-frames.tsx` | Tweak device chrome (bezel radii, camera dots) |
| `src/app/layout.tsx` | Swap the font (`next/font/google`) |

## Notes

- `mockup.png` is the iPhone bezel overlay; replacing it requires re-measuring the `PHONE_SCREEN` constants.
- Image preloading converts every static path to a base64 data URI before exports run, and export retries paths that were previously missing — this prevents the html-to-image race where some slide screenshots come out black.
- Reset via the toolbar's circular arrow icon clears in-memory state and reloads the default screens. To wipe disk state too, delete `app-store-screenshots.json`.
- **Persistence model** — the canonical state lives in `app-store-screenshots.json` (git-tracked). On load, the editor reads localStorage first for instant paint, then overwrites with the file contents if present; if the file endpoint is unavailable, autosave is blocked so stale cache cannot overwrite disk. On save, both are written. If you ever see a conflict, the file always wins.
- **Migration model** — schema v1 projects do not need a manual conversion. On first load, the editor upgrades localized text and transform records, writes `schemaVersion: 2`, preserves all existing screens, and keeps `connectedCanvas: false` so old offscreen/clipped elements export exactly as isolated screens. Turn on **Connected** in the toolbar when you want elements to cross screen edges. Explicit skill migrations preserve an existing `connectedCanvas` choice, otherwise they keep legacy decks isolated too.
- **Custom themes** — if a project file references a theme id that is not present in `src/lib/constants.ts`, the editor falls back to `clean-light` and shows a warning. Merge custom `THEMES` entries during in-place upgrades.


## Presets and per-screen look

The preset gallery is intentionally **copy-preserving**. Applying a preset
rewrites `themeId`, each screen's `layout`, `background`, `frameStyle`,
`frameColor`, `captionAlign`, and the built-in caption/device transforms. It
does not touch `label`, `headline`, `screenshot`, `screenshotSecondary`, or
`textElements`. Screen count also stays put; if a preset defines fewer recipes
than the deck has screens, the last recipe is reused (same rule shipp used).

Preset geometry avoids the portability trap in older template packs:

- `x` / `w` are fractions of canvas width.
- Device height comes from the real frame aspect ratio for the selected device.
- Vertical placement uses `bottom` (gap above the bottom edge) or `centerY`
  (element center) instead of a hardcoded top offset. This is why the same
  recipe works at 1320×2868 and 2064×2752.
- Captions use `h` as a fraction of canvas height.

If you add a preset, run `bun run check:presets` and the editor build. The
gallery has no runtime JSON loader by design: a typed recipe fails at `tsc`
time, and the geometry gate catches a layout that is valid on one device but
offscreen on another.

### Background fields on a slide

```jsonc
"background": {
  "type": "image",              // theme | solid | gradient | image
  "image": "/backgrounds/aurora.svg",
  "imagePositionX": 50,         // object-position %, default 50
  "imagePositionY": 40,
  "panorama": true,             // connected mode only; one photo across the deck
  "overlay": "top",             // none | dark | light | bottom | top
  "blobs": false                // theme decorations (theme backgrounds default true)
}
```

Image paths must be local (`/backgrounds/...`, `/screenshots/uploaded/...`, or
a `data:` URI). Remote hotlinks are not accepted by the exporter's preloader
unless CORS is configured, and they make the project non-reproducible. Solid
backgrounds use `"color"`; gradients use `"gradient": ["#a", "#b"]` plus
`"gradientAngle"`.

> Do not port shipp's `tmpl/*.json` files directly. Their `background.value.url`
> shape, negative title `scale` values, and pixel-level `background.offsetX`
> were written for a different runtime (and one 1290×2796 canvas). Re-express
> the composition as a preset recipe instead.
