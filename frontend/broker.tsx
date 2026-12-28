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
  const [error, fail] = useState(false),
    [busy, wait] = useState(false);
  const t = (a: string, b: string) => (en ? b : a);
  const roles = bridge ? ["mqtt"] : ["source", "destination"];
  return (
    <form
      className="broker"
      autoComplete="off"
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
        fail(false);
        wait(true);
        try {
          if (!label || db.profiles?.some((p) => p.name === label))
            throw Error();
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
        } catch {
          fail(true);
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
          maxLength={40}
          required
          placeholder={t("예: 작업실", "Office")}
        />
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
                readOnly={demo}
                defaultValue={db.shadow || demo ? "127.0.0.1" : ""}
                required
              />
            </label>
            <label>
              {t("포트", "Port")}
              <input
                name={role + "port"}
                type="number"
                min={1}
                max={65535}
                defaultValue={db.shadow || demo ? 21883 + i : 8883}
                required
              />
            </label>
          </div>
          {!demo && (
            <>
              <label>
                {t("사용자 이름", "Username")}
                <input name={role + "user"} autoComplete="off" />
              </label>
              <label>
                {t("비밀번호", "Password")}
                <input
                  type="password"
                  autoComplete="new-password"
                  name={role + "secret"}
                />
              </label>
              <label>
                {t("CA 인증서 (PEM)", "CA certificate (PEM)")}
                <textarea rows={2} name={role + "ca"} />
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
      {error && (
        <div role="alert" className="notice">
          {t(
            "다른 이름을 사용하거나 주소, 계정, 인증서를 확인하세요. 설정이 바뀌었다면 다시 불러오세요.",
            "Check the name, address, account and certificate. Reload if the configuration changed.",
          )}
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
