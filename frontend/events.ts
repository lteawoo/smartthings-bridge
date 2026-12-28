import { state, type Snapshot, type Status } from "./status.ts";
export type Entry = { at: number; id: string; device: boolean; status: Status };
export function changes(
  current: Snapshot,
  prior: Snapshot | undefined,
  at: number,
): Entry[] {
  if (prior?.product !== current.product) prior = undefined;
  const before = new Map(prior?.devices.map((d) => [d.id, state(d)]));
  return [
    ...current.connections
      .filter(
        (c) =>
          prior?.connections.find((p) => p.id === c.id)?.status !== c.status,
      )
      .map((c) => ({ at, id: c.id, device: false, status: c.status })),
    ...current.devices
      .filter((d) => before.get(d.id) !== state(d))
      .map((d) => ({ at, id: d.id, device: true, status: state(d) })),
  ];
}
