import { canvasSize, frameAspectFor, themeById } from "./constants";
import { detectPlatform, nid } from "./defaults";
import type {
  BuiltInElementId,
  Device,
  DeviceLayer,
  ElementTransform,
  FrameStyle,
  Orientation,
  Slide,
  SlideBackground,
  SlideLayout,
  ThemeId,
} from "./types";

/**
 * Preset geometry is intentionally resolution-independent.
 *
 * x / w are fractions of the canvas width; heights come from the device frame
 * aspect (or `h`, a fraction of canvas height, for captions). Vertical position
 * uses one of three anchors:
 *   - y        top edge, fraction of canvas height
 *   - bottom   gap under the element, fraction of canvas height
 *   - centerY  element center, fraction of canvas height
 *
 * shipp's recipes were tuned in pixels for one 1290×2796 canvas, so reusing
 * them on an iPad or a watch distorted or clipped the composition. Anchoring
 * bottom/center is what makes the same recipe survive every device aspect.
 */
export type PresetRect = {
  x: number;
  y?: number;
  bottom?: number;
  centerY?: number;
  w: number;
  h?: number;
  rotation?: number;
  align?: "left" | "center";
  zIndex?: number;
};

export type PresetDevice = PresetRect & {
  frameStyle?: FrameStyle;
  opacity?: number;
  /** Which screenshot an extra (third+) layer starts with. */
  screenshot?: "primary" | "secondary";
};

export type PresetScreen = {
  layout: SlideLayout;
  inverted?: boolean;
  background?: SlideBackground;
  frameStyle?: FrameStyle;
  frameColor?: string;
  caption?: PresetRect;
  /** Index 0 = primary, 1 = secondary, 2+ = extra device layers. */
  devices?: PresetDevice[];
};

export type TemplatePreset = {
  id: string;
  name: string;
  description: string;
  themeId: ThemeId;
  tags?: string[];
  /** If set, the preset is offered only for these devices. */
  devices?: Device[];
  orientation?: "portrait" | "landscape" | "any";
  platform?: "ios" | "android";
  /** Default look inherited by screens that don't override it. */
  background?: SlideBackground;
  frameStyle?: FrameStyle;
  frameColor?: string;
  screens: PresetScreen[];
};

function rectTransform(
  rect: PresetRect,
  cW: number,
  cH: number,
  height: number,
): ElementTransform {
  const width = rect.w * cW;
  let y = (rect.y ?? 0) * cH;
  if (rect.bottom !== undefined) y = cH - height - rect.bottom * cH;
  else if (rect.centerY !== undefined) y = rect.centerY * cH - height / 2;
  return {
    x: rect.x * cW,
    y,
    width,
    height,
    ...(rect.rotation ? { rotation: rect.rotation } : {}),
    ...(rect.zIndex !== undefined ? { zIndex: rect.zIndex } : {}),
  };
}

function deviceTransform(rect: PresetDevice, cW: number, cH: number, aspect: number) {
  const width = rect.w * cW;
  const height = width / (aspect || 0.5);
  return rectTransform(rect, cW, cH, height);
}

function captionTransform(rect: PresetRect, cW: number, cH: number) {
  return rectTransform(rect, cW, cH, (rect.h ?? 0.28) * cH);
}

/**
 * Applies a preset to the existing deck. Copy, screenshots, text overlays, and
 * screen count are preserved: the preset only owns theme, background, frame
 * chrome, layout choice, and the built-in caption/device composition.
 */
