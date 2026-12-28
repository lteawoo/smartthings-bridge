import { changes } from "./events.ts";
import { powerOf, overview, fieldKey, modelLabel } from "./capabilities.ts";
import { sample, type Device, type Field } from "./status.ts";
function equal(actual: unknown, expected: unknown) {
  if (actual !== expected)
    throw new Error("Expected " + expected + ", received " + actual);
}
const channel = (value: number, channel?: string): Field => ({
  id: "power",
  value,
  channel,
  status: "current",
  unit: "W",
  at: 1,
});
const device = (...fields: Field[]): Device => ({
  id: "sample",
  name: "Sample",
  model: null,
  fields,
});
const a = channel(3, "1"),
  b = channel(7, "2");
equal(powerOf(device()), undefined);
equal(powerOf(device(channel(0))), 0);
equal(powerOf(device(a, b)), 10);
equal(powerOf(device(channel(11), a, b)), 11);
equal(powerOf(device({ ...a, status: "stale" }, b)), null);
equal(powerOf(device({ ...a, unit: "kWh" })), null);
equal(powerOf(device({ ...channel(11), status: "waiting" }, a, b)), null);
for (const en of [false, true]) {
  const fixtures = sample("dawon", en).devices;
  const wall = fixtures.find((d) => d.kind === "switch")!;
  equal(powerOf(wall), undefined);
  equal(
    overview(wall, en, () => ""),
    en ? "1 of 2 on" : "2개 중 1개 켜짐",
  );
  equal(
    modelLabel(wall, en),
    en ? "Wall switch · Example" : "벽 스위치 · 예시",
  );
  wall.fields[0].status = "offline";
  equal(
    overview(wall, en, () => ""),
    "—",
  );
  for (const d of fixtures)
    equal(new Set(d.fields.map(fieldKey)).size, d.fields.length);
}
const initial = sample("bridge", false);
const next = sample("bridge", true);
equal(changes(next, initial, 123).length, 0);
next.connections[0].status = "offline";
equal(changes(next, initial, 123)[0].status, "offline");
