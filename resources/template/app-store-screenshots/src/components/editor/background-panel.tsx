"use client";
import * as React from "react";
import { PaintBucket, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { BackgroundOverlay, BackgroundType, Slide, SlideBackground } from "@/lib/types";
import { ScreenshotPicker } from "./screenshot-picker";

const TYPE_LABEL: Record<BackgroundType, string> = {
  theme: "Follow theme",
  solid: "Solid color",
  gradient: "Gradient",
  image: "Image / photo",
};

const OVERLAY_LABEL: Record<BackgroundOverlay, string> = {
  none: "None",
  dark: "Dark scrim",
  light: "Light scrim",
  bottom: "Bottom fade",
  top: "Top fade",
};

export function BackgroundPanel({
  slide,
  locale,
  connectedCanvas,
  onChange,
  onChangeAll,
}: {
  slide: Slide;
  locale: string;
  connectedCanvas: boolean;
  onChange: (patch: Partial<Slide>) => void;
  onChangeAll?: (patch: Partial<Slide>) => void;
}) {
  const bg: SlideBackground = slide.background || {};
  const type: BackgroundType = bg.type || "theme";

  function update(patch: Partial<SlideBackground>) {
    onChange({ background: { ...bg, ...patch } });
  }

  return (
    <div className="space-y-2.5 rounded-md border bg-muted/30 p-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <Label className="flex items-center gap-1 text-xs font-semibold">
            <PaintBucket className="h-3.5 w-3.5" /> Background
          </Label>
          <p className="text-[11px] text-muted-foreground">
            One-off fill for this screen. Theme keeps the project palette.
          </p>
        </div>
        {slide.background ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2 text-[11px]"
            onClick={() => onChange({ background: undefined })}
            title="Reset to theme background"
          >
            <RotateCcw className="h-3 w-3" />
            Theme
          </Button>
        ) : null}
      </div>

      <Select value={type} onValueChange={(v) => update({ type: v as BackgroundType })}>
        <SelectTrigger className="h-8 text-xs">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {(Object.keys(TYPE_LABEL) as BackgroundType[]).map((value) => (
            <SelectItem key={value} value={value}>
              {TYPE_LABEL[value]}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      {type === "theme" && (
        <label className="flex items-center gap-2 text-[11px] text-muted-foreground">
          <input
            type="checkbox"
            checked={bg.blobs ?? true}
            onChange={(e) => update({ blobs: e.target.checked })}
          />
          Accent decorations
        </label>
      )}

      {type === "solid" && (
        <div className="flex items-center gap-2">
          <Input
            type="color"
            value={bg.color || "#111111"}
            onChange={(e) => update({ color: e.target.value })}
            className="h-8 w-12 p-1"
            aria-label="Background color"
          />
          <Input
            value={bg.color || "#111111"}
            onChange={(e) => update({ color: e.target.value })}
            className="h-8 font-mono text-xs"
            aria-label="Background color hex"
          />
        </div>
      )}

      {type === "gradient" && (
        <div className="space-y-2">
          <div className="grid grid-cols-[1fr_1fr_64px] gap-2">
            <Input
              type="color"
              value={bg.gradient?.[0] || "#F6F1EA"}
              onChange={(e) =>
                update({ gradient: [e.target.value, bg.gradient?.[1] || "#171717"] })
              }
              className="h-8 w-full p-1"
              aria-label="Gradient start color"
            />
            <Input
              type="color"
              value={bg.gradient?.[1] || "#171717"}
              onChange={(e) =>
                update({ gradient: [bg.gradient?.[0] || "#F6F1EA", e.target.value] })
              }
              className="h-8 w-full p-1"
              aria-label="Gradient end color"
            />
            <Input
              type="number"
              min={0}
              max={360}
              value={bg.gradientAngle ?? 160}
              onChange={(e) => update({ gradientAngle: Number(e.target.value) || 0 })}
              className="h-8 text-xs"
              aria-label="Gradient angle"
            />
          </div>
          <p className="text-[10px] text-muted-foreground">Two stops · angle in degrees</p>
        </div>
      )}

      {type === "image" && (
        <div className="space-y-2">
          <ScreenshotPicker
            label="Background image"
            value={bg.image || ""}
            locale={locale}
            onChange={(v) => update({ image: v })}
          />
          <Input
            value={bg.image || ""}
            onChange={(e) => update({ image: e.target.value })}
            placeholder="/backgrounds/aurora.svg"
            className="h-8 font-mono text-[11px]"
            aria-label="Background image path"
          />
          <div className="grid grid-cols-2 gap-2">
            <label className="space-y-1 text-[10px] text-muted-foreground">
              <span>Focus X · {bg.imagePositionX ?? 50}%</span>
              <input
                type="range"
                min={0}
                max={100}
                value={bg.imagePositionX ?? 50}
                onChange={(e) => update({ imagePositionX: Number(e.target.value) })}
                className="w-full"
              />
            </label>
            <label className="space-y-1 text-[10px] text-muted-foreground">
              <span>Focus Y · {bg.imagePositionY ?? 50}%</span>
              <input
                type="range"
                min={0}
                max={100}
                value={bg.imagePositionY ?? 50}
                onChange={(e) => update({ imagePositionY: Number(e.target.value) })}
                className="w-full"
              />
            </label>
          </div>
          <label className="flex items-center gap-2 text-[11px] text-muted-foreground">
            <input
              type="checkbox"
              checked={!!bg.panorama}
              onChange={(e) => update({ panorama: e.target.checked })}
              disabled={!connectedCanvas}
            />
            Panorama across connected screens
            {!connectedCanvas ? <span className="text-[10px]">(enable Connected)</span> : null}
          </label>
          <div className="space-y-1">
            <Label className="text-[10px] text-muted-foreground">Legibility scrim</Label>
            <Select
              value={bg.overlay || "none"}
              onValueChange={(v) => update({ overlay: v as BackgroundOverlay })}
            >
              <SelectTrigger className="h-7 text-[11px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(OVERLAY_LABEL) as BackgroundOverlay[]).map((value) => (
                  <SelectItem key={value} value={value}>
                    {OVERLAY_LABEL[value]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
      )}

      {onChangeAll ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-7 w-full text-[11px]"
          onClick={() => onChangeAll({ background: slide.background })}
          title="Copy this background to every screen"
        >
          Apply background to all screens
        </Button>
      ) : null}
    </div>
  );
}