export function applyPresetToSlides(
  preset: TemplatePreset,
  slides: Slide[],
  device: Device,
  orientation: Orientation,
): Slide[] {
  const { cW, cH } = canvasSize(device, orientation);
  const aspect = frameAspectFor(device, orientation);
  const screens = preset.screens.length > 0 ? preset.screens : [{ layout: "hero" as const }];

  return slides.map((slide, index) => {
    const recipe = screens[Math.min(index, screens.length - 1)];
    const transforms: Partial<Record<BuiltInElementId, ElementTransform>> = {};
    let hasTransform = false;

    if (recipe.caption) {
      transforms.caption = captionTransform(recipe.caption, cW, cH);
      hasTransform = true;
    }

    const devices = recipe.devices;
    if (devices) {
      const [primary, secondary] = devices;
      if (primary) {
        transforms.device = deviceTransform(primary, cW, cH, aspect);
        hasTransform = true;
      }
      if (secondary) {
        transforms.deviceSecondary = deviceTransform(secondary, cW, cH, aspect);
        hasTransform = true;
      }
    }

    const extraDevices: DeviceLayer[] = [];
    if (devices && devices.length > 2) {
      for (const spec of devices.slice(2)) {
        extraDevices.push({
          id: nid(),
          screenshot:
            spec.screenshot === "secondary" ? { ...slide.screenshotSecondary } : {},
          transform: deviceTransform(spec, cW, cH, aspect),
          ...(spec.frameStyle ? { frameStyle: spec.frameStyle } : {}),
          ...(spec.opacity !== undefined ? { opacity: spec.opacity } : {}),
        });
      }
    }

    const background =
      recipe.background || preset.background
        ? { ...preset.background, ...recipe.background }
        : undefined;
    const frameStyle = recipe.frameStyle ?? preset.frameStyle;
    const frameColor = recipe.frameColor ?? preset.frameColor;

    return {
      ...slide,
      layout: recipe.layout,
      // A preset is a complete look; clear look fields it does not define so a
      // previous preset's photo/background cannot leak through.
      inverted: recipe.inverted ?? false,
      background,
      frameStyle,
      frameColor,
      captionAlign: recipe.caption?.align,
      transforms: hasTransform ? transforms : undefined,
      extraDevices: extraDevices.length > 0 ? extraDevices : undefined,
    };
  });
}

export function presetCompatible(
  preset: TemplatePreset,
  device: Device,
  orientation: Orientation,
): boolean {
  if (device === "feature-graphic") return false;
  if (preset.devices && !preset.devices.includes(device)) return false;
  if (preset.platform && detectPlatform(device) !== preset.platform) return false;
  const wanted = preset.orientation ?? "any";
  return wanted === "any" || wanted === orientation;
}

/** CSS swatch for the preset gallery cards (no screenshot required). */
export function presetSwatch(preset: TemplatePreset): string {
  const bg = preset.background;
  if (bg?.type === "image" && bg.image) {
    return `#0b1020 url("${bg.image}") center / cover`;
  }
  if (bg?.type === "gradient" && bg.gradient) {
    return `linear-gradient(${bg.gradientAngle ?? 160}deg, ${bg.gradient[0]}, ${bg.gradient[1]})`;
  }
  if (bg?.type === "solid" && bg.color) return bg.color;
  const theme = themeById(preset.themeId);
  return `linear-gradient(160deg, ${theme.bg} 0%, ${theme.bgAlt} 100%)`;
}

const PHONES_AND_TABLETS: Device[] = ["iphone", "ipad", "android", "android-7", "android-10"];

