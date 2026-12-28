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
  type Snapshot,
  type Device,
  type Field,
  type Status,
} from "./status";

const counters: Record<string, [string, string]> = {
  check_errors: ["점검 오류", "Check errors"],
  denied: ["거부된 요청", "Rejected requests"],
  counter_drops: ["누적량 감소", "Counter decreases"],
  accepted: ["받은 측정값", "Readings received"],
  ignored: ["건너뛴 메시지", "Messages skipped"],
  malformed: ["형식 오류", "Invalid messages"],
  old: ["오래되거나 중복된 값", "Old or duplicate"],
  output_error: ["전송 오류", "Delivery errors"],
  model_conflict: ["모델 불일치", "Model mismatches"],
  unclassified_energy: ["확인되지 않은 전력량", "Unclassified readings"],
};
type Props = {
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
        ? name(issue.id) +
          " · " +
          t("마지막 수신 ", "Last received ") +
          age(issue) +
          (d?.ttl ? " · " + t("기준 ", "Limit ") + seconds(d.ttl) : "")
        : issue?.status === "offline"
          ? t(
              "먼저 연결 진단에서 끊긴 구간을 확인하세요.",
              "Check the connections first.",
            )
          : issue?.status === "waiting"
            ? name(issue.id) +
              t(" 값을 아직 받지 못했습니다.", " has not reported yet.")
            : issue?.status === "error"
              ? t(
                  "최근 메시지의 형식과 단위를 확인하세요.",
                  "Check the format and unit of the latest message.",
                )
              : "";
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
        {doc.connections.map((c) => (
          <div key={c.id} className="detail">
            <div>
              {name(c.id)}
              {c.status === "offline" && (
                <small>
                  {c.id === "hub"
                    ? t(
                        "허브와 드라이버 연결을 확인하세요.",
                        "Check the hub and driver.",
                      )
                    : c.id === "ha"
                      ? t(
                          "HA 연결 주소와 인증을 확인하세요.",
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
                ? t("관찰 전용", "Monitor only")
                : doc.mode === "active"
                  ? t("운영", "Active")
                  : "—"
            }
          />
        )}
        <h3>
          <Activity />
          {t("수집기 실행 이후", "Since startup")}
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
                  "¹ 제어는 펌웨어 1.01.24에서만 실험적으로 지원하며 기본값은 꺼짐입니다. 이 화면에서는 전원을 바꿀 수 없습니다.",
                  "¹ Experimental controls require firmware 1.01.24 and are off by default. This dashboard cannot switch power.",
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
  const valid = /^\d+$/.test(ttl) && +ttl >= 30 && +ttl <= 86400;
  return (
    <>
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
      {review ? (
        <div className="plan">
          <small>
            <ShieldCheck />
            {t(
              "미리보기에서 바꾼 설정은 저장되지 않습니다.",
              "Preview only. No changes are saved.",
            )}
          </small>
          {bridge ? (
            <>
              <h3>{t("전달할 항목", "Fields to share")}</h3>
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
                  {name(f.id)}
                </label>
              ))}
              <Row label={t("연결된 플랫폼", "Source")} value={source} />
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
                    label={t("가장 길었던 수신 간격", "Longest interval")}
                    value={seconds(m?.max_s)}
                  />
                  {m?.max_s != null && (
                    <small>
                      {m.max_s >= +ttl
                        ? t(
                            "이 기준이면 가장 긴 공백은 수신 지연으로 표시됩니다.",
                            "The longest gap would be flagged.",
                          )
                        : t(
                            "지금까지 가장 긴 수신 간격도 이 기준 안에 들어옵니다.",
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
              <small>
                {t(
                  "여기서는 수신 지연 기준만 미리 확인할 수 있습니다.",
                  "This is a preview of the delay threshold.",
                )}
              </small>
            </>
          )}
        </div>
      ) : (
        <>
          {hint && (
            <div className="notice">
              <CircleAlert />
              {hint}
            </div>
          )}
          {d.fields.map((f) => (
            <div className="detail" key={f.id}>
              <div>
                {name(f.id)}
                <small>{age(f)}</small>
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
              <Row label={t("연결된 플랫폼", "Source")} value={source} />
              <Row
                label={t("브릿지에서 제어 가능", "Controllable through bridge")}
                value={
                  d.protected
                    ? t("보호된 기기", "Protected")
                    : d.fields
                        .filter((f) => f.writable)
                        .map((f) => name(f.id))
                        .join(", ") || t("없음", "None")
                }
              />
            </>
          ) : (
            <>
              <h3>{t("전력 수신 간격", "Power reports")}</h3>
              <Row
                label={t("수신 지연 기준", "Stale after")}
                value={seconds(d.ttl)}
              />
              <Row
                label={t("최장 간격", "Longest gap")}
                value={seconds(m?.max_s)}
              />
              <Row
                label={t("수신 간격 상위 5% 기준", "95th percentile")}
                value={seconds(m?.p95_s)}
              />
              <h3>{t("추정 사용량", "Estimated energy")}</h3>
              <Row
                label={t("수집기 실행 이후", "Since startup")}
                value={
                  m?.estimated_kwh == null
                    ? "—"
                    : m.estimated_kwh.toLocaleString(undefined, {
                        maximumFractionDigits: 6,
                      }) + " kWh"
                }
              />
              <Row
                label={t("계산에 포함한 시간", "Time included")}
                value={seconds(m?.covered_s)}
              />
              <Row
                label={t("제외한 공백", "Gaps excluded")}
                value={seconds(m?.skipped_s)}
              />
              <small>
                {t(
                  "소비전력으로 계산한 추정치입니다. 플러그의 누적 전력량과 다를 수 있습니다.",
                  "Calculated from power readings. The plug’s energy counter may differ.",
                )}
              </small>
            </>
          )}
        </>
      )}
    </>
  );
}
