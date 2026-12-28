import type { Device, Field } from "./status";
const kinds: Record<string, [string, string]> = {
  plug: ["스마트 플러그", "Smart plug"],
  strip: ["멀티탭", "Power strip"],
  switch: ["벽 스위치", "Wall switch"],
  meter: ["전력계", "Power meter"],
};
export const kindLabel = (d: Device, en: boolean) =>
  kinds[d.kind ?? ""]?.[+en] ?? (en ? "Device" : "기기");
export function modelLabel(d: Device, en: boolean) {
  return d.simulated
    ? kindLabel(d, en) + (en ? " · Example" : " · 예시")
    : (d.model?.replace("_", "-") ?? kindLabel(d, en));
}
export const fieldKey = (f: Field) =>
  f.channel != null ? f.channel + ":" + f.id : f.id;
export function powerOf(d: Device) {
  const reports = d.fields.filter((f) => f.id === "power");
  const total = reports.find((f) => f.channel == null);
  const fields = total ? [total] : reports;
  if (!fields.length) return undefined;
  if (
    !fields.every(
      (f) =>
        f.status === "current" &&
        typeof f.value === "number" &&
        Number.isFinite(f.value) &&
        f.unit === "W",
    )
  )
    return null;
  return fields.reduce((a, f) => a + Number(f.value), 0);
}
export function overview(d: Device, en: boolean, read: (f?: Field) => string) {
  const watts = powerOf(d);
  if (watts !== undefined)
    return watts === null ? "—" : Number(watts.toFixed(3)) + " W";
  const channels = d.fields.filter(
    (f) => f.channel != null && ["relay", "switch"].includes(f.id),
  );
  if (channels.length > 1) {
    if (
      !channels.every(
        (f) =>
          f.status === "current" &&
          ["on", "off"].includes(String(f.value).toLowerCase()),
      )
    )
      return "—";
    const on = channels.filter(
      (f) => String(f.value).toLowerCase() === "on",
    ).length;
    return en
      ? on + " of " + channels.length + " on"
      : channels.length + "개 중 " + on + "개 켜짐";
  }
  return read(d.fields[0]);
}
