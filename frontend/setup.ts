import { type Snapshot, type Product } from "./status";
export type Candidate = {
  id: string;
  name: string;
  origin: "ha" | "st" | "mqtt";
  model: string | null;
  fields: string[];
  selected: boolean;
  drift?: "missing" | "changed" | null;
  firmware?: string | null;
};
export type Choice = Pick<Candidate, "id" | "fields">;
export type Session = {
  enabled: boolean;
  shadow?: boolean;
  unsupported?: number;
  profiles?: {
    name: string;
    endpoints: { role: string; port: number; auth: boolean; tls: boolean }[];
  }[];
  plan?: {
    total: number;
    entities: number;
    bindings?: number;
    retired?: number;
  };
  token: string;
  revision: string;
  can_restore: boolean;
  checks: { id: string; status: "ok" | "error" | "warning" }[];
  devices: Candidate[];
};
type Action = "create_profile" | "review" | "apply" | "restore";
export async function setup(
  action?: Action,
  current?: Session,
  devices: Choice[] = [],
  remove: string[] = [],
  profile = "",
  preset?: Record<string, unknown>,
): Promise<Session> {
  const res = await fetch("/api/v1/setup", {
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(12000),
    ...(action && current
      ? {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Setup-Token": current.token,
          },
          body: JSON.stringify(
            preset
              ? { action, revision: current.revision, ...preset }
              : {
                  action,
                  revision: current.revision,
                  devices,
                  remove,
                  profile,
                },
          ),
        }
      : {}),
  });
  const s = await res.json();
  if (!res.ok)
    throw new Error(res.status === 409 ? "stale" : (s.error ?? "invalid"));
  if (
    typeof s.enabled !== "boolean" ||
    (s.enabled &&
      (!s.token ||
        !s.revision ||
        !Array.isArray(s.checks) ||
        !Array.isArray(s.devices)))
  )
    throw new Error("invalid");
  return s;
}
export function fixture(product: Product, en: boolean): Session {
  const b = product === "bridge";
  const demo: Candidate[] = b
    ? [
        {
          id: "sensor",
          name: en ? "Study sensor" : "서재 온습도계",
          origin: "ha",
          model: null,
          fields: ["temperature", "humidity"],
          selected: false,
        },
        {
          id: "lamp",
          name: en ? "Desk lamp" : "책상 조명",
          origin: "ha",
          model: null,
          fields: ["switch", "level", "kelvin"],
          selected: false,
        },
        {
          id: "socket",
          name: en ? "Office plug" : "사무실 콘센트",
          origin: "st",
          model: null,
          fields: ["switch", "power", "energy"],
          selected: false,
        },
        {
          id: "hall",
          name: en ? "Hall sensor" : "복도 센서",
          origin: "st",
          model: null,
          fields: ["motion", "battery"],
          selected: true,
        },
      ]
    : ["B530-W", "B540-W"].map((model, i) => ({
        id: "plug" + i,
        name: i
          ? en
            ? "Workstation"
            : "작업실 PC"
          : en
            ? "Desk lamp"
            : "책상 조명",
        origin: "mqtt",
        model,
        fields: ["relay", "power", "voltage", "current", "factor"],
        selected: false,
      }));
  if (!b)
    demo.push({
      id: "exampleSwitch",
      name: en ? "Entry switch" : "현관 스위치",
      model: en ? "2 channels · Example" : "2구 · 예시",
      origin: "mqtt",
      selected: false,
      fields: ["1:relay", "2:relay"],
    });
  return {
    enabled: true,
    token: "",
    revision: "demo",
    profiles: [
      {
        name: en ? "Local test" : "로컬 테스트",
        endpoints: (b ? ["mqtt"] : ["source", "destination"]).map(
          (role, i) => ({ role, port: 21883 + i, auth: false, tls: false }),
        ),
      },
    ],
    can_restore: false,
    devices: demo,
    checks: (b
      ? ["config", "inventory", "tls", "ha", "mqtt", "input_cap"]
      : ["config", "inventory", "source", "destination"]
    ).map((id) => ({ id, status: id === "input_cap" ? "warning" : "ok" })),
  };
}
export function changeDemo(
  s: Session,
  action: Action,
  choices: Choice[],
  original: Session,
  remove: string[] = [],
): Session {
  if (action === "restore") return original;
  if (action === "review") return s;
  return {
    ...s,
    can_restore: true,
    devices: s.devices.map((d) =>
      remove.includes(d.id)
        ? { ...d, selected: false }
        : choices.some((c) => c.id === d.id)
          ? { ...d, selected: true }
          : d,
    ),
  };
}
export function safeReport(doc: Snapshot) {
  const counts: Record<string, number> = {};
  for (const k of [
    "check_errors",
    "counter_drops",
    "denied",
    "accepted",
    "ignored",
    "malformed",
    "output_error",
    "model_conflict",
    "unclassified_energy",
    "old",
  ]) {
    const n = doc.counts?.[k];
    if (typeof n === "number" && Number.isSafeInteger(n) && n >= 0)
      counts[k] = n;
  }
  const known = ["current", "waiting", "offline", "stale", "error", "disabled"];
  return JSON.stringify(
    {
      schema: 1,
      product: doc.product,
      mode: doc.demo ? "demo" : "local",
      stale: !!doc.stale,
      devices: doc.devices.length,
      connections: doc.connections
        .filter((c) =>
          ["source", "destination", "ha", "mqtt", "hub"].includes(c.id),
        )
        .map((c) => ({
          id: c.id,
          status: known.includes(c.status) ? c.status : "unknown",
        })),
      fields: Object.fromEntries(
        known.map((s) => [
          s,
          doc.devices.reduce(
            (a, d) => a + d.fields.filter((f) => f.status === s).length,
            0,
          ),
        ]),
      ),
      counts,
    },
    null,
    2,
  );
}
