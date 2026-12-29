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

import { recoverChoices, connectionIssue } from "./recovery.ts";
import { fixture } from "./setup.ts";
for (const product of ["bridge", "dawon"] as const) {
  const session = fixture(product, true);
  const rows = session.devices;
  const row = rows.find((d) => !d.selected)!;
  const draft = [{ id: row.id, fields: row.fields }];
  equal(recoverChoices(rows, rows, draft).length, 1);
  for (const changed of [
    { name: "Other" },
    { selected: true },
    { fields: [] },
    { firmware: "new" },
  ]) {
    equal(recoverChoices(rows, [{ ...row, ...changed }], draft).length, 0);
  }
  equal(recoverChoices(rows, [], draft).length, 0);
  const endpoint = {
    host: "localhost",
    port: 21883,
    username: "",
    secret: "",
    certificate: "",
  };
  const check = (changes: Partial<typeof endpoint>) =>
    connectionIssue({ ...session, shadow: false }, "Example", {
      mqtt: { ...endpoint, ...changes },
    })?.[0];
  equal(check({}), undefined);
  equal(check({ username: "user" }), "mqttsecret");
  equal(check({ secret: "example" }), "mqttuser");
  equal(check({ host: "example.invalid" }), "mqttca");
  equal(
    connectionIssue({ ...session, shadow: true }, "Example", {
      mqtt: { ...endpoint, port: 1883 },
    })?.[0],
    "mqttport",
  );
}

import { latestField, reportTime } from "./status.ts";
const earlier = { ...channel(0), at: 40, status: "stale" as const };
const recent = { ...channel(0), at: 100 };
equal(latestField(device(earlier, recent))?.at, 100);
equal(latestField(device(recent, earlier))?.at, 100);
equal(latestField(device({ ...earlier, at: null })), undefined);
equal(reportTime(null), "—");
equal(reportTime(NaN), "—");
equal(
  reportTime(new Date(2026, 0, 2, 3, 4, 5).getTime() / 1000),
  "01/02 03:04:05",
);

import { latestReceipt, coverage } from "./status.ts";
equal(latestReceipt(device(recent), true), undefined);
equal(latestReceipt(device(recent), false)?.at, 100);
equal(
  latestReceipt(
    device({ ...recent, received_at: 102 }, { ...earlier, received_at: 105 }),
    true,
  )?.at,
  105,
);
equal(coverage({ covered_s: 0, skipped_s: 0 }), null);
equal(coverage({ covered_s: 0, skipped_s: 600 }), 0);
equal(coverage({ covered_s: 60, skipped_s: 180 }), 25);
equal(coverage({ covered_s: 100 }), null);
