import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  AlertCircle,
  RotateCcw,
  RefreshCw,
  Search,
  LockKeyhole,
  Plus,
  FileCheck2,
  LoaderCircle,
} from "lucide-react";
import { type Snapshot } from "./status";
import {
  type Choice,
  type Candidate,
  type Session,
  fixture,
  setup,
  changeDemo,
} from "./setup";
type Props = {
  doc: Snapshot;
  en: boolean;
  name: (id: string) => string;
  close: () => void;
};
const labels: Record<string, [string, string]> = {
  backup: ["이전 백업", "Previous backup"],
  config: ["설정 파일", "Configuration"],
  inventory: ["기기 목록", "Inventory"],
  tls: ["인증서", "Certificate"],
  ha: ["Home Assistant 설정", "Home Assistant settings"],
  mqtt: ["MQTT 설정", "MQTT settings"],
  input_cap: ["SmartThings 데이터 수신", "SmartThings input capability"],
  source: ["기기 브로커 설정", "Device MQTT settings"],
  destination: ["연동 브로커 설정", "Destination broker settings"],
  source_network: ["기기 브로커 연결", "Device broker connection"],
  destination_network: ["연동 브로커 연결", "Destination broker connection"],
};
function required(d: Candidate, k: string) {
  return (
    d.origin === "mqtt" ||
    (d.origin === "ha" &&
      k === "switch" &&
      d.fields.some((x) => ["level", "hue", "kelvin"].includes(x))) ||
    (d.origin === "ha" && k === "shade" && d.fields.includes("position"))
  );
}
export function Wizard({ doc, en, name, close }: Props) {
  const t = (ko: string, enText: string) => (en ? enText : ko);
  const bridge = doc.product === "bridge";
  const [start] = useState(() => fixture(doc.product, en));
  const [db, set] = useState<Session | null>(null),
    [previous, remember] = useState(start);
  const [step, move] = useState(0),
    [choices, choose] = useState<Choice[]>([]),
    [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [search, find] = useState("");
  const panel = useRef<HTMLDivElement>(null);
  const locked = useRef(false);
  const demo = doc.demo || location.protocol === "file:";
  const rows = db?.devices ?? [];
  const checks = db?.checks ?? [];
  const chosen = rows.filter((d) => choices.some((c) => c.id === d.id));
  const visible = rows.filter((d) =>
    (d.name + " " + (d.model ?? ""))
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
  const headings = [
    t("연결 준비", "Check setup"),
    t("기기 선택", "Choose devices"),
    t("변경 사항", "Review changes"),
  ];
  const source = (d: Candidate) =>
    d.origin === "st"
      ? "SmartThings → Home Assistant"
      : d.origin === "ha"
        ? "Home Assistant → SmartThings"
        : (d.model?.replace("_", "-") ?? "MQTT");
  function go(i: number) {
    move(i);
    fail("");
    panel.current?.closest(".sheet")?.scrollTo(0, 0);
  }
  async function run(action: "load" | "review" | "apply" | "restore") {
    if (locked.current) return;
    locked.current = true;
    wait(true);
    fail("");
    try {
      const r = demo
        ? action === "load"
          ? (db ?? start)
          : changeDemo(db!, action, choices, previous)
        : await (action === "load"
            ? setup()
            : setup(action, db!, action === "restore" ? [] : choices));
      if (!r.enabled && action !== "load") throw Error("stale");
      if (action === "apply" && db) remember(db);
      set(r);
      if (action === "load") {
        choose([]);
        find("");
        go(0);
      } else if (action === "review") go(2);
      else {
        choose([]);
        go(action === "apply" ? 3 : 5);
      }
    } catch (e) {
      fail(e instanceof Error ? e.message : "invalid");
    } finally {
      locked.current = false;
      wait(false);
    }
  }
  useEffect(() => {
    void run("load");
  }, []);
  const blocked = checks.some((c) => c.status === "error");
  const canAdd = rows.some((d) => !d.selected);
  const isNew = (c: Session["checks"][number]) =>
    !bridge && c.id === "config" && c.status === "warning";
  const warnings = checks.filter((c) => c.status === "warning" && !isNew(c));
  function toggle(d: Candidate, k?: string) {
    const before = choices.find((c) => c.id === d.id);
    const others = choices.filter((c) => c.id !== d.id);
    const keys =
      k && ["hue", "saturation"].includes(k) ? ["hue", "saturation"] : [k];
    const fields =
      k && before
        ? d.fields.filter((x) =>
            keys.includes(x)
              ? !before.fields.includes(k)
              : before.fields.includes(x),
          )
        : before
          ? []
          : d.fields;
    choose(fields.length ? [...others, { id: d.id, fields }] : others);
  }
  const message =
    error === "stale" || error === "review_required"
      ? t(
          "설정이 바뀌었거나 검토 시간이 지났습니다. 다시 확인하세요.",
          "Settings changed or the review expired. Reload before continuing.",
        )
      : t(
          "변경 사항을 확인할 수 없습니다. 설정을 다시 불러오세요.",
          "Could not verify the result. Reload the configuration.",
        );
  return (
    <div className="setup" ref={panel} aria-busy={busy}>
      {demo && (
        <div className="demo-note">
          <LockKeyhole />
          {t(
            "데모입니다. 설정 파일은 바뀌지 않습니다.",
            "Demo only. No files will change.",
          )}
        </div>
      )}
      {error && (
        <div role="alert" className="notice">
          {message}
          <button className="quiet" onClick={() => run("load")}>
            {t("다시 확인", "Reload")}
          </button>
        </div>
      )}
      {!db && busy && (
        <div className="empty">
          <LoaderCircle />
          {t("설정 확인 중", "Checking configuration")}
        </div>
      )}
      {db && !db.enabled && (
        <>
          <h3>
            <LockKeyhole />
            {t("현재는 설정을 볼 수만 있습니다", "Read-only dashboard")}
          </h3>
          <p>
            {t(
              "설정을 바꾸려면 이 컴퓨터에서 설정 파일과 기기 목록을 지정해 관리 화면을 다시 실행하세요.",
              "Restart the dashboard on this computer with your config and inventory files to enable setup.",
            )}
          </p>
          <code>
            {bridge ? "capbridge" : "dawon2mqtt"} dashboard --setup-config
            local/config.json --inventory local/inventory.json
          </code>
          <p>
            {bridge
              ? t(
                  "처음이라면 capbridge init으로 설정 파일을 먼저 만드세요.",
                  "For a new installation, run capbridge init first.",
                )
              : t(
                  "처음 설정할 때는 기기 목록에 두 브로커의 연결 정보도 입력하세요.",
                  "For a new installation, include both MQTT endpoints in the inventory.",
                )}
          </p>
        </>
      )}
      {db?.enabled && (
        <>
          {step < 3 && (
            <ol className="steps">
              {headings.map((x, i) => (
                <li
                  key={i}
                  aria-current={i === step ? "step" : undefined}
                  className={i < step ? "done" : ""}
                >
                  <i>{i < step ? <Check /> : i + 1}</i>
                  {x}
                </li>
              ))}
            </ol>
          )}
          {step === 0 && (
            <>
              <div className="section-label">
                <h3>{t("설정 점검", "Configuration checks")}</h3>
                <button
                  className="quiet"
                  disabled={busy}
                  onClick={() => run("load")}
                >
                  <RefreshCw />
                  {t("다시 확인", "Recheck")}
                </button>
              </div>
              {checks.map((c) => (
                <div className="detail" key={c.id}>
                  {labels[c.id] ? t(...labels[c.id]) : name(c.id)}
                  {isNew(c) ? (
                    <span className="pill">
                      <Plus />
                      {t("새 파일", "New file")}
                    </span>
                  ) : (
                    <span
                      className={
                        "pill " + (c.status === "ok" ? "current" : "error")
                      }
                    >
                      {c.status === "ok" ? <Check /> : <AlertCircle />}
                      {c.status === "error"
                        ? t("수정 필요", "Error")
                        : c.status === "warning"
                          ? t("확인 필요", "Review")
                          : t("정상", "OK")}
                    </span>
                  )}
                </div>
              ))}
              <p>
                {t(
                  "설정 파일과 기기 목록을 검사합니다. 실제 수신 여부는 연결 진단에서 확인하세요.",
                  "These checks validate the configuration. Open Diagnostics to check live reports.",
                )}
              </p>
              {blocked && (
                <div className="notice">
                  {t(
                    "파일 경로, 읽기 권한과 형식을 확인하세요.",
                    "Check paths, read permissions and file formats.",
                  )}
                </div>
              )}
              <div className="summary-line">
                <b>{t("추가할 수 있는 기기", "Available devices")}</b>
                <strong>{rows.filter((d) => !d.selected).length}</strong>
              </div>
              {!canAdd && (
                <p>
                  {t(
                    "추가할 기기가 없습니다. 기기 목록을 갱신하고 다시 확인하세요.",
                    "No new devices. Refresh the inventory and check again.",
                  )}
                </p>
              )}
            </>
          )}
          {step === 1 && (
            <>
              <label className="search">
                <Search />
                <input
                  type="search"
                  aria-label={t("기기 검색", "Find device")}
                  placeholder={t(
                    "기기 이름 또는 모델 검색",
                    "Search by name or model",
                  )}
                  value={search}
                  onChange={(e) => find(e.target.value)}
                />
              </label>
              <p>
                {bridge
                  ? t(
                      "공유할 정보를 선택하세요. 새 기기는 제어할 수 없습니다.",
                      "Choose the fields to share. New devices have controls disabled.",
                    )
                  : t(
                      "선택한 기기의 상태와 측정값을 받습니다. 전원이나 데이터 전송 주기는 바뀌지 않습니다.",
                      "Receive readings only. Power and reporting intervals stay unchanged.",
                    )}
              </p>
              {!visible.length && (
                <p>{t("검색 결과가 없습니다.", "No matches.")}</p>
              )}
              {visible.map((d) => {
                const current = choices.find((c) => c.id === d.id);
                return (
                  <div className="candidate" key={d.id}>
                    <label>
                      <input
                        type="checkbox"
                        disabled={d.selected}
                        checked={d.selected || !!current}
                        onChange={() => toggle(d)}
                      />
                      <span>
                        <b>{d.name}</b>
                        <small>{source(d)}</small>
                      </span>
                      {d.selected ? (
                        <small>{t("등록됨", "Added")}</small>
                      ) : current ? (
                        <CheckCircle2 />
                      ) : (
                        <Plus />
                      )}
                    </label>
                    {current && (
                      <div className="chips">
                        {d.fields.map((k) => (
                          <button
                            key={k}
                            disabled={required(d, k)}
                            aria-pressed={current.fields.includes(k)}
                            onClick={() => toggle(d, k)}
                          >
                            {required(d, k) ? (
                              <LockKeyhole />
                            ) : current.fields.includes(k) ? (
                              <Check />
                            ) : (
                              <Plus />
                            )}
                            {name(k)}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </>
          )}
          {step === 2 && (
            <>
              <h3>
                <FileCheck2 />
                {t("추가할 기기", "Devices to add")} · {chosen.length}
              </h3>
              {chosen.map((d) => (
                <div className="review-item" key={d.id}>
                  <b>{d.name}</b>
                  <small>{source(d)}</small>
                  <span>
                    {choices
                      .find((c) => c.id === d.id)
                      ?.fields.map(name)
                      .join(" · ")}
                  </span>
                </div>
              ))}
              {warnings.length > 0 && (
                <div className="notice">
                  {t("확인 필요", "Review")} ·{" "}
                  {warnings
                    .map((c) =>
                      labels[c.id] ? t(...labels[c.id]) : name(c.id),
                    )
                    .join(", ")}
                </div>
              )}
              <p>
                {checks.some(isNew)
                  ? t(
                      "새 설정 파일을 만듭니다. 처음 저장한 설정을 되돌리면 이 파일도 삭제됩니다.",
                      "This creates a new file. Undoing the first save removes it.",
                    )
                  : t(
                      "기존 설정을 백업한 뒤 새 기기를 추가합니다. 이미 등록된 기기와 제어 권한은 그대로 유지됩니다.",
                      "The current configuration will be backed up. Existing devices and permissions stay unchanged.",
                    )}
              </p>
              {db.can_restore && (
                <p>
                  {t(
                    "지금 저장하면 이전 백업을 덮어씁니다.",
                    "Saving replaces the previous backup.",
                  )}
                </p>
              )}
            </>
          )}
          {step === 4 && (
            <>
              <h3>
                <RotateCcw />
                {t(
                  "이전 설정으로 되돌릴까요?",
                  "Restore the previous configuration?",
                )}
              </h3>
              <p>
                {t(
                  "마지막으로 추가한 기기를 목록에서 제거합니다. 기기 전원은 바뀌지 않습니다." +
                    (!bridge && !demo
                      ? " 처음 만든 설정 파일은 삭제될 수 있습니다."
                      : ""),
                  "This removes the latest additions. Device power will not change." +
                    (!bridge && !demo
                      ? " Undoing a first save may remove the new file."
                      : ""),
                )}
              </p>
            </>
          )}
          {(step === 3 || step === 5) && (
            <div className="result" role="status">
              <CheckCircle2 />
              <h3>
                {step === 3
                  ? t("설정을 저장했습니다", "Configuration saved")
                  : t("이전 설정으로 되돌렸습니다", "Configuration restored")}
              </h3>
              <p>
                {demo
                  ? t("데모에서만 반영했습니다.", "Only this demo was updated.")
                  : bridge
                    ? t(
                        "브릿지를 다시 시작하면 반영됩니다. SmartThings 규칙과 드라이버는 별도로 확인하세요.",
                        "Restart the bridge to load the file. Review SmartThings rules and drivers separately.",
                      )
                    : t(
                        "수집기를 다시 시작하면 새 설정이 적용됩니다. 저장해 둔 수집 기록이 있다면 기기 목록도 확인하세요.",
                        "Restart the collector to load the file. Check that any saved checkpoint matches your device list.",
                      )}
              </p>
            </div>
          )}
          <div className="wizard-actions">
            {step === 0 || step === 3
              ? db.can_restore && (
                  <button disabled={busy} onClick={() => go(4)}>
                    <RotateCcw />
                    {t("되돌리기", "Restore")}
                  </button>
                )
              : step !== 5 && (
                  <button
                    disabled={busy}
                    onClick={() => go(step === 4 ? 0 : step - 1)}
                  >
                    <ArrowLeft />
                    {step === 4 ? t("취소", "Cancel") : t("이전", "Back")}
                  </button>
                )}
            <button
              className="next"
              disabled={
                busy ||
                !!error ||
                (step === 0 && (blocked || !canAdd)) ||
                (step === 1 && !choices.length)
              }
              onClick={() => {
                if (step === 0) go(1);
                else if (step === 1) run("review");
                else if (step === 2) run("apply");
                else if (step === 4) run("restore");
                else close();
              }}
            >
              {busy
                ? t("확인 중", "Checking")
                : [
                    t("기기 선택", "Choose devices"),
                    t("검토", "Review") + " (" + choices.length + ")",
                    t("설정 저장", "Save"),
                    t("완료", "Done"),
                    t("되돌리기", "Restore"),
                    t("완료", "Done"),
                  ][step]}
              {step < 2 ? <ArrowRight /> : <Check />}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
