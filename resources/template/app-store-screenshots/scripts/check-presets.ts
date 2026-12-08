/**
 * Preset geometry gate. Run with `bun run check:presets`.
 *
 * Presets are deliberately resolution-independent, so a bad recipe usually
 * shows up as a device/caption that is mostly outside the canvas on one device
 * aspect but fine on another. This walks every preset across every compatible
 * device/orientation and fails if any transform is invalid or less than 10%
 * visible.
 */
import { canvasSize } from "../src/lib/constants";
import {
  PRESETS,
  applyPresetToSlides,
  presetCompatible,
} from "../src/lib/presets";
import type { Device, Orientation, Slide } from "../src/lib/types";

const DEVICE_MATRIX: Array<[Device, Orientation]> = [
  ["iphone", "portrait"],
  ["iphone-duo", "portrait"],
  ["ipad", "portrait"],
  ["watch-45mm", "portrait"],
  ["android", "portrait"],
  ["android-7", "portrait"],
  ["android-7", "landscape"],
  ["android-10", "portrait"],
  ["android-10", "landscape"],
];

const fakeSlides = (): Slide[] =>
  Array.from({ length: 6 }, (_, index) => ({
    id: `s${index}`,
    layout: "hero",
    label: { en: "LABEL" },
    headline: { en: "Headline" },
    screenshot: { en: "/screenshots/01.png" },
  }));

let failures = 0;
let cases = 0;
const seen = new Set<string>();

for (const preset of PRESETS) {
  if (seen.has(preset.id)) {
    console.error(`✗ duplicate preset id: ${preset.id}`);
    failures += 1;
  }
  seen.add(preset.id);
  if (preset.screens.length === 0) {
    console.error(`✗ ${preset.id}: no screens`);
    failures += 1;
  }

  for (const [device, orientation] of DEVICE_MATRIX) {
    if (!presetCompatible(preset, device, orientation)) continue;
    cases += 1;
    const { cW, cH } = canvasSize(device, orientation);
    const slides = applyPresetToSlides(preset, fakeSlides(), device, orientation);
    for (const [index, slide] of slides.entries()) {
      const transforms = Object.entries(slide.transforms || {});
      for (const [key, transform] of transforms) {
        const values = [transform.x, transform.y, transform.width, transform.height];
        if (!values.every(Number.isFinite) || transform.width <= 0 || transform.height <= 0) {
          console.error(`✗ ${preset.id}/${device}/${orientation} screen ${index + 1} ${key}: invalid transform`, transform);
          failures += 1;
          continue;
        }
        const visibleX = Math.max(0, Math.min(transform.x + transform.width, cW) - Math.max(transform.x, 0));
        const visibleY = Math.max(0, Math.min(transform.y + transform.height, cH) - Math.max(transform.y, 0));
        const visibleRatio = (visibleX * visibleY) / (transform.width * transform.height);
        if (visibleRatio < 0.1) {
          console.error(
            `✗ ${preset.id}/${device}/${orientation} screen ${index + 1} ${key}: only ${(visibleRatio * 100).toFixed(1)}% visible`,
            transform,
          );
          failures += 1;
        }
      }
      for (const layer of slide.extraDevices || []) {
        const t = layer.transform;
        if (![t.x, t.y, t.width, t.height].every(Number.isFinite) || t.width <= 0 || t.height <= 0) {
          console.error(`✗ ${preset.id}/${device}/${orientation} screen ${index + 1} extra ${layer.id}: invalid transform`, t);
          failures += 1;
        }
      }
    }
  }
}

if (failures > 0) {
  console.error(`\n${failures} preset failure(s) across ${cases} device/preset cases.`);
  process.exit(1);
}
console.log(`✓ ${PRESETS.length} presets, ${cases} device/preset cases, all transforms valid and visible.`);
