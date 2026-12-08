"use client";
import * as React from "react";
import { img } from "@/lib/image-cache";
import type { BackgroundOverlay, Slide, Theme } from "@/lib/types";

/** Small color helper shared by backgrounds and the feature-graphic canvas. */
export function shade(hex: string, percent: number) {
  const c = hex.replace("#", "");
  const num = parseInt(c.length === 3 ? c.split("").map((x) => x + x).join("") : c, 16);
  let r = (num >> 16) & 0xff;
  let g = (num >> 8) & 0xff;
  let b = num & 0xff;
  const amt = Math.round((255 * percent) / 100);
  r = Math.max(0, Math.min(255, r + amt));
  g = Math.max(0, Math.min(255, g + amt));
  b = Math.max(0, Math.min(255, b + amt));
  return `#${((r << 16) | (g << 8) | b).toString(16).padStart(6, "0")}`;
}

export function themeBackground(theme: Theme, inverted?: boolean) {
  if (inverted) {
    return `linear-gradient(160deg, ${theme.bgAlt} 0%, ${shade(theme.bgAlt, -8)} 100%)`;
  }
  return `linear-gradient(160deg, ${theme.bg} 0%, ${shade(theme.bg, -6)} 100%)`;
}

/** Scrim used to keep captions legible over photos and saturated gradients. */
function overlayCss(overlay: BackgroundOverlay | undefined): string | undefined {
  switch (overlay) {
    case "dark":
      return "linear-gradient(180deg, rgba(0,0,0,0.52) 0%, rgba(0,0,0,0.30) 100%)";
    case "light":
      return "linear-gradient(180deg, rgba(255,255,255,0.58) 0%, rgba(255,255,255,0.24) 100%)";
    case "bottom":
      return "linear-gradient(180deg, rgba(0,0,0,0) 30%, rgba(0,0,0,0.74) 100%)";
    case "top":
      return "linear-gradient(180deg, rgba(0,0,0,0.74) 0%, rgba(0,0,0,0) 70%)";
    default:
      return undefined;
  }
}

export function Blob({
  cW,
  color,
  x,
  y,
  size,
  opacity = 0.4,
}: {
  cW: number;
  color: string;
  x: number;
  y: number;
  size: number;
  opacity?: number;
}) {
  return (
    <div
      style={{
        position: "absolute",
        left: `${x}%`,
        top: `${y}%`,
        width: `${size}%`,
        aspectRatio: "1 / 1",
        background: color,
        borderRadius: "50%",
        filter: `blur(${cW * 0.06}px)`,
        opacity,
        pointerEvents: "none",
      }}
    />
  );
}

/**
 * Background renderer for one screen.
 *
 * `panoramaAllowed` is true only in connected mode. An image with
 * `panorama: true` is stretched across `totalW` and offset by `screenX`, so the
 * per-screen clipping windows line up into one continuous photo — the feature
 * shipp's panoramic templates used, made resolution-independent here.
 */
export function SlideBackground({
  slide,
  cW,
  cH,
  theme,
  screenX = 0,
  totalW,
  panoramaAllowed = false,
}: {
  slide: Slide;
  cW: number;
  cH: number;
  theme: Theme;
  screenX?: number;
  totalW?: number;
  panoramaAllowed?: boolean;
}) {
  const bg = slide.background;
  const type = bg?.type ?? "theme";
  const inverted = !!slide.inverted;
  const base = themeBackground(theme, inverted);

  let background: string | undefined = base;
  if (type === "solid") background = bg?.color || theme.bg;
  if (type === "gradient" && bg?.gradient) {
    const angle = bg.gradientAngle ?? 160;
    background = `linear-gradient(${angle}deg, ${bg.gradient[0]} 0%, ${bg.gradient[1]} 100%)`;
  }
  if (type === "image") background = bg?.color || base;

  const image = type === "image" ? bg?.image : undefined;
  const resolvedImage = image ? img(image) : "";
  const panorama = !!resolvedImage && !!bg?.panorama && panoramaAllowed && !!totalW;
  const position = `${bg?.imagePositionX ?? 50}% ${bg?.imagePositionY ?? 50}%`;
  const overlay = overlayCss(bg?.overlay);
  const showBlobs = bg?.blobs ?? type === "theme";

  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        overflow: "hidden",
        background,
        color: inverted ? theme.fgAlt : theme.fg,
      }}
    >
      {resolvedImage ? (
        <img
          src={resolvedImage}
          alt=""
          draggable={false}
          style={
            panorama
              ? {
                  position: "absolute",
                  left: -screenX,
                  top: 0,
                  width: totalW,
                  height: cH,
                  maxWidth: "none",
                  objectFit: "cover",
                  objectPosition: position,
                }
              : {
                  position: "absolute",
                  inset: 0,
                  width: "100%",
                  height: "100%",
                  objectFit: "cover",
                  objectPosition: position,
                }
          }
        />
      ) : null}

      {showBlobs ? (
        <>
          <Blob cW={cW} color={theme.accent} x={-15} y={-10} size={55} opacity={inverted ? 0.25 : 0.32} />
          <Blob cW={cW} color={theme.accent} x={70} y={75} size={45} opacity={inverted ? 0.18 : 0.25} />
        </>
      ) : null}

      {overlay ? (
        <div aria-hidden style={{ position: "absolute", inset: 0, background: overlay }} />
      ) : null}
    </div>
  );
}
