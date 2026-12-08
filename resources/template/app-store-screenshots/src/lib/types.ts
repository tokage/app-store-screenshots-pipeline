export type Device =
  | "iphone"
  | "iphone-duo"
  | "ipad"
  | "watch-45mm"
  | "android"
  | "android-7"
  | "android-10"
  | "feature-graphic";

export type Orientation = "portrait" | "landscape";

export type Platform = "ios" | "android";

// Layouts the editor can render. Vary across slides for visual rhythm.
export type SlideLayout =
  | "hero"             // centered device, headline above
  | "device-bottom"    // headline top, device bottom-center
  | "device-top"       // device top, headline bottom (contrast)
  | "two-devices"      // back + front phones, headline above
  | "no-device"        // big headline + decorative blob, no device
  | "split-landscape"  // landscape tablets only: caption left + device right
  | "feature-graphic"; // 1024×500 banner with icon + name + tagline

// Per-element rect in canvas pixel space. Optional rotation in degrees and zIndex.
export type ElementTransform = {
  x: number;
  y: number;
  width: number;
  height: number;
  rotation?: number;
  zIndex?: number;
};

export type BuiltInElementId = "caption" | "device" | "deviceSecondary";
export type TextElementId = `text:${string}`;
// Extra device layers are user-added peers of `device`; the id is derived from
// the layer id so the same selection/transform plumbing works for every layer.
export type ExtraDeviceId = `device:${string}`;
export type ElementId = BuiltInElementId | TextElementId | ExtraDeviceId;

// Device chrome style. `real` keeps the CSS/PNG bezel, `solid` draws a flat
// silhouette, and `none` prints the screenshot as a rounded card.
export type FrameStyle = "real" | "solid" | "none";

// Per-slide background. `theme` (or omitting the field) keeps the project
// theme's gradient + blobs; the other types let a single screen take a photo,
// a flat color, or a two-stop gradient without forking the whole theme.
export type BackgroundType = "theme" | "solid" | "gradient" | "image";
export type BackgroundOverlay = "none" | "dark" | "light" | "bottom" | "top";

export type SlideBackground = {
  type?: BackgroundType;
  /** Solid fill (solid) */
  color?: string;
  /** Two-stop gradient (gradient) */
  gradient?: [string, string];
  /** Gradient angle in degrees (gradient), default 160 */
  gradientAngle?: number;
  /** Path under /public or a data: URL (image) */
  image?: string;
  /** object-position percentages (image), default 50/50 */
  imagePositionX?: number;
  imagePositionY?: number;
  /** In connected mode, stretch the image across the whole deck instead of
   * repeating it per screen. The image is clipped per screen, so this is how
   * a single photo stays continuous across the deck. */
  panorama?: boolean;
  /** Legibility scrim drawn between the image/gradient and the content. */
  overlay?: BackgroundOverlay;
  /** Theme decorations (the two accent blobs). Defaults to true on theme. */
  blobs?: boolean;
};

export type SelectedElement = {
  slideId: string;
  elementId: ElementId;
};

// Per-locale text keyed by locale code (e.g. "en", "de"). A locale is absent
// if the user hasn't typed anything for it; renderers fall back to en (see
// lib/locale.ts). The set of locales a project targets lives on
// ProjectState.locales.
export type LocalizedText = Partial<Record<string, string>>;

export type DeviceLayer = {
  id: string;
  /** Per-locale screenshot path; empty falls back to the primary screenshot. */
  screenshot: LocalizedText;
  transform: ElementTransform;
  /** Per-layer override; otherwise the slide/project frame style applies. */
  frameStyle?: FrameStyle;
  opacity?: number;
};

export type TextElement = {
  id: string;
  text: LocalizedText;
  transform: ElementTransform;
  fontSize?: number;
  fontWeight?: number;
  color?: string;
  align?: "left" | "center" | "right";
};

export type Slide = {
  id: string;
  layout: SlideLayout;
  label: LocalizedText;       // tiny uppercase caption above headline, per locale
  headline: LocalizedText;    // multi-line; newlines are intentional, per locale
  screenshot: LocalizedText;   // per-locale screenshot path — may contain {locale}
  screenshotSecondary?: LocalizedText; // for two-devices layout — may contain {locale}
  inverted?: boolean;         // dark background variant
  /** One-off background for this screen; absent = follow the theme. */
  background?: SlideBackground;
  /** Caption alignment override; defaults to the layout's alignment. */
  captionAlign?: "left" | "center";
  /** Device chrome for this screen; absent = real. */
  frameStyle?: FrameStyle;
  /** Solid-frame fill for this screen (only used when frameStyle is solid). */
  frameColor?: string;
  // Per-element overrides; when present, replaces layout default placement.
  transforms?: Partial<Record<BuiltInElementId, ElementTransform>>;
  textElements?: TextElement[];
  /** Additional device layers beyond the primary/secondary pair. */
  extraDevices?: DeviceLayer[];
};

export type ThemeId =
  | "clean-light"
  | "dark-bold"
  | "warm-editorial"
  | "ocean-fresh"
  | "bloom-roast"
  | "midnight-glow"
  | "sunset-pop"
  | "paper-ink"
  | "mint-studio";

export type Theme = {
  id: string;
  name: string;
  bg: string;          // primary background
  bgAlt: string;       // inverted background
  fg: string;          // text on bg
  fgAlt: string;       // text on bgAlt
  accent: string;
  muted: string;
};

export type ProjectState = {
  schemaVersion?: number;
  appName: string;
  themeId: string;
  // v1 projects render as isolated screens until the user opts into connected crops.
  connectedCanvas: boolean;
  // Locales this project targets. Drives the toolbar dropdown and bulk export.
  // Single-locale projects ship as ["en"] and hide the locale UI.
  locales: string[];
  locale: string;
  device: Device;
  orientation: Orientation;
  // Per-device slide decks so platform switching preserves work
  slidesByDevice: Record<Device, Slide[]>;
  appIcon?: string;    // path under /public (e.g. /app-icon.png)
};
