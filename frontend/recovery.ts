import type { Candidate, Choice, Session } from "./setup";

// Never replay removals, credentials or a previous review against a new revision.
export function recoverChoices(
  before: Candidate[],
  after: Candidate[],
  draft: Choice[],
) {
  const old = new Map(before.map((d) => [d.id, d]));
  const fresh = new Map(after.map((d) => [d.id, d]));
  return draft.filter(({ id, fields }) => {
    const a = old.get(id),
      b = fresh.get(id);
    return (
      a &&
      b &&
      !a.selected &&
      !b.selected &&
      !a.drift &&
      !b.drift &&
      a.name === b.name &&
      a.origin === b.origin &&
      a.model === b.model &&
      a.firmware === b.firmware &&
      a.fields.length === b.fields.length &&
      a.fields.every((k) => b.fields.includes(k)) &&
      fields.every((k) => b.fields.includes(k))
    );
  });
}

export function connectionIssue(
  db: Session,
  label: string,
  settings: Record<
    string,
    {
      host: string;
      port: number;
      username: string;
      secret: string;
      certificate: string;
    }
  >,
) {
  if (!/^[\p{L}\p{N}_ -]{1,40}$/u.test(label))
    return [
      "alias",
      "이름에는 문자, 숫자, 공백, - 또는 _만 사용하세요.",
      "Use letters, numbers, spaces, - or _.",
    ];
  if (db.profiles?.some((p) => p.name === label))
    return [
      "alias",
      "이미 사용 중인 이름입니다.",
      "This name is already in use.",
    ];
  for (const [role, s] of Object.entries(settings)) {
    const local = ["localhost", "127.0.0.1", "::1"].includes(s.host);
    if (!/^[a-zA-Z0-9.:-]{1,253}$/.test(s.host) || (db.shadow && !local))
      return [
        role + "host",
        "주소를 확인하세요. 시험 모드에서는 로컬 주소만 사용할 수 있습니다.",
        "Check the host. Shadow mode requires a local address.",
      ];
    if (db.shadow && s.port === 1883)
      return [
        role + "port",
        "시험용 브로커의 별도 포트를 입력하세요.",
        "Use a dedicated port for the test broker.",
      ];
    if ((s.username || s.secret) && !s.username.trim())
      return [role + "user", "사용자 이름을 입력하세요.", "Enter a username."];
    if (s.username && (!s.secret || s.secret.trim() !== s.secret))
      return [
        role + "secret",
        "비밀번호를 앞뒤 공백 없이 입력하세요.",
        "Enter a password without leading or trailing spaces.",
      ];
    if (
      (!local || s.certificate) &&
      !s.certificate.includes("-----BEGIN CERTIFICATE-----")
    )
      return [
        role + "ca",
        "PEM 형식의 CA 인증서를 입력하세요.",
        "Enter a PEM CA certificate.",
      ];
  }
}
