export type Status =
  "current" | "stale" | "offline" | "disabled" | "error" | "waiting";
export type Field = {
  id: string;
  status: Status;
  unit: string | null;
  value: string | number | null;
  at: number | null;
};
export type Device = {
  id: string;
  name: string;
  model: string | null;
  fields: Field[];
};
export type Product = "bridge" | "dawon";
export type Snapshot = {
  schema: 1;
  product: Product;
  demo: boolean;
  updated_at: number | null;
  stale: boolean;
  connections: { id: string; status: Status }[];
  devices: Device[];
};
export const states: Status[] = [
  "error",
  "offline",
  "stale",
  "waiting",
  "current",
  "disabled",
];
export function state(d: Device): Status {
  return states.find((s) => d.fields.some((f) => f.status === s)) ?? "waiting";
}
const names = [
  ["작업실 콘센트", "Studio plug"],
  ["거실 조명", "Living room light"],
  ["침실 블라인드", "Bedroom blind"],
  ["서재 온습도계", "Study sensor"],
  ["주방 콘센트", "Kitchen plug"],
  ["현관 센서", "Door sensor"],
  ["테이블 조명", "Table light"],
  ["발코니 센서", "Balcony sensor"],
];
const sockets = [
  ["작업실 PC", "Studio PC"],
  ["거실 스탠드", "Floor lamp"],
  ["3D 프린터", "3D printer"],
  ["공기청정기", "Air purifier"],
  ["커피 머신", "Coffee maker"],
  ["로봇청소기", "Vacuum dock"],
  ["책상 조명", "Desk lamp"],
  ["서재 모니터", "Study monitor"],
];
export function sample(product: Product, en: boolean): Snapshot {
  const b = product === "bridge",
    now = Math.floor(Date.now() / 1000);
  const devices = (b ? names : sockets).map((n, i) => {
    const age = [4, 12, 973, 22, 8, 31, 9, 14][i];
    const measure = (
      id: string,
      value: string | number,
      unit: string | null = null,
      status: Status = "current",
    ): Field => ({
      id,
      value: status === "current" ? value : null,
      unit,
      status,
      at: now - age,
    });
    const field = measure(
      "power",
      [142.8, 12.4, 0, 19.1, 0, 36, 7.5, 42.6][i],
      "W",
      i === 2 ? "stale" : "current",
    );
    const types = [
      [measure("switch", "on"), field],
      [measure("level", 75, "%"), measure("switch", "on")],
      [measure("position", 35, "%", "stale"), measure("shade", "open")],
      [measure("temperature", 22.6, "°C"), measure("humidity", 47, "%")],
      [field, measure("switch", "off")],
      [measure("contact", "closed"), measure("battery", 91, "%")],
      [measure("level", 35, "%"), measure("switch", "on")],
      [measure("temperature", 17.5, "°C"), measure("humidity", 51, "%")],
    ];
    return {
      id: "fixture-" + i,
      name: n[+en],
      model: b ? null : i % 2 ? "B540-W" : "B530-W",
      fields: b
        ? types[i]
        : [
            field,
            measure("relay", i === 4 ? "OFF" : "ON"),
            measure("voltage", 220 + (i % 3), "V"),
          ],
    };
  });
  return {
    schema: 1,
    product,
    demo: true,
    updated_at: now,
    stale: false,
    connections: (b ? ["hub", "mqtt", "ha"] : ["source", "destination"]).map(
      (id) => ({ id, status: "current" }),
    ),
    devices,
  };
}
export async function loadStatus({
  signal,
}: {
  signal: AbortSignal;
}): Promise<Snapshot> {
  const response = await fetch("/api/v1/status", {
    cache: "no-store",
    signal: AbortSignal.any([signal, AbortSignal.timeout(4500)]),
  });
  if (!response.ok) throw Error("status");
  const v = await response.json();
  if (
    v.schema !== 1 ||
    !["dawon", "bridge"].includes(v.product) ||
    !Array.isArray(v.devices) ||
    !Array.isArray(v.connections) ||
    v.devices.some(
      (d: Device) =>
        !Array.isArray(d.fields) ||
        d.fields.some((f) => !states.includes(f.status)),
    )
  )
    throw Error("schema");
  return v;
}
