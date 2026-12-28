import { connectionIssue } from "./recovery";
import { useState } from "react";
import { Server, Plus } from "lucide-react";
import { setup, type Session } from "./setup";
type Props = {
  db: Session;
  bridge: boolean;
  demo: boolean;
  en: boolean;
  finish: (s?: Session, label?: string) => void;
};
export function BrokerForm({ db, bridge, demo, en, finish }: Props) {
  const [error, fail] = useState<string[]>([]),
    [busy, wait] = useState(false);
  const t = (a: string, b: string) => (en ? b : a);
  const roles = bridge ? ["mqtt"] : ["source", "destination"];
  return (
    <form
      className="broker"
      autoComplete="off"
      onInput={() => fail([])}
      onSubmit={async (e) => {
        e.preventDefault();
        if (busy) return;
        const form = new FormData(e.currentTarget);
        const get = (key: string) => String(form.get(key) ?? "");
        const label = get("alias").trim();
        const settings = Object.fromEntries(
          roles.map((role) => [
            role,
            {
              host: get(role + "host").trim(),
              port: Number(get(role + "port")),
              username: get(role + "user"),
              secret: get(role + "secret"),
              certificate: get(role + "ca"),
            },
          ]),
        );

        const issue = connectionIssue(db, label, settings);
        if (issue) {
          fail(issue);
          const field = e.currentTarget.elements.namedItem(
            issue[0],
          ) as HTMLElement;
          field.focus();
          return;
        }
        fail([]);
        wait(true);
        try {
          const next = demo
            ? {
                ...db,
                profiles: [
                  ...(db.profiles ?? []),
                  {
                    name: label,
                    endpoints: roles.map((role) => ({
                      role,
                      port: settings[role].port,
                      tls: false,
                      auth: false,
                    })),
                  },
                ],
              }
            : await setup("create_profile", db, [], [], "", {
                name: label,
                settings,
              });
          finish(next, label);
        } catch (err) {
          fail(
            err instanceof Error && err.message === "stale"
              ? [
                  "form",
                  "설정이 바뀌었습니다. 취소한 뒤 다시 확인하세요.",
                  "Settings changed. Cancel and recheck before retrying.",
                ]
              : [
                  "form",
                  "연결을 저장하지 못했습니다. 인증서와 폴더 쓰기 권한을 확인하세요.",
                  "Could not save. Check the certificate and folder permissions.",
                ],
          );
        } finally {
          wait(false);
        }
      }}
    >
      <h3>
        <Server />
        {t("새 MQTT 연결", "New MQTT connection")}
      </h3>
      <p>
        {demo
          ? t(
              "데모에서는 예시 주소만 사용합니다.",
              "Demo uses sample addresses only.",
            )
          : db.shadow
            ? t(
                "시험 모드에서는 이 컴퓨터의 별도 브로커만 사용하세요. 1883 포트는 사용할 수 없습니다.",
                "Shadow mode requires an isolated local broker on a port other than 1883.",
              )
            : t(
                "외부 브로커에는 CA 인증서가 필요합니다.",
                "Remote brokers require a CA certificate.",
              )}
      </p>
      <label>
        {t("연결 이름", "Connection name")}
        <input
          name="alias"
          aria-invalid={error[0] === "alias"}
          aria-describedby={error[0] === "alias" ? "field-error" : undefined}
          maxLength={40}
          required
          placeholder={t("예: 작업실", "Office")}
        />
        {error[0] === "alias" && (
          <small id="field-error" role="alert" className="drift">
            {error[en ? 2 : 1]}
          </small>
        )}
      </label>
      {roles.map((role, i) => (
        <fieldset key={role}>
          <legend>
            {role === "mqtt"
              ? "MQTT"
              : role === "source"
                ? t("기기 브로커", "Device broker")
                : t("연동 브로커", "Destination broker")}
          </legend>
          <div className="server-row">
            <label>
              {t("주소", "Host")}
              <input
                name={role + "host"}
                aria-invalid={error[0] === role + "host"}
                aria-describedby={
                  error[0] === role + "host" ? "field-error" : undefined
                }
                readOnly={demo}
                defaultValue={db.shadow || demo ? "127.0.0.1" : ""}
                required
              />
              {error[0] === role + "host" && (
                <small id="field-error" role="alert" className="drift">
                  {error[en ? 2 : 1]}
                </small>
              )}
            </label>
            <label>
              {t("포트", "Port")}
              <input
                name={role + "port"}
                aria-invalid={error[0] === role + "port"}
                aria-describedby={
                  error[0] === role + "port" ? "field-error" : undefined
                }
                type="number"
                min={1}
                max={65535}
                defaultValue={db.shadow || demo ? 21883 + i : 8883}
                required
              />
              {error[0] === role + "port" && (
                <small id="field-error" role="alert" className="drift">
                  {error[en ? 2 : 1]}
                </small>
              )}
            </label>
          </div>
          {!demo && (
            <>
              <label>
                {t("사용자 이름", "Username")}
                <input
                  name={role + "user"}
                  aria-invalid={error[0] === role + "user"}
                  aria-describedby={
                    error[0] === role + "user" ? "field-error" : undefined
                  }
                  autoComplete="off"
                />
                {error[0] === role + "user" && (
                  <small id="field-error" role="alert" className="drift">
                    {error[en ? 2 : 1]}
                  </small>
                )}
              </label>
              <label>
                {t("비밀번호", "Password")}
                <input
                  type="password"
                  autoComplete="new-password"
                  name={role + "secret"}
                  aria-invalid={error[0] === role + "secret"}
                  aria-describedby={
                    error[0] === role + "secret" ? "field-error" : undefined
                  }
                />
                {error[0] === role + "secret" && (
                  <small id="field-error" role="alert" className="drift">
                    {error[en ? 2 : 1]}
                  </small>
                )}
              </label>
              <label>
                {t("CA 인증서 (PEM)", "CA certificate (PEM)")}
                <textarea
                  rows={2}
                  name={role + "ca"}
                  aria-invalid={error[0] === role + "ca"}
                  aria-describedby={
                    error[0] === role + "ca" ? "field-error" : undefined
                  }
                />
                {error[0] === role + "ca" && (
                  <small id="field-error" role="alert" className="drift">
                    {error[en ? 2 : 1]}
                  </small>
                )}
              </label>
            </>
          )}
        </fieldset>
      ))}
      {!demo && (
        <p>
          {t(
            "비밀번호는 서버의 별도 파일에 암호화 없이 저장됩니다. 연결을 추가한 뒤 변경 사항을 검토하고 설정을 저장하세요.",
            "Passwords are stored in separate plaintext files on the server. Review and save your configuration to use this connection.",
          )}
        </p>
      )}
      {error[0] === "form" && (
        <div role="alert" className="notice">
          {error[en ? 2 : 1]}
        </div>
      )}
      <div className="wizard-actions">
        <button type="button" disabled={busy} onClick={() => finish()}>
          {t("취소", "Cancel")}
        </button>
        <button type="submit" className="next" disabled={busy}>
          <Plus />
          {t("연결 추가", "Add connection")}
        </button>
      </div>
    </form>
  );
}
