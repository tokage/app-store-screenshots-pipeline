"use client";
import * as React from "react";
import { LayoutTemplate, Palette } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { DEVICE_LABEL, THEMES, themeById } from "@/lib/constants";
import {
  PRESETS,
  presetCompatible,
  presetSwatch,
  type TemplatePreset,
} from "@/lib/presets";
import type { Device, Orientation } from "@/lib/types";

export function PresetGallery({
  open,
  onOpenChange,
  device,
  orientation,
  themeId,
  disabled,
  onApplyPreset,
  onThemeChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  device: Device;
  orientation: Orientation;
  themeId: string;
  disabled?: boolean;
  onApplyPreset: (preset: TemplatePreset) => void;
  onThemeChange: (themeId: string) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[88vh] max-w-4xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <LayoutTemplate className="h-4 w-4" /> Preset gallery
          </DialogTitle>
          <DialogDescription>
            Applies a composition and theme to this device&apos;s deck. Copy,
            screenshots, and overlays are preserved; layout, background, and frame
            chrome are replaced. Current: {DEVICE_LABEL[device]} · {orientation}.
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-wrap items-center gap-2 rounded-md border bg-muted/30 p-3">
          <Palette className="h-4 w-4 text-muted-foreground" />
          <span className="text-xs font-medium">Theme only</span>
          <Select value={themeId} onValueChange={onThemeChange}>
            <SelectTrigger className="h-8 w-52 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.values(THEMES).map((theme) => (
                <SelectItem key={theme.id} value={theme.id}>
                  {theme.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <span className="text-[11px] text-muted-foreground">
            Changes colors without touching the layout.
          </span>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {PRESETS.map((preset) => {
            const compatible = presetCompatible(preset, device, orientation);
            const theme = themeById(preset.themeId);
            return (
              <button
                key={preset.id}
                type="button"
                disabled={disabled || !compatible}
                onClick={() => onApplyPreset(preset)}
                className="group overflow-hidden rounded-lg border bg-card text-left transition hover:border-foreground/40 disabled:cursor-not-allowed disabled:opacity-50"
                title={
                  compatible
                    ? preset.description
                    : `Not available for ${DEVICE_LABEL[device]} in ${orientation}`
                }
              >
                <div
                  className="relative h-28 overflow-hidden"
                  style={{ background: presetSwatch(preset) }}
                >
                  <div
                    aria-hidden
                    className="absolute bottom-0 left-1/2 h-20 w-10 -translate-x-1/2 rounded-t-[10px] border border-white/25 bg-black/35 shadow-2xl transition-transform group-hover:-translate-y-1"
                    style={{ borderColor: `${theme.accent}88` }}
                  />
                  <div className="absolute left-3 top-3 max-w-[70%]">
                    <div
                      className="h-1.5 w-14 rounded-full"
                      style={{ background: theme.fg, opacity: 0.9 }}
                    />
                    <div
                      className="mt-1.5 h-1.5 w-20 rounded-full"
                      style={{ background: theme.fg, opacity: 0.45 }}
                    />
                  </div>
                </div>
                <div className="space-y-1 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold">{preset.name}</span>
                    <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
                      {preset.screens.length} layouts
                    </span>
                  </div>
                  <p className="line-clamp-2 text-[11px] leading-snug text-muted-foreground">
                    {preset.description}
                  </p>
                  <div className="flex flex-wrap gap-1 pt-0.5">
                    {preset.tags?.slice(0, 3).map((tag) => (
                      <span
                        key={tag}
                        className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground"
                      >
                        {tag}
                      </span>
                    ))}
                    {!compatible ? (
                      <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-700 dark:text-amber-300">
                        not for this device
                      </span>
                    ) : null}
                  </div>
                </div>
              </button>
            );
          })}
        </div>

        <div className="flex justify-end">
          <Button type="button" variant="outline" size="sm" onClick={() => onOpenChange(false)}>
            Close
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
