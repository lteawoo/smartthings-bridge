import { recoverChoices } from "./recovery";
import { BrokerForm } from "./broker";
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
  profiles: ["MQTT 연결 설정", "Broker profiles"],
  directory: ["설정 폴더 쓰기 권한", "Folder permissions"],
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
  const [remove, detach] = useState<string[]>([]),
    [profile, selectProfile] = useState("");
  const [recovered, report] = useState("");
  const [editing, editor] = useState(false);
  const rows = db?.devices ?? [];
  const baseline = rows.filter((d) => d.selected).length;
  const count = choices.length + remove.length + (profile ? 1 : 0);
  const chosenProfile = db?.profiles?.find((p) => p.name === profile);
  const detached = rows.filter((d) => remove.includes(d.id));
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
          : changeDemo(db!, action, choices, previous, remove)
        : await (action === "load"
            ? setup()
            : setup(
                action,
                db!,
                action === "restore" ? [] : choices,
                action === "restore" ? [] : remove,
                action === "restore" ? "" : profile,
              ));
      if (!r.enabled && action !== "load") throw Error("stale");
      if (action === "apply" && db) remember(db);
      set(r);
      if (action === "load") {
        const kept = r.enabled ? recoverChoices(rows, r.devices, choices) : [];
        choose(kept);
        report(
          count
            ? t(
                "선택 유지 " +
                  kept.length +
                  "개 · 다시 선택할 항목 " +
                  (count - kept.length) +
                  "개",
                kept.length +
                  " kept · " +
                  (count - kept.length) +
                  " to recheck",
              )
            : "",
        );
        find("");
        detach([]);
        selectProfile("");
        go(0);
      } else if (action === "review") go(2);
      else {
        choose([]);
        detach([]);
        selectProfile("");
        go(action === "apply" ? 3 : 5);
      }
    } catch (e) {
      fail(e instanceof Error ? e.message : "invalid");
      panel.current?.closest(".sheet")?.scrollTo(0, 0);
    } finally {
      locked.current = false;
      wait(false);
    }
  }
  useEffect(() => {
    void run("load");
  }, []);
  useEffect(() => {
    if (
      demo ||
      !db?.enabled ||
      step !== 0 ||
      profile ||
      busy ||
      error ||
      editing ||
      count > 0
    )
      return;
    let stopped = false;
    const timer = window.setInterval(async () => {
      if (document.hidden || locked.current) return;
      try {
        const latest = await setup();
        if (
          !stopped &&
          !locked.current &&
          (latest.revision !== db.revision ||
            latest.token !== db.token ||
            !latest.enabled)
        )
          set(latest);
      } catch {
        if (!stopped && !locked.current) fail("refresh");
      }
    }, 15000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [demo, db, step, profile, busy, error, editing, count]);
  const blocked = checks.some(
    (c) =>
      c.status === "error" &&
      !(profile && ["source", "destination"].includes(c.id)),
  );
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
  const help: Record<string, [string, string]> = {
    config: [
      "설정 파일 경로와 JSON 형식을 확인하세요.",
      "Check the configuration file and JSON format.",
    ],
    inventory: [
      bridge
        ? "watch로 SmartThings 목록을 갱신한 뒤 다시 확인하세요."
        : "discover로 기기 목록을 만든 뒤 다시 확인하세요.",
      bridge
        ? "Refresh the inventory with watch and check again."
        : "Create an inventory with discover and check again.",
    ],
    directory: [
      "설정 폴더에 파일을 저장할 수 있는지 확인하세요.",
      "Check folder write access.",
    ],
    profiles: [
      "연결 설정 파일의 형식과 주소를 확인하세요.",
      "Check broker profiles and host names.",
    ],
    ha: [
      "Home Assistant 연결 주소와 인증 정보를 확인하세요.",
      "Check Home Assistant connection settings.",
    ],
    tls: [
      "브릿지 인증서와 키 파일을 확인하세요.",
      "Check bridge certificates and key files.",
    ],
    input_cap: [
      "SmartThings 입력 드라이버의 기능 ID를 확인하세요.",
      "Check the input driver capability ID.",
    ],
    mqtt: [
      "기기에 맞는 MQTT 연결을 선택하세요.",
      "Choose the broker for your devices.",
    ],
    backup: [
      "이전 백업이 현재 설정과 일치하지 않습니다.",
      "The backup does not match the current configuration.",
    ],
  };
  const message =
    error === "refresh"
      ? t(
          "기기 목록을 갱신하지 못했습니다. 관리 화면 연결을 확인하세요.",
          "Inventory refresh failed. Check the dashboard connection.",
        )
      : error === "stale" || error === "review_required"
        ? t(
            "설정이 바뀌었거나 검토 시간이 지났습니다. 다시 확인하세요.",
            "Settings changed or the review expired. Reload before continuing.",
          )
        : t(
            "변경 사항을 확인할 수 없습니다. 설정을 다시 불러오세요.",
            "Could not verify the result. Reload the configuration.",
          );
  if (editing && db)
    return (
      <div className="setup">
        <BrokerForm
          bridge={bridge}
          db={db}
          demo={demo}
          en={en}
          finish={(updated, label) => {
            editor(false);
            if (updated) {
              set(updated);
              selectProfile(label ?? "");
            }
            go(0);
          }}
        />
      </div>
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
      {recovered && step === 0 && (
        <div className="demo-note" role="status">
          <RefreshCw />
          {recovered}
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
              "관리 화면을 실행한 컴퓨터에서 다음 순서로 진행하세요. 경로는 예시입니다.",
              "On the dashboard host, use the following steps. Adjust the example paths.",
            )}
          </p>
          <ol className="start-guide">
            <li>
              <b>
                {bridge
                  ? t("시험용 설정 만들기", "Create a test configuration")
                  : t("두 브로커 설정하기", "Configure both brokers")}
              </b>
              <small>
                {bridge
                  ? t(
                      "기존 설정이 있으면 건너뛰세요.",
                      "Skip if already configured.",
                    )
                  : t(
                      "기기 설정에서 연결을 추가하고 저장하세요.",
                      "Add a connection in Device setup and save.",
                    )}
              </small>
              <code>
                {bridge
                  ? "capbridge init local --instance demo --listen 127.0.0.1 --hub 127.0.0.1"
                  : "dawon2mqtt dashboard --setup-config local/config.json"}
              </code>
            </li>
            <li>
              <b>{t("기기 목록 준비", "Prepare inventory")}</b>
              <small>
                {bridge
                  ? t(
                      "아래 명령은 예시 기기만 만듭니다.",
                      "This creates sample devices only.",
                    )
                  : t(
                      "별도 터미널에서 기기 브로커로 들어오는 메시지를 확인합니다.",
                      "In another terminal, listen for reports on the device broker.",
                    )}
              </small>
              <code>
                {bridge
                  ? "capbridge sample-inventory local/sample.json"
                  : "dawon2mqtt discover -c local/config.json --output local/found.json --seconds 180"}
              </code>
            </li>
            <li>
              <b>{t("관리 화면 다시 시작", "Restart the dashboard")}</b>
              <code>
                {bridge
                  ? "capbridge dashboard --setup-config local/config.json --inventory local/sample.json"
                  : "dawon2mqtt dashboard --setup-config local/config.json --inventory local/found.json"}
              </code>
            </li>
          </ol>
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
              {!!db.profiles?.length && (
                <label className="profile-picker">
                  {t("MQTT 연결 설정", "MQTT connection")}
                  <select
                    value={profile}
                    onChange={(e) => selectProfile(e.target.value)}
                  >
                    <option value="">
                      {t("현재 설정 유지", "Keep current settings")}
                    </option>
                    {db.profiles.map((p) => (
                      <option key={p.name} value={p.name}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                  {chosenProfile?.endpoints.map((ep) => (
                    <small key={ep.role}>
                      {name(ep.role)} · {ep.port} ·{" "}
                      {ep.tls ? "TLS" : t("로컬", "Local")} ·{" "}
                      {ep.auth
                        ? t("계정 인증", "Account")
                        : t("계정 없음", "No account")}
                    </small>
                  ))}
                </label>
              )}
              <button
                className="quiet"
                disabled={busy}
                onClick={() => {
                  go(0);
                  editor(true);
                }}
              >
                <Plus />
                {t("새 MQTT 연결", "New MQTT connection")}
              </button>
              {!!db.unsupported && (
                <div className="notice">
                  {t(
                    "미지원 또는 모델 불일치",
                    "Unsupported or conflicting models",
                  )}{" "}
                  · {db.unsupported}
                </div>
              )}
              {checks
                .filter(
                  (c) =>
                    !(c.id === "profiles" && c.status === "ok") &&
                    !(
                      profile &&
                      [
                        "source",
                        "destination",
                        "mqtt",
                        "source_network",
                        "destination_network",
                      ].includes(c.id)
                    ),
                )
                .map((c) => (
                  <div className="detail" key={c.id}>
                    <div>
                      {labels[c.id] ? t(...labels[c.id]) : name(c.id)}
                      {c.status !== "ok" && !isNew(c) && (
                        <small>
                          {help[c.id]
                            ? t(...help[c.id])
                            : t(
                                "브로커 주소와 계정, 인증서를 확인하세요.",
                                "Check broker address, account and certificate.",
                              )}
                        </small>
                      )}
                    </div>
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

              <div className="summary-line">
                <b>{t("추가할 수 있는 기기", "Available devices")}</b>
                <strong>{rows.filter((d) => !d.selected).length}</strong>
              </div>
              {!canAdd && baseline === 0 && (
                <p>
                  {t("기기 목록이 비어 있습니다.", "Inventory is empty.")}
                  <small>
                    {bridge
                      ? t(
                          "watch로 목록을 갱신하세요. SmartThings CLI 로그인이 필요합니다.",
                          "Refresh with watch after signing in to the SmartThings CLI.",
                        )
                      : t(
                          "브로커 설정을 저장한 뒤 discover로 기기를 찾으세요. 기기 목록을 지정해 관리 화면을 다시 여세요.",
                          "Save the brokers, run discover, then reopen the dashboard with the inventory file.",
                        )}
                  </small>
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
                      "새 기기는 상태와 측정값만 받습니다. 전원과 전송 주기는 그대로 유지됩니다.",
                      "Receive readings only. Power and reporting intervals stay unchanged.",
                    )}
              </p>
              {baseline > 0 && (
                <small>
                  {t(
                    "체크를 해제하면 연동을 끊을 기기로 표시됩니다.",
                    "Uncheck a registered device to unlink it.",
                  )}
                </small>
              )}
              {!visible.length && (
                <div className="section-label">
                  <p>{t("검색 결과가 없습니다.", "No matches.")}</p>
                  <button className="quiet" onClick={() => find("")}>
                    {t("검색 지우기", "Clear search")}
                  </button>
                </div>
              )}
              {count > 0 && (
                <div className="summary-line" role="status">
                  <b>
                    {t("추가", "Add")} {choices.length}
                  </b>
                  <span>
                    {t("해제", "Unlink")} {remove.length}
                  </span>
                  <button
                    className="quiet"
                    disabled={busy}
                    onClick={() => {
                      choose([]);
                      detach([]);
                      selectProfile("");
                      report("");
                    }}
                  >
                    <RotateCcw />
                    {t("선택 초기화", "Reset")}
                  </button>
                </div>
              )}
              {visible.map((d) => {
                const current = choices.find((c) => c.id === d.id);
                return (
                  <div className="candidate" key={d.id}>
                    <label>
                      <input
                        type="checkbox"
                        disabled={busy}
                        checked={
                          d.selected ? !remove.includes(d.id) : !!current
                        }
                        onChange={() =>
                          d.selected
                            ? detach(
                                remove.includes(d.id)
                                  ? remove.filter((x) => x !== d.id)
                                  : [...remove, d.id],
                              )
                            : toggle(d)
                        }
                      />
                      <span>
                        <b>{d.name}</b>
                        <small>
                          {source(d)}
                          {d.firmware ? " · " + d.firmware : ""}
                        </small>
                        {d.drift && (
                          <small className="drift">
                            {d.drift === "changed"
                              ? t("기기 정보 변경", "Details changed")
                              : t("최근 목록에 없음", "Missing from inventory")}
                          </small>
                        )}
                      </span>
                      {d.selected ? (
                        <small>
                          {remove.includes(d.id)
                            ? t("해제 예정", "Remove")
                            : t("등록됨", "Added")}
                        </small>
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
                            disabled={busy || required(d, k)}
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
                {t("저장할 변경 사항", "Changes to save")} · {count}
              </h3>
              {profile && (
                <div className="review-item">
                  <b>MQTT · {profile}</b>
                  <small>
                    {t(
                      "저장한 연결 정보와 인증 설정을 함께 적용합니다.",
                      "Use this profile and its credentials.",
                    )}
                  </small>
                </div>
              )}
              {detached.map((d) => (
                <div key={d.id} className="review-item">
                  <b className="drift">
                    {t("연동 해제", "Unlink")} · {d.name}
                  </b>
                  <small>{source(d)}</small>
                </div>
              ))}
              {db.plan && (
                <div className="summary-line">
                  <b>
                    {t("저장 후 기기 수", "Devices")} {db.plan.total}
                  </b>
                  <span>
                    {t("HA 엔티티", "HA entities")} {db.plan.entities}
                  </span>
                </div>
              )}
              {db.plan?.bindings != null && db.plan.bindings > 0 && (
                <small>
                  {t(
                    "SmartThings에서 받을 항목",
                    "Incoming SmartThings fields",
                  )}{" "}
                  · {db.plan.bindings}
                </small>
              )}
              {detached.length > 0 && (
                <p>
                  {bridge
                    ? t(
                        "저장 후 규칙과 HA 엔티티 정리 내역을 확인하세요.",
                        "Review rules and HA cleanup after saving.",
                      )
                    : t(
                        "다음 저장 전에 cleanup으로 HA 정리 대상을 확인하세요.",
                        "Run cleanup before the next save to review retired HA entities.",
                      )}
                </p>
              )}
              {chosen.map((d) => (
                <div className="review-item" key={d.id}>
                  <b>
                    {t("추가", "Add")} · {d.name}
                  </b>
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
                      "저장하기 전에 기존 설정을 백업합니다. 실제 기기 전원은 바뀌지 않습니다.",
                      "The current configuration will be backed up. Device power will not change.",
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
                  "마지막 저장을 취소합니다. 기기 전원은 바뀌지 않으며 MQTT 연결 정보와 인증 파일은 남습니다." +
                    (!bridge && !demo
                      ? " 처음 만든 설정 파일은 삭제될 수 있습니다."
                      : ""),
                  "This undoes the last save. Device power, MQTT profiles and credential files stay unchanged." +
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
                  <button disabled={busy || !!error} onClick={() => go(4)}>
                    <RotateCcw />
                    {t("되돌리기", "Restore")}
                  </button>
                )
              : step !== 5 && (
                  <button
                    disabled={busy || !!error}
                    onClick={() =>
                      go(step === 4 || !rows.length ? 0 : step - 1)
                    }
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
                (step === 0 && (blocked || (!rows.length && !profile))) ||
                (step === 1 && !count)
              }
              onClick={() => {
                if (step === 0) {
                  if (!rows.length && profile) run("review");
                  else go(1);
                } else if (step === 1) run("review");
                else if (step === 2) run("apply");
                else if (step === 4) run("restore");
                else close();
              }}
            >
              {busy
                ? t("확인 중", "Checking")
                : [
                    !rows.length && profile
                      ? t("연결 검토", "Review connection")
                      : t("기기 선택", "Choose devices"),
                    t("검토", "Review") + " (" + count + ")",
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