export const PRESETS: TemplatePreset[] = [
  {
    id: "clean-studio",
    name: "Clean Studio",
    description: "Light, centered, generous type. The safe baseline for most apps.",
    themeId: "clean-light",
    tags: ["light", "minimal", "centered"],
    devices: PHONES_AND_TABLETS,
    screens: [
      {
        layout: "hero",
        caption: { x: 0.08, y: 0.07, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.19, bottom: 0.02, w: 0.62 }],
      },
      {
        layout: "device-bottom",
        caption: { x: 0.08, y: 0.07, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.19, bottom: 0.02, w: 0.62 }],
      },
      {
        layout: "two-devices",
        caption: { x: 0.08, y: 0.06, w: 0.84, h: 0.22, align: "center" },
        devices: [
          { x: 0.32, bottom: 0.02, w: 0.6, rotation: 4 },
          { x: 0.07, bottom: 0.05, w: 0.42, rotation: -7, opacity: 0.9 },
        ],
      },
      {
        layout: "device-top",
        inverted: true,
        caption: { x: 0.08, bottom: 0.06, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.19, y: -0.1, w: 0.62 }],
      },
      {
        layout: "no-device",
        caption: { x: 0.1, centerY: 0.47, w: 0.8, h: 0.36, align: "center" },
      },
      {
        layout: "hero",
        caption: { x: 0.06, y: 0.09, w: 0.56, h: 0.26, align: "left" },
        devices: [{ x: 0.5, centerY: 0.56, w: 0.58, rotation: -7 }],
      },
    ],
  },
  {
    id: "midnight-aurora",
    name: "Midnight Aurora",
    description: "Panoramic aurora photo, light type, luminous solid frames.",
    themeId: "midnight-glow",
    tags: ["dark", "photo", "panorama"],
    devices: PHONES_AND_TABLETS,
    background: {
      type: "image",
      image: "/backgrounds/aurora.svg",
      panorama: true,
      imagePositionX: 50,
      imagePositionY: 40,
      overlay: "top",
      blobs: false,
    },
    frameStyle: "solid",
    frameColor: "#101A3A",
    screens: [
      {
        layout: "hero",
        caption: { x: 0.08, y: 0.07, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.17, bottom: 0.02, w: 0.66 }],
      },
      {
        layout: "two-devices",
        caption: { x: 0.08, y: 0.06, w: 0.84, h: 0.22, align: "center" },
        devices: [
          { x: 0.3, bottom: 0.01, w: 0.62, rotation: -4 },
          { x: 0.07, bottom: 0.06, w: 0.42, rotation: 8, opacity: 0.86 },
        ],
      },
      {
        layout: "no-device",
        caption: { x: 0.1, centerY: 0.46, w: 0.8, h: 0.36, align: "center" },
      },
      {
        layout: "device-top",
        caption: { x: 0.08, bottom: 0.07, w: 0.84, h: 0.24, align: "center" },
        background: { overlay: "bottom" },
        devices: [{ x: 0.17, y: -0.08, w: 0.66 }],
      },
      {
        layout: "hero",
        caption: { x: 0.06, y: 0.12, w: 0.55, h: 0.26, align: "left" },
        background: { overlay: "dark" },
        devices: [{ x: 0.5, centerY: 0.58, w: 0.6, rotation: -6 }],
      },
      {
        layout: "no-device",
        caption: { x: 0.12, centerY: 0.5, w: 0.76, h: 0.3, align: "center" },
        background: { overlay: "dark" },
      },
    ],
  },
  {
    id: "warm-editorial",
    name: "Warm Editorial",
    description: "Paper backdrop, off-center devices, left-aligned captions.",
    themeId: "warm-editorial",
    tags: ["warm", "editorial", "photo"],
    devices: PHONES_AND_TABLETS,
    background: {
      type: "image",
      image: "/backgrounds/paper.svg",
      panorama: true,
      overlay: "none",
      blobs: false,
    },
    frameStyle: "real",
    screens: [
      {
        layout: "hero",
        caption: { x: 0.06, y: 0.1, w: 0.58, h: 0.28, align: "left" },
        devices: [{ x: 0.5, centerY: 0.58, w: 0.62, rotation: -6 }],
      },
      {
        layout: "device-bottom",
        caption: { x: 0.5, y: 0.08, w: 0.44, h: 0.26, align: "left" },
        devices: [{ x: 0.06, bottom: 0.02, w: 0.64, rotation: 5 }],
      },
      {
        layout: "no-device",
        caption: { x: 0.08, centerY: 0.46, w: 0.74, h: 0.4, align: "left" },
      },
      {
        layout: "two-devices",
        caption: { x: 0.07, y: 0.07, w: 0.76, h: 0.22, align: "left" },
        devices: [
          { x: 0.28, bottom: 0.01, w: 0.6, rotation: 3 },
          { x: 0.07, bottom: 0.07, w: 0.4, rotation: -8, opacity: 0.9 },
        ],
      },
      {
        layout: "device-top",
        inverted: true,
        background: { type: "solid", color: "#2B1D17", overlay: "none" },
        caption: { x: 0.08, bottom: 0.07, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.19, y: -0.08, w: 0.62 }],
      },
    ],
  },
  {
    id: "bold-pop",
    name: "Bold Pop",
    description: "Flat color blocks, frameless screenshots, high-energy type.",
    themeId: "sunset-pop",
    tags: ["bold", "solid", "frameless"],
    devices: PHONES_AND_TABLETS,
    frameStyle: "none",
    screens: [
      {
        layout: "hero",
        background: { type: "solid", color: "#FF7A3D" },
        caption: { x: 0.08, y: 0.07, w: 0.8, h: 0.24, align: "left" },
        devices: [{ x: 0.14, bottom: 0.0, w: 0.72 }],
      },
      {
        layout: "device-top",
        inverted: false,
        background: { type: "solid", color: "#FFD166" },
        caption: { x: 0.08, bottom: 0.07, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.19, y: -0.06, w: 0.62 }],
      },
      {
        layout: "two-devices",
        inverted: true,
        background: { type: "solid", color: "#21103B" },
        caption: { x: 0.08, y: 0.07, w: 0.84, h: 0.22, align: "center" },
        devices: [
          { x: 0.3, bottom: 0.02, w: 0.6, rotation: -5 },
          { x: 0.07, bottom: 0.06, w: 0.42, rotation: 7, opacity: 0.88 },
        ],
      },
      {
        layout: "no-device",
        inverted: true,
        background: { type: "solid", color: "#1D8F69" },
        caption: { x: 0.1, centerY: 0.47, w: 0.8, h: 0.36, align: "center" },
      },
      {
        layout: "device-bottom",
        background: { type: "solid", color: "#F4F1EA" },
        caption: { x: 0.08, y: 0.07, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.22, bottom: 0.01, w: 0.56 }],
      },
    ],
  },
  {
    id: "paper-ink",
    name: "Paper & Ink",
    description: "Gallery-like paper grain, ink-black solid frames, quiet captions.",
    themeId: "paper-ink",
    tags: ["light", "editorial", "minimal"],
    devices: PHONES_AND_TABLETS,
    background: {
      type: "image",
      image: "/backgrounds/paper.svg",
      panorama: true,
      overlay: "none",
      blobs: false,
    },
    frameStyle: "solid",
    frameColor: "#141414",
    screens: [
      {
        layout: "no-device",
        caption: { x: 0.1, centerY: 0.46, w: 0.8, h: 0.42, align: "center" },
      },
      {
        layout: "device-bottom",
        caption: { x: 0.08, y: 0.08, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.2, bottom: 0.02, w: 0.6 }],
      },
      {
        layout: "two-devices",
        caption: { x: 0.08, y: 0.07, w: 0.84, h: 0.22, align: "center" },
        devices: [
          { x: 0.32, bottom: 0.02, w: 0.58, rotation: 3 },
          { x: 0.07, bottom: 0.06, w: 0.4, rotation: -6, opacity: 0.9 },
        ],
      },
      {
        layout: "device-top",
        inverted: true,
        background: { type: "solid", color: "#141414", overlay: "none" },
        caption: { x: 0.08, bottom: 0.07, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.19, y: -0.08, w: 0.62 }],
      },
      {
        layout: "hero",
        caption: { x: 0.06, y: 0.1, w: 0.56, h: 0.26, align: "left" },
        devices: [{ x: 0.52, centerY: 0.58, w: 0.58, rotation: -6 }],
      },
    ],
  },
  {
    id: "tablet-split",
    name: "Tablet Split",
    description: "Landscape tablet-only split captions with a right-side device.",
    themeId: "mint-studio",
    tags: ["tablet", "landscape", "split"],
    devices: ["android-7", "android-10"],
    orientation: "landscape",
    frameStyle: "solid",
    frameColor: "#0D2B22",
    screens: [
      {
        layout: "split-landscape",
        caption: { x: 0.06, centerY: 0.5, w: 0.4, h: 0.5, align: "left" },
        devices: [{ x: 0.64, centerY: 0.5, w: 0.42 }],
      },
      {
        layout: "hero",
        caption: { x: 0.06, y: 0.1, w: 0.52, h: 0.3, align: "left" },
        devices: [{ x: 0.56, bottom: 0.06, w: 0.4 }],
      },
      {
        layout: "no-device",
        caption: { x: 0.1, centerY: 0.5, w: 0.8, h: 0.36, align: "center" },
      },
      {
        layout: "device-bottom",
        caption: { x: 0.08, y: 0.08, w: 0.84, h: 0.24, align: "center" },
        devices: [{ x: 0.28, bottom: 0.0, w: 0.44 }],
      },
    ],
  },
  {
    id: "duo-unfolded",
    name: "Duo Unfolded",
    description: "Wide aurora canvas tuned for the foldable inner display.",
    themeId: "midnight-glow",
    tags: ["duo", "foldable", "dark"],
    devices: ["iphone-duo"],
    background: {
      type: "image",
      image: "/backgrounds/aurora.svg",
      panorama: true,
      overlay: "top",
      blobs: false,
    },
    frameStyle: "solid",
    frameColor: "#101A3A",
    screens: [
      {
        layout: "hero",
        caption: { x: 0.08, y: 0.06, w: 0.84, h: 0.22, align: "center" },
        devices: [{ x: 0.18, bottom: 0.02, w: 0.64 }],
      },
      {
        layout: "device-bottom",
        caption: { x: 0.08, y: 0.06, w: 0.84, h: 0.22, align: "center" },
        devices: [{ x: 0.18, bottom: 0.02, w: 0.64 }],
      },
      {
        layout: "two-devices",
        caption: { x: 0.08, y: 0.05, w: 0.84, h: 0.2, align: "center" },
        devices: [
          { x: 0.34, bottom: 0.02, w: 0.58, rotation: 3 },
          { x: 0.06, bottom: 0.06, w: 0.38, rotation: -5, opacity: 0.88 },
        ],
      },
      {
        layout: "no-device",
        caption: { x: 0.1, centerY: 0.48, w: 0.8, h: 0.32, align: "center" },
      },
      {
        layout: "device-top",
        caption: { x: 0.08, bottom: 0.06, w: 0.84, h: 0.22, align: "center" },
        background: { overlay: "bottom" },
        devices: [{ x: 0.18, y: -0.08, w: 0.64 }],
      },
    ],
  },
  {
    id: "watch-focus",
    name: "Watch Focus",
    description: "Compact watch layout: one idea per screen, no visual noise.",
    themeId: "mint-studio",
    tags: ["watch", "minimal"],
    devices: ["watch-45mm"],
    frameStyle: "solid",
    frameColor: "#0D2B22",
    screens: [
      {
        layout: "hero",
        caption: { x: 0.08, y: 0.06, w: 0.84, h: 0.2, align: "center" },
        devices: [{ x: 0.31, bottom: 0.02, w: 0.38 }],
      },
      {
        layout: "device-bottom",
        caption: { x: 0.08, y: 0.06, w: 0.84, h: 0.2, align: "center" },
        devices: [{ x: 0.31, bottom: 0.02, w: 0.38 }],
      },
      {
        layout: "no-device",
        caption: { x: 0.1, centerY: 0.46, w: 0.8, h: 0.36, align: "center" },
      },
      {
        layout: "device-top",
        inverted: true,
        caption: { x: 0.08, bottom: 0.06, w: 0.84, h: 0.2, align: "center" },
        devices: [{ x: 0.31, y: -0.06, w: 0.38 }],
      },
    ],
  },
];
