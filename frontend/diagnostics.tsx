import type { Entry } from "./events";
import { History, RefreshCw } from "lucide-react";
import { fieldKey } from "./capabilities";
import { safeReport } from "./setup";
import { Download, ListChecks } from "lucide-react";
import { useState } from "react";
import {
  SlidersHorizontal,
  Activity,
  CircleAlert,
  ShieldCheck,
} from "lucide-react";
import {
  state,
  latestReceipt,
  coverage,
  reportTime,
  type Snapshot,
  type Device,
  type Field,
  type Status,
} from "./status";

const counters: Record<string, [string, string]> = {
  check_errors: ["점검 오류", "Check errors"],
  denied: ["거부된 요청", "Rejected requests"],
  counter_drops: ["누적값 역행", "Counter decreases"],
  accepted: ["수신한 값", "Readings received"],
  ignored: ["건너뛴 메시지", "Messages skipped"],
  malformed: ["형식 오류", "Invalid messages"],
  old: ["오래되거나 중복된 값", "Old or duplicate"],
  output_error: ["전송 오류", "Delivery errors"],
  model_conflict: ["모델 불일치", "Model mismatches"],
  unclassified_energy: ["미분류 전력량 데이터", "Unclassified readings"],
};
type Props = {
  events: Entry[];
  retry?: () => void;
  refreshing: boolean;
  doc: Snapshot;
  device?: Device;
  ko: (a: string, b: string) => string;
  name: (k: string) => string;
  age: (f?: Field) => string;
  reading: (f: Field) => string;
  badge: (s: Status) => React.ReactNode;
};
function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="detail">
      <span>{label}</span>
      <b>{value ?? "—"}</b>
    </div>
  );
}
export function Diagnostics({
  doc,
  device: d,
  events,
  retry,
  refreshing,
  ko: t,
  name,
  age,
  reading,
  badge,
}: Props) {
  const [review, setReview] = useState(false),
    [selection, setSelection] = useState<string[]>(
      () => d?.fields.map((f) => f.id) ?? [],
    );
  const bridge = doc.product === "bridge";
  const [ttl, setTtl] = useState(String(d?.ttl ?? 600));
  const seconds = (n?: number | null) =>
    n == null
      ? "—"
      : n >= 60
        ? Math.floor(n / 60) +
          t("분", "m") +
          (Math.round(n % 60) ? " " + Math.round(n % 60) + t("초", "s") : "")
        : Math.round(n) + t("초", "s");
  const source =
    d?.origin === "ha"
      ? "Home Assistant"
      : d?.origin === "st"
        ? "SmartThings"
        : "—";
  const issue = d?.fields.find((f) => f.status === state(d));
  const last = d && latestReceipt(d, bridge);
  const hint = doc.stale
    ? t(
        "수집기 실행 상태와 파일 경로를 확인하세요.",
        "Check the collector and the report path.",
      )
    : d?.model_conflict
      ? t(
          "등록한 모델과 기기가 보낸 모델이 다릅니다.",
          "The reported model differs from the configured model.",
        )
      : issue?.status === "stale"
        ? name(fieldKey(issue)) +
          " · " +
          (bridge
            ? t("항목 기록 ", "Field updated ")
            : t("마지막 수신 ", "Last received ")) +
          age(issue) +
          (d?.ttl ? " · " + t("기준 ", "Limit ") + seconds(d.ttl) : "")
        : issue?.status === "offline"
          ? t(
              "먼저 연결 진단에서 끊긴 구간을 확인하세요.",
              "Check the connections first.",
            )
          : issue?.status === "waiting"
            ? name(fieldKey(issue)) +
              t(" 값을 아직 받지 못했습니다.", " has not reported yet.")
            : issue?.status === "error"
              ? t(
                  "최근 메시지의 형식과 단위를 확인하세요.",
                  "Check the format and unit of the latest message.",
                )
              : "";
  const log = events.filter((row) => !d || (row.device && row.id === d.id));
  const timeline = (
    <details className="timeline">
      <summary>
        <History />
        {t("최근 상태 변화", "Recent status changes")} · {log.length}
      </summary>
      <small>
        {t(
          "화면을 연 뒤 처음 확인한 상태와 이후 변화입니다.",
          "Initial status and changes since this page opened.",
        )}
      </small>
      {log.map((row, i) => (
        <div className="detail" key={i}>
          <span>
            {row.device
              ? (doc.devices.find((item) => item.id === row.id)?.name ??
                t("이전 기기", "Previous device"))
              : name(row.id)}
            <small>{new Date(row.at).toLocaleTimeString("en-GB")}</small>
          </span>
          {badge(row.status)}
        </div>
      ))}
    </details>
  );
  if (!d) {
    const report = safeReport(doc);
    const groups = bridge
      ? [
          [t("전원·전력", "Power"), "switch", "power", "energy"],
          [t("환경", "Environment"), "temperature", "humidity", "battery"],
          [t("감지", "Detection"), "motion", "contact"],
          [t("조명", "Lights"), "level", "kelvin", "hue", "saturation"],
          [t("블라인드", "Shades"), "shade", "position"],
          [t("버튼", "Buttons"), "button"],
        ]
      : [];
    return (
      <>
        {retry && (
          <button className="save-report" disabled={refreshing} onClick={retry}>
            <RefreshCw />
            {refreshing
              ? t("확인 중", "Refreshing")
              : t("상태 새로고침", "Refresh status")}
          </button>
        )}
        {!doc.demo &&
          (doc.stale ||
            doc.updated_at == null ||
            doc.connections.some(
              (c) => c.status === "error" || c.status === "offline",
            )) && (
            <div className="report-help">
              <b>
                {doc.connections.some((c) => c.status === "error")
                  ? t("상태 파일을 읽을 수 없습니다.", "Cannot read the report")
                  : doc.updated_at == null
                    ? t("첫 수신 대기 중", "Waiting for the first report")
                    : doc.stale
                      ? t("상태 갱신 중단", "Report overdue")
                      : t("연결 점검 필요", "Check connections")}
              </b>
              <small>
                {bridge
                  ? t(
                      "수신기가 실행 중인지, 관리 화면의 --report 경로가 수신기 상태 파일과 같은지 확인하세요.",
                      "Check that the receiver is running and --report points to its status file.",
                    )
                  : t(
                      "수집기와 관리 화면이 같은 --health 파일을 사용하는지 확인하세요.",
                      "Check that the collector and dashboard use the same --health file.",
                    )}
              </small>
              <details>
                <summary>
                  {t("오프라인 설정 점검", "Check settings offline")}
                </summary>
                <small>
                  {t(
                    "예시 경로를 실제 파일 경로로 바꿔 실행하세요.",
                    "Replace the example paths with your file locations.",
                  )}
                </small>
                <code>
                  {bridge
                    ? "capbridge -c local/config.json doctor"
                    : "dawon2mqtt doctor -c local/config.json --health health.json"}
                </code>
              </details>
            </div>
          )}
        {doc.updated_at != null && (
          <Row
            label={t("상태 파일 갱신", "Report updated")}
            value={reportTime(doc.updated_at)}
          />
        )}
        {doc.connections.map((c) => (
          <div key={c.id} className="detail">
            <div>
              {name(c.id)}
              {(c.status === "offline" || c.status === "error") && (
                <small>
                  {c.id === "hub"
                    ? t(
                        "허브와 드라이버 연결을 확인하세요.",
                        "Check the hub and driver.",
                      )
                    : c.id === "ha"
                      ? t(
                          "Home Assistant 주소와 인증 정보를 확인하세요.",
                          "Check HA address and credentials.",
                        )
                      : t(
                          "브로커 주소와 계정을 확인하세요.",
                          "Check the broker address and account.",
                        )}
                </small>
              )}
            </div>
            {badge(c.status)}
          </div>
        ))}
        {bridge && (
          <Row
            label={t("동작 모드", "Mode")}
            value={
              doc.mode === "shadow"
                ? t("모니터링 전용", "Monitor only")
                : doc.mode === "active"
                  ? t("운영", "Active")
                  : "—"
            }
          />
        )}
        <h3>
          <Activity />
          {t("실행 후 누적 통계", "Since startup")}
        </h3>
        {Object.entries(doc.counts ?? {})
          .filter(([k]) => counters[k])
          .map(([k, v]) => (
            <Row key={k} label={t(...counters[k])} value={v} />
          ))}
        {!Object.keys(doc.counts ?? {}).length && (
          <small>
            {t("아직 집계된 데이터가 없습니다.", "No counters available yet.")}
          </small>
        )}
        {timeline}
        <section className="support">
          <h3>
            <ListChecks />
            {bridge
              ? t("지원 항목", "Supported fields")
              : t("모델별 지원 범위", "Model support")}
          </h3>
          {bridge ? (
            <>
              {groups.map(([label, ...fields]) => (
                <Row
                  key={label}
                  label={label}
                  value={fields
                    .map((k) =>
                      k === "button"
                        ? t(
                            "누름 · 길게 누름 · 두 번 누름",
                            "Press · hold · double press",
                          )
                        : k === "shade"
                          ? t("열림 상태", "State")
                          : name(k),
                    )
                    .join(" · ")}
                />
              ))}
              <small>
                {t(
                  "기기와 연동 방향에 따라 공유할 수 있는 항목이 달라집니다.",
                  "Available fields depend on the device and direction.",
                )}
              </small>
            </>
          ) : (
            <>
              <Row
                label="B530-W · B530-WE"
                value={t("수신 전용", "Receive only")}
              />
              <Row label="B540-WE" value={t("수신 전용", "Receive only")} />
              <Row
                label="B540-W"
                value={t("수신 · 일부 제어¹", "Read · limited control¹")}
              />
              <small>
                {t(
                  "B530-W 2.01.58은 호환 MQTT 연결이 필요합니다. 초기 설정과 제어는 지원하지 않습니다. ¹ B540-W 1.01.24 제어는 시험 기능이며 기본값은 꺼짐입니다.",
                  "B530-W 2.01.58 requires a compatible MQTT connection. No pairing or control. ¹ B540-W 1.01.24 controls are experimental and off by default.",
                )}
              </small>
            </>
          )}
          <h3>
            <Download />
            {t("진단 파일", "Diagnostics file")}
          </h3>
          <small>
            {t(
              "연결 상태와 항목별 개수만 저장합니다. 기기 이름, 주소, 측정값은 포함하지 않습니다.",
              "Includes connection states and counts. Excludes names, addresses and readings.",
            )}
          </small>
          <details>
            <summary>{t("저장할 내용 보기", "Preview JSON")}</summary>
            <pre>{report}</pre>
          </details>
          <button
            className="save-report"
            onClick={() => {
              const a = document.createElement("a");
              a.href = URL.createObjectURL(
                new Blob([report], { type: "application/json" }),
              );
              a.download = doc.product + "-diagnostics.json";
              a.click();
              setTimeout(() => URL.revokeObjectURL(a.href), 5000);
            }}
          >
            <Download />
            {t("진단 파일 저장", "Save diagnostics")}
          </button>
        </section>
      </>
    );
  }
  const m = d.meter;
  const included = coverage(m);
  const clockName = (f: Field) =>
    f.time_basis === "edge_event"
      ? t("허브 전송", "Hub sent")
      : f.time_basis === "source"
        ? t("원본", "Source")
        : t("기록", "Report");
  const previewable = bridge || (d.ttl != null && !!m);
  const valid = /^\d+$/.test(ttl) && +ttl >= 30 && +ttl <= 86400;
  return (
    <>
      {previewable && (
        <div className="panels">
          {[t("상태", "Status"), t("설정 미리보기", "Preview")].map((x, i) => (
            <button
              key={i}
              onClick={() => setReview(!!i)}
              aria-pressed={review === !!i}
            >
              {i ? <SlidersHorizontal /> : <Activity />}
              {x}
            </button>
          ))}
        </div>
      )}
      {previewable && review ? (
        <div className="plan">
          <small>
            <ShieldCheck />
            {t(
              "여기서 바꾼 값은 저장되지 않습니다.",
              "Preview only. No changes are saved.",
            )}
          </small>
          {bridge ? (
            <>
              <h3>{t("공유할 정보", "Fields to share")}</h3>
              {d.fields.map((f) => (
                <label className="detail" key={f.id}>
                  <input
                    type="checkbox"
                    checked={selection.includes(f.id)}
                    onChange={(e) =>
                      setSelection(
                        e.target.checked
                          ? [...selection, f.id]
                          : selection.filter((x) => x !== f.id),
                      )
                    }
                  />
                  {name(fieldKey(f))}
                </label>
              ))}
              <Row label={t("연결 서비스", "Source")} value={source} />
              <Row
                label={t("선택한 항목", "Selected")}
                value={selection.map(name).join(", ") || t("없음", "None")}
              />
              <Row
                label={t("제어 권한", "Control")}
                value={t("변경 없음", "Unchanged")}
              />
            </>
          ) : (
            <>
              <h3>{t("수신 지연 기준", "Stale after")}</h3>
              <label className="duration">
                <input
                  aria-label={t("수신 지연 기준(초)", "Stale after (seconds)")}
                  inputMode="numeric"
                  maxLength={5}
                  value={ttl}
                  onChange={(e) => setTtl(e.target.value)}
                />
                {t("초", "seconds")}
              </label>
              {!valid ? (
                <p role="alert">
                  {t(
                    "30~86,400초 사이의 정수를 입력하세요.",
                    "Enter a whole number from 30 to 86,400.",
                  )}
                </p>
              ) : (
                <>
                  <Row
                    label={t("기존 기준", "Current limit")}
                    value={seconds(d.ttl)}
                  />
                  <Row
                    label={t("변경 후", "Proposed limit")}
                    value={seconds(+ttl)}
                  />
                  <Row
                    label={t("최장 수신 간격", "Longest interval")}
                    value={seconds(m?.max_s)}
                  />
                  {m?.max_s != null && (
                    <small>
                      {m.max_s >= +ttl
                        ? t(
                            "이 기준을 적용하면 일부 데이터는 지연으로 표시됩니다.",
                            "The longest gap would be flagged.",
                          )
                        : t(
                            "지금까지는 이 기준을 넘긴 적이 없습니다.",
                            "This limit exceeds the longest recorded interval.",
                          )}
                    </small>
                  )}
                </>
              )}
              <Row
                label={t("모델", "Model")}
                value={d.model?.replace("_", "-")}
              />
              <Row label={t("펌웨어", "Firmware")} value={d.firmware} />
            </>
          )}
        </div>
      ) : (
        <>
          <div className="receipt-bar">
            <History aria-hidden="true" size={17} />
            <div>
              <b>{t("마지막 수신", "Last report")}</b>
              {last && (
                <small>
                  {name(fieldKey(last))} · {age(last)}
                </small>
              )}
            </div>
            <strong>
              {last
                ? reportTime(last.at)
                : bridge && d.fields.some((f) => f.at != null)
                  ? t("수신 시각 미제공", "Time unavailable")
                  : t("기록 없음", "No reports")}
            </strong>
          </div>
          {hint && (
            <div className="notice">
              <CircleAlert />
              {hint}
            </div>
          )}
          {d.fields.map((f) => (
            <div className="detail" key={fieldKey(f)}>
              <div>
                {name(fieldKey(f))}
                <small>
                  {f.at == null
                    ? t("수신 기록 없음", "No reports")
                    : (bridge ? clockName(f) + " · " : "") + reportTime(f.at)}
                </small>
              </div>
              <b>
                {f.status === "current" && f.value == null
                  ? t("수신됨", "Received")
                  : reading(f)}
              </b>
              {badge(f.status)}
            </div>
          ))}
          {bridge ? (
            <>
              <h3>{t("연동 설정", "Integration")}</h3>
              <Row label={t("연결 서비스", "Source")} value={source} />
              <Row
                label={t("제어 권한", "Controllable through bridge")}
                value={
                  d.protected
                    ? t("제한됨", "Restricted")
                    : d.fields
                        .filter((f) => f.writable)
                        .map((f) => name(f.id))
                        .join(", ") || t("없음", "None")
                }
              />
            </>
          ) : (
            <>
              {m && (
                <>
                  <h3>{t("전력 측정 간격", "Power intervals")}</h3>
                  <Row
                    label={t("수신 지연 기준", "Stale after")}
                    value={seconds(d.ttl)}
                  />
                  <Row
                    label={t("최장 간격", "Longest gap")}
                    value={seconds(m?.max_s)}
                  />
                  <Row
                    label={t("수신 간격 (95백분위)", "95th percentile")}
                    value={seconds(m?.p95_s)}
                  />
                  <h3>{t("추정 사용량", "Estimated energy")}</h3>
                  <Row
                    label={t("수집 시작 후", "Since startup")}
                    value={
                      m?.estimated_kwh == null
                        ? "—"
                        : m.estimated_kwh.toLocaleString(undefined, {
                            maximumFractionDigits: 6,
                          }) + " kWh"
                    }
                  />
                  {included != null && (
                    <div className="coverage">
                      <div>
                        <span>
                          {t(
                            "계산에 포함한 구간",
                            "Coverage of measured intervals",
                          )}
                        </span>
                        <b>{included.toFixed(1)}%</b>
                      </div>
                      <progress
                        aria-label={t("계산 구간 비율", "Interval coverage")}
                        max={100}
                        value={included}
                      />
                    </div>
                  )}
                  <Row
                    label={t("계산에 포함한 시간", "Time included")}
                    value={seconds(m?.covered_s)}
                  />
                  <Row
                    label={t("계산에서 제외한 시간", "Gaps excluded")}
                    value={seconds(m?.skipped_s)}
                  />
                  <small>
                    {t(
                      "연속 측정값으로 추정합니다. 120초 또는 지연 기준을 넘는 구간은 제외하며 HA 에너지 통계에는 보내지 않습니다.",
                      "Gaps beyond 120 seconds or the stale limit are excluded. This estimate stays out of HA energy statistics.",
                    )}
                  </small>
                </>
              )}
            </>
          )}
          {timeline}
        </>
      )}
    </>
  );
}
