import type { BuiltInElementId, ElementId, ExtraDeviceId, TextElementId } from "./types";

export const BUILT_IN_ELEMENT_IDS: BuiltInElementId[] = [
  "caption",
  "device",
  "deviceSecondary",
];

export const TEXT_ELEMENT_PREFIX = "text:";
export const EXTRA_DEVICE_PREFIX = "device:";

export function isBuiltInElementId(id: ElementId | string): id is BuiltInElementId {
  return (BUILT_IN_ELEMENT_IDS as string[]).includes(id);
}

export function isTextElementId(id: ElementId | string | null | undefined): id is TextElementId {
  return typeof id === "string" && id.startsWith(TEXT_ELEMENT_PREFIX);
}

export function toTextElementId(id: string): TextElementId {
  return `${TEXT_ELEMENT_PREFIX}${id}` as TextElementId;
}

export function textElementKey(id: TextElementId | ElementId): string {
  return isTextElementId(id) ? id.slice(TEXT_ELEMENT_PREFIX.length) : id;
}

/** Extra (third+) device layers use `device:<layerId>` so the standard
 * selection, inspector, and transform paths can address them. */
export function isExtraDeviceId(
  id: ElementId | string | null | undefined,
): id is ExtraDeviceId {
  return (
    typeof id === "string" &&
    id.startsWith(EXTRA_DEVICE_PREFIX) &&
    id.length > EXTRA_DEVICE_PREFIX.length
  );
}

export function toExtraDeviceId(id: string): ExtraDeviceId {
  return `${EXTRA_DEVICE_PREFIX}${id}` as ExtraDeviceId;
}

export function extraDeviceKey(id: ExtraDeviceId | ElementId): string {
  return isExtraDeviceId(id) ? id.slice(EXTRA_DEVICE_PREFIX.length) : id;
}
