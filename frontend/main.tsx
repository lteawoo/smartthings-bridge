import { changes, type Entry } from "./events";
import {
  kindLabel,
  modelLabel,
  powerOf,
  overview,
  fieldKey,
} from "./capabilities";
import { ToggleLeft, Cable, Gauge } from "lucide-react";
import { Wizard } from "./wizard";
import { Settings2 } from "lucide-react";
import { Diagnostics } from "./diagnostics";
import { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import {
  Boxes,
  Waypoints,
  PlugZap,
  House,
  Server,
  Sun,
  Moon,
  Search,
  ChevronRight,
  X,
  Check,
  Clock3,
  Activity,
  Lightbulb,
  Blinds,
  Thermometer,
  DoorClosed,
  Radio,
  ArrowRight,
  AlertTriangle,
  CircleSlash,
  Unplug,
  Languages,
  ArrowUpRight,
  Monitor,
  Printer,
  Coffee,
  Wind,
  BatteryCharging,
  PanelTop,
  LayoutGrid,
  List,
  Route,
  Stethoscope,
  ArrowDownWideNarrow,
} from "lucide-react";
import { Button } from "./button";
import {
  sample,
  exampleName,
  state,
  loadStatus,
  type Snapshot,
  type Status,
  type Product,
  type Field,
  type Device,
  reportTime,
} from "./status";
import "./style.css";

const preview =
  location.protocol === "file:" ||
  import.meta.env.DEV ||
  location.hash === "#preview";
const client = new QueryClient();

const statuses = {
  current: ["정상", "Healthy"],
  stale: ["수신 지연", "Delayed"],
  offline: ["연결 끊김", "Offline"],
  disabled: ["미사용", "Disabled"],
  waiting: ["수신 대기", "Waiting"],
  error: ["오류", "Error"],
};
const labels: Record<string, string[]> = {
  power: ["소비전력", "Power"],
  energy: ["누적 전력량", "Energy"],
  voltage: ["전압", "Voltage"],
  current: ["전류", "Current"],
  factor: ["역률", "Power factor"],
  relay: ["전원", "Relay"],
  switch: ["전원", "Power"],
  temperature: ["온도", "Temperature"],
  humidity: ["습도", "Humidity"],
  contact: ["열림 상태", "Contact"],
  battery: ["배터리", "Battery"],
  shade: ["블라인드", "Blind"],
  level: ["밝기", "Brightness"],
  position: ["열림 비율", "Position"],
  motion: ["움직임", "Motion"],
  kelvin: ["색온도", "Color temperature"],
  hue: ["색상", "Hue"],
  saturation: ["채도", "Saturation"],
  button: ["버튼", "Button"],
  hub: ["SmartThings 허브", "SmartThings hub"],
  ha: ["Home Assistant", "Home Assistant"],
  mqtt: ["MQTT", "MQTT"],
  source: ["기기 브로커", "Device broker"],
  destination: ["연동 브로커", "Destination broker"],
};
const titles = { bridge: "SmartThings Bridge", dawon: "Dawon2MQTT" };
function App() {
  const [wizard, setWizard] = useState(false);
  const [compact, setCompact] = useState(false),
    [sort, sortBy] = useState(false),
    [product, setProduct] = useState<Product>(
      location.hash.includes("dawon") ? "dawon" : "bridge",
    ),
    [en, english] = useState(false),
    [reverse, toggle] = useState(false);
  const [filter, select] = useState(0),
    [search, query] = useState(""),
    [id, open] = useState(""),
    [details, show] = useState(false);
  useEffect(() => {
    const changeProduct = () => {
      if (!preview || !["#bridge", "#dawon"].includes(location.hash)) return;
      setProduct(location.hash === "#dawon" ? "dawon" : "bridge");
      setCompact(false);
      reset();
    };
    window.addEventListener("hashchange", changeProduct);
    const close = () => show(!!history.state?.panel && !!origin.current);
    window.addEventListener("popstate", close);
    return () => {
      window.removeEventListener("popstate", close);
      window.removeEventListener("hashchange", changeProduct);
    };
  }, []);
  const origin = useRef<HTMLButtonElement | null>(null);
  const api = useQuery({
    queryKey: ["status"],
    queryFn: loadStatus,
    enabled: !preview,
    refetchInterval: 5000,
    refetchOnWindowFocus: "always",
    retry: 2,
    retryDelay: 1000,
  });
  const doc = preview ? sample(product, en) : api.data;
  const [historyRows, record] = useState<Entry[]>([]);
  const prior = useRef<Snapshot | undefined>(undefined);
  useEffect(() => {
    if (!doc) return;
    const last = prior.current;
    const entries = changes(
      doc,
      last,
      doc.demo && doc.updated_at ? doc.updated_at * 1000 : Date.now(),
    );
    prior.current = doc;
    if (entries.length || last?.product !== doc.product)
      record((rows) =>
        [...entries, ...(last?.product === doc.product ? rows : [])].slice(
          0,
          60,
        ),
      );
  }, [doc]);
  const ko = (a: string, b: string) => (en ? b : a);
  const name = (key: string): string => {
    const [channel, field] = key.split(":");
    return field
      ? (en
          ? "Channel " + channel
          : /^\d+$/.test(channel)
            ? channel + "번"
            : channel) +
          " · " +
          name(field)
      : (labels[key]?.[+en] ?? key);
  };
  const dark = reverse;
  useEffect(() => {
    document.documentElement.lang = en ? "en" : "ko";
    document.title = doc ? titles[doc.product] : "Status";
  }, [doc?.product, en]);
  function reset() {
    select(0);
    query("");
    open("");
    show(false);
  }
  if (!doc || (api.isError && !(wizard && details)))
    return (
      <main className="fallback">
        <Radio />
        {api.isError
          ? ko("상태를 불러올 수 없습니다.", "Status unavailable")
          : ko("연결 중", "Connecting")}
        {api.isError && (
          <Button variant="outline" onClick={() => api.refetch()}>
            {ko("다시 시도", "Retry")}
          </Button>
        )}
      </main>
    );
  const b = doc.product === "bridge",
    devices =
      doc.demo && !preview
        ? doc.devices.map((d) => ({ ...d, name: exampleName(d.name, en) }))
        : doc.devices,
    all = devices.length,
    good = devices.filter((d) => state(d) === "current").length;
  const list = devices.filter(
    (d) =>
      (filter === 0 || (filter === 1) === (state(d) === "current")) &&
      [d.name, d.model, b ? "" : kindLabel(d, en)]
        .join(" ")
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  if (sort)
    list.sort((a, b) =>
      a.name.localeCompare(b.name, en ? "en" : "ko", { numeric: true }),
    );
  const count = all - good,
    chosen = devices.find((d) => d.id === id),
    connections = doc.connections;
  const metered = devices.map(powerOf).filter((n) => n !== undefined);
  const sum = metered.filter((n): n is number => typeof n === "number");
  const total = sum.length ? sum.reduce((a, n) => a + n, 0).toFixed(1) : "—";
  const stat = (s: Status) => statuses[s][+en];
  const age = (f?: Field) => {
    if (f?.at == null || doc.updated_at == null) return "—";
    const seconds = Math.max(
      0,
      Math.floor(
        (doc.demo && !doc.stale ? doc.updated_at : Date.now() / 1000) - f.at,
      ),
    );
    if (seconds === 0) return ko("방금", "Just now");
    return seconds < 60
      ? seconds + ko("초 전", "s ago")
      : seconds < 3600
        ? Math.floor(seconds / 60) + ko("분 전", "m ago")
        : Math.floor(seconds / 3600) + ko("시간 전", "h ago");
  };
  const reading = (f?: Field) => {
    if (!f || f.status !== "current" || f.value == null) return "—";
    const raw = String(f.value);
    return (
      (
        (en
          ? {}
          : {
              on: "켜짐",
              off: "꺼짐",
              closed: "닫힘",
              open: "열림",
              active: "감지",
              inactive: "미감지",
              opening: "열리는 중",
              closing: "닫히는 중",
              "partially open": "일부 열림",
              pushed: "누름",
              held: "길게 누름",
              double: "두 번 누름",
              unknown: "알 수 없음",
            }) as Record<string, string>
      )[raw.toLowerCase()] ?? raw + (f.unit ? " " + f.unit : "")
    );
  };
  function badge(s: Status) {
    const Icon =
      s === "current"
        ? Check
        : s === "stale" || s === "waiting"
          ? Clock3
          : s === "disabled"
            ? CircleSlash
            : AlertTriangle;
    return (
      <span className={"pill " + s}>
        <Icon size={14} />
        {stat(s)}
      </span>
    );
  }
  function symbol(d: Device) {
    if (d.kind === "strip") return Cable;
    if (d.kind === "switch") return ToggleLeft;
    if (d.kind === "meter") return Gauge;
    const key = d.fields[0]?.id;
    return preview
      ? (b
          ? [
              PlugZap,
              Lightbulb,
              Blinds,
              Thermometer,
              PlugZap,
              DoorClosed,
              Lightbulb,
              Thermometer,
            ]
          : [
              Monitor,
              Lightbulb,
              Printer,
              Wind,
              Coffee,
              BatteryCharging,
              Lightbulb,
              PanelTop,
            ])[Number(d.id.split("-")[1])]
      : d.fields.some((f) => f.id === "position" || f.id === "shade")
        ? Blinds
        : key === "temperature"
          ? Thermometer
          : key === "contact"
            ? DoorClosed
            : key === "level"
              ? Lightbulb
              : PlugZap;
  }
  function inspect(
    e: React.MouseEvent<HTMLButtonElement>,
    device = "",
    setup = false,
  ) {
    setWizard(setup);
    origin.current = e.currentTarget;
    open(device);
    history.pushState({ panel: true }, "");
    show(true);
  }
  const Logo = b ? Waypoints : PlugZap;
  const flow = b ? ["hub", "mqtt", "ha"] : ["source", "adapter", "destination"];
  const flowNames = (k: string) => (k === "adapter" ? "Dawon2MQTT" : name(k));
  const connected = connections.filter((c) => c.status === "current").length;
  const path = (
    <button
      className="route"
      onClick={(e) => inspect(e)}
      aria-label={ko("연결 상태 보기", "Connection details")}
    >
      {flow.map((k, i) => {
        const Icon =
          k === "adapter"
            ? PlugZap
            : k === "hub"
              ? Boxes
              : k === "ha"
                ? House
                : k === "source"
                  ? Radio
                  : Server;
        const s =
          k === "adapter"
            ? doc.updated_at == null
              ? (connections[0]?.status ?? "waiting")
              : doc.stale
                ? "stale"
                : "current"
            : (connections.find((c) => c.id === k)?.status ?? "disabled");
        return (
          <div key={k} className={"node " + s}>
            <span className="glyph">
              <Icon />
              <i />
            </span>
            <span>
              {flowNames(k)}
              <small>{stat(s)}</small>
            </span>
            {i < 2 && (
              <span className="track">{!b && <ArrowRight size={16} />}</span>
            )}
          </div>
        );
      })}
      <ArrowUpRight className="go" size={17} />
    </button>
  );
  const stats = (
    <div className="numbers">
      {[
        [ko("전체 기기", "Devices"), all],
        [ko("정상", "Healthy"), good],
        [ko("확인 필요", "Review"), count],
      ].map(([text, n], i) => (
        <button
          key={text}
          onClick={() => {
            select(i);
            query("");
            document
              .getElementById("inventory")
              ?.scrollIntoView({ block: "nearest" });
          }}
          aria-pressed={filter === i}
          className={i === 2 && count ? "warn" : ""}
        >
          <small>{text}</small>
          <strong>{n}</strong>
        </button>
      ))}
    </div>
  );
  return (
    <div
      data-dark={dark}
      className={"app " + (compact ? "dense" : b ? "bridge" : "dawon")}
    >
      <header>
        <div className="wrap flex items-center gap-3">
          <span className="logo">
            <Logo />
          </span>
          <b>{titles[doc.product]}</b>
          <span className="tag">
            {doc.demo ? ko("데모", "Demo") : ko("로컬", "Local")}
          </span>
          <div className="flex ml-auto">
            <Button
              variant="ghost"
              className="launch"
              aria-label={ko("기기 설정", "Device setup")}
              title={ko("기기 설정", "Device setup")}
              onClick={(e) => inspect(e, "", true)}
            >
              <Settings2 />
              <span>{ko("기기 설정", "Device setup")}</span>
            </Button>
            <Button
              className="diagnostics"
              variant="ghost"
              aria-label={ko("연결 진단", "Diagnostics")}
              onClick={(e) => inspect(e)}
            >
              <Stethoscope />
              <span>{ko("연결 진단", "Diagnostics")}</span>
            </Button>
            <Button
              variant="ghost"
              size="icon"
              aria-label={en ? "한국어" : "English"}
              title={en ? "한국어" : "English"}
              onClick={() => english(!en)}
            >
              <Languages />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              aria-label={ko("테마 전환", "Theme")}
              onClick={() => toggle(!reverse)}
            >
              {dark ? <Sun /> : <Moon />}
            </Button>
          </div>
        </div>
      </header>
      <main className="wrap">
        {doc.stale && (
          <p className="notice" role="alert">
            {connections.some((c) => c.status === "error")
              ? ko(
                  "상태 파일을 읽을 수 없습니다.",
                  "Unable to read the status report.",
                )
              : doc.updated_at == null
                ? ko(
                    "첫 데이터를 기다리는 중입니다.",
                    "Waiting for the first report.",
                  )
                : ko(
                    "상태 갱신이 멈췄습니다. 수집기가 실행 중인지 확인하세요.",
                    "Report expired. Check connections.",
                  )}
          </p>
        )}
        <div className="intro">
          <h1>
            {b
              ? ko("연결 상태", "Connections")
              : ko("기기 현황", "Device overview")}
          </h1>
          {preview && (
            <select
              className="products"
              aria-label={ko("데모 선택", "Demo product")}
              value={product}
              onChange={(e) => {
                setProduct(e.target.value as Product);
                if (location.protocol === "file:")
                  history.replaceState(null, "", "#" + e.target.value);
                reset();
                setCompact(false);
              }}
            >
              <option value="bridge">Bridge</option>
              <option value="dawon">Dawon</option>
            </select>
          )}
          <span>
            <Activity size={16} />
            {doc.demo && (
              <span className="compact-demo">{ko("데모 · ", "Demo · ")}</span>
            )}
            <span className={doc.demo ? "time-label" : ""}>
              {ko("상태 갱신", "Report updated")} ·{" "}
            </span>
            {doc.updated_at
              ? new Date(doc.updated_at * 1000).toLocaleTimeString("en-GB")
              : "—"}
          </span>
        </div>
        <div className="board">
          <aside>
            {b && path}
            {!b && metered.length > 0 && (
              <div className="focus">
                <small>{ko("소비전력 합계", "Total power")}</small>
                <div className="figure">
                  {total}
                  <span> W</span>
                </div>
                <small>
                  {ko(
                    "계측 기기 " + sum.length + "/" + metered.length + "대",
                    sum.length + "/" + metered.length + " meters",
                  )}
                </small>
              </div>
            )}
            {stats}
            {!b && path}
          </aside>
          <section id="inventory">
            <div className="tools">
              <h2>
                {
                  [
                    ko("전체 기기", "All devices"),
                    ko("정상 기기", "Healthy"),
                    ko("확인 필요", "Needs attention"),
                  ][filter]
                }{" "}
                <span>{list.length}</span>
              </h2>
              <div className="actions">
                <label className="search">
                  <Search size={16} />
                  <input
                    aria-label={ko("기기 검색", "Find device")}
                    type="search"
                    placeholder={ko("기기 검색", "Find device")}
                    value={search}
                    onChange={(e) => query(e.target.value)}
                  />
                </label>
                <button
                  className="sort"
                  aria-pressed={sort}
                  aria-label={ko("이름순 정렬", "Sort by name")}
                  title={ko("이름순 정렬", "Sort by name")}
                  onClick={() => sortBy(!sort)}
                >
                  <ArrowDownWideNarrow size={18} />
                </button>
                <div className="views">
                  {[b ? Route : LayoutGrid, List].map((Icon, i) => (
                    <button
                      key={i}
                      aria-label={
                        i
                          ? ko("목록 보기", "List")
                          : b
                            ? ko("연결 보기", "Overview")
                            : ko("카드 보기", "Cards")
                      }
                      title={
                        i
                          ? ko("목록 보기", "List")
                          : b
                            ? ko("연결 보기", "Overview")
                            : ko("카드 보기", "Cards")
                      }
                      aria-pressed={compact === !!i}
                      onClick={() => setCompact(!!i)}
                    >
                      <Icon size={17} />
                    </button>
                  ))}
                </div>
              </div>
            </div>
            <div className="inventory">
              <div className="line headings">
                <span>{ko("기기 이름", "Name")}</span>
                <span>{b ? ko("항목", "Attribute") : ko("모델", "Model")}</span>
                <span>{ko("현재 값", "Value")}</span>
                <span>{ko("상태", "Status")}</span>
                <span>
                  {b
                    ? ko("항목 시각", "Field time")
                    : ko("항목 수신", "Field report")}
                </span>
              </div>
              {list.map((d) => {
                const f =
                    d.fields.find((x) => x.status === state(d)) ?? d.fields[0],
                  last =
                    b || state(d) !== "current"
                      ? f
                      : (d.fields.find((x) => x.id === "power") ?? f),
                  Icon = symbol(d);
                return (
                  <button
                    key={d.id}
                    className={"line item " + state(d)}
                    onClick={(e) => inspect(e, d.id)}
                  >
                    <span className="unit">
                      <span className="symbol">
                        <Icon />
                      </span>
                      <b>{d.name}</b>
                    </span>
                    <span className="attr">
                      {b ? name(f?.id ?? "—") : modelLabel(d, en)}
                    </span>
                    <strong>
                      {b && f?.status === "current" && f.value == null
                        ? ko("수신됨", "Received")
                        : b
                          ? reading(f)
                          : overview(d, en, reading)}
                    </strong>
                    {badge(state(d))}
                    <small
                      title={
                        last
                          ? name(fieldKey(last)) + " · " + reportTime(last.at)
                          : undefined
                      }
                    >
                      {!b && state(d) !== "current" && last
                        ? name(fieldKey(last)) + " · "
                        : ""}
                      {age(last)}
                    </small>
                    <ChevronRight size={16} className="more" />
                  </button>
                );
              })}
              {!list.length && (
                <div className="empty">
                  <Unplug />
                  {!all
                    ? ko(
                        "아직 등록된 기기가 없습니다.",
                        "No devices registered.",
                      )
                    : filter === 2 && !count
                      ? ko(
                          "확인이 필요한 기기가 없습니다.",
                          "No issues to review.",
                        )
                      : ko(
                          "조건에 맞는 기기가 없습니다.",
                          "No matching devices.",
                        )}
                  {!all && (
                    <Button
                      className="launch"
                      onClick={(e) => inspect(e, "", true)}
                    >
                      {ko("기기 설정 열기", "Open device setup")}
                    </Button>
                  )}
                  {(!!filter || !!search) && (
                    <Button variant="outline" onClick={reset}>
                      {ko("필터 지우기", "Clear filters")}
                    </Button>
                  )}
                </div>
              )}
            </div>
          </section>
        </div>
        <footer>
          {ko("연결", "Connections")} {connected} /{" "}
          {connections.filter((c) => c.status !== "disabled").length} ·{" "}
          {ko("상태 조회", "Monitoring")}
        </footer>
      </main>
      <Dialog.Root
        open={details}
        onOpenChange={(v) => {
          show(v);
          if (!v && history.state?.panel) history.back();
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="overlay" />
          <Dialog.Content
            data-dark={dark}
            className={wizard ? "sheet guided" : "sheet"}
            onCloseAutoFocus={(e) => {
              e.preventDefault();
              if (origin.current?.isConnected) origin.current.focus();
              else
                document
                  .querySelector<HTMLInputElement>(".search input")
                  ?.focus();
            }}
          >
            <Dialog.Title>
              {wizard
                ? ko("기기 설정", "Device setup")
                : (chosen?.name ?? ko("연결 진단", "Diagnostics"))}
            </Dialog.Title>
            <Dialog.Description>
              {chosen && !b ? modelLabel(chosen, en) : titles[doc.product]} ·{" "}
              {wizard
                ? ko("로컬 설정", "Local settings")
                : ko("읽기 전용", "Read only")}
            </Dialog.Description>
            <Dialog.Close asChild>
              <Button
                className="close"
                size="icon"
                variant="ghost"
                aria-label={ko("닫기", "Close")}
              >
                <X />
              </Button>
            </Dialog.Close>
            {wizard ? (
              <>
                {" "}
                {api.isError && (
                  <div role="alert" className="notice">
                    {ko(
                      "상태 갱신이 끊겼습니다. 입력한 내용은 유지됩니다.",
                      "Status updates interrupted. Your draft is still here.",
                    )}
                  </div>
                )}
                <Wizard
                  doc={doc}
                  en={en}
                  name={name}
                  close={() => {
                    show(false);
                    if (history.state?.panel) history.back();
                  }}
                />
              </>
            ) : id && !chosen ? (
              <small>
                {ko(
                  "이 기기는 더 이상 목록에 없습니다.",
                  "Device no longer available.",
                )}
              </small>
            ) : (
              <Diagnostics
                key={id}
                doc={doc}
                events={historyRows}
                retry={
                  preview || doc.demo
                    ? undefined
                    : () => {
                        void api.refetch();
                      }
                }
                refreshing={api.isFetching}
                device={chosen}
                ko={ko}
                name={name}
                age={age}
                reading={reading}
                badge={badge}
              />
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <App />
  </QueryClientProvider>,
);
