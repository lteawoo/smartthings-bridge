export type Status =
  | "current"
  | "stale"
  | "offline"
  | "disabled"
  | "error"
  | "waiting";
export type Field = {
  id: string;
  channel?: string;
  status: Status;
  unit: string | null;
  value: string | number | null;
  at: number | null;
  received_at?: number | null;
  time_basis?: "edge_event" | "source" | null;
  writable?: boolean;
};
export type Device = {
  id: string;
  name: string;
  model: string | null;
  fields: Field[];
  kind?: string;
  simulated?: boolean;
  origin?: string;
  protected?: boolean;
  firmware?: string | null;
  ttl?: number;
  model_conflict?: boolean;
  meter?: Partial<
    Record<
      | "estimated_kwh"
      | "covered_s"
      | "skipped_s"
      | "max_s"
      | "p95_s"
      | "samples",
      number | null
    >
  >;
};
export type Product = "bridge" | "dawon";
export type Snapshot = {
  schema: 1;
  mode?: "shadow" | "active" | null;
  counts?: Record<string, number | null>;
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
    now = Date.UTC(2026, 0, 1, 5, 32, 10) / 1000;
  const devices: Device[] = (b ? names : sockets).map((n, i) => {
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
      ...(b
        ? {
            received_at: now - (i === 2 && status === "current" ? 14 : age) + 1,
            time_basis: i === 5 ? ("source" as const) : ("edge_event" as const),
          }
        : {}),
      at: now - (i === 2 && status === "current" ? 14 : age),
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
      ...(b
        ? { origin: i === 5 ? "ha" : "st", protected: i === 0 }
        : {
            kind: "plug",
            firmware: i % 2 ? "1.01.24" : "2.01.58",
            ttl: 600,
            meter: {
              samples: 82,
              max_s: i === 2 ? 973 : 48,
              p95_s: 34,
              covered_s: 2360,
              skipped_s: i === 2 ? 973 : 0,
              estimated_kwh: [
                0.091,
                0.008,
                null,
                0.012,
                0,
                0.024,
                0.005,
                0.027,
              ][i],
            },
          }),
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
  if (!b) {
    const reading = (
      id: string,
      value: string | number,
      unit: string | null,
      channel?: string,
    ): Field => ({ id, value, unit, channel, status: "current", at: now - 7 });
    const relay = (i: number) =>
      reading("relay", i % 2 === 1 ? "ON" : "OFF", null, String(i));
    const example = (
      kind: string,
      ko: string,
      english: string,
      fields: Field[],
    ): Device => ({
      id: "demo_" + kind,
      kind,
      simulated: true,
      name: en ? english : ko,
      fields,
      model: null,
    });
    devices.push(
      example("strip", "책상 멀티탭", "Desk strip", [
        reading("power", 21.2, "W"),
        ...[1, 2, 3, 4].map(relay),
      ]),
      example("switch", "복도 스위치", "Hall switch", [relay(1), relay(2)]),
      example("meter", "창고 전력계", "Storage meter", [
        reading("power", 8.6, "W"),
        reading("voltage", 221, "V"),
        reading("current", 0.04, "A"),
        reading("factor", 97, "%"),
      ]),
    );
  }
  return {
    schema: 1,
    product,
    mode: b ? "shadow" : null,
    counts: b
      ? { counter_drops: 0, check_errors: 0, denied: 0 }
      : {
          accepted: 836,
          ignored: 3,
          malformed: 0,
          old: 1,
          output_error: 0,
          model_conflict: 0,
          unclassified_energy: 12,
        },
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
const examples = new Map([
  ["Desk outlet", "책상 콘센트"],
  ["Reading lamp", "독서등"],
  ["Climate sensor", "온습도계"],
  ["Plug 1", "플러그 1"],
  ["Plug 2", "플러그 2"],
  ["Power strip", "책상 멀티탭"],
  ["Wall switch", "복도 스위치"],
  ["Power meter", "창고 전력계"],
]);
export const exampleName = (name: string, en: boolean) =>
  en ? name : (examples.get(name) ?? name);

export function latestField(d: Device) {
  return d.fields.reduce<Field | undefined>(
    (last, f) =>
      f.at != null &&
      Number.isFinite(f.at) &&
      f.at >= 0 &&
      (last?.at == null || f.at > last.at)
        ? f
        : last,
    undefined,
  );
}

export function reportTime(at: number | null | undefined) {
  if (at == null || !Number.isFinite(at) || at < 0) return "—";
  const date = new Date(at * 1000);
  if (Number.isNaN(+date)) return "—";
  const pad = (n: number) => String(n).padStart(2, "0");
  return (
    pad(date.getMonth() + 1) +
    "/" +
    pad(date.getDate()) +
    " " +
    [date.getHours(), date.getMinutes(), date.getSeconds()].map(pad).join(":")
  );
}

export function latestReceipt(d: Device, bridge: boolean) {
  if (!bridge) return latestField(d);
  return latestField({
    ...d,
    fields: d.fields.map((f) => ({ ...f, at: f.received_at ?? null })),
  });
}
export function coverage(m: Device["meter"]) {
  const used = m?.covered_s,
    gaps = m?.skipped_s;
  if (
    used == null ||
    gaps == null ||
    used < 0 ||
    gaps < 0 ||
    !Number.isFinite(used + gaps) ||
    used + gaps === 0
  )
    return null;
  return (100 * used) / (used + gaps);
}
