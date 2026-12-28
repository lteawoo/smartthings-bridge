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
} from "lucide-react";
import { Button } from "./button";
import {
  sample,
  state,
  loadStatus,
  type Status,
  type Product,
  type Field,
  type Device,
} from "./status";
import "./style.css";

const preview =
  location.protocol === "file:" ||
  import.meta.env.DEV ||
  location.hash === "#preview";
const client = new QueryClient();
const tabs = ["A", "B", "C"];
const statuses = {
  current: ["정상", "Current"],
  stale: ["수신 지연", "Stale"],
  offline: ["연결 끊김", "Offline"],
  disabled: ["미사용", "Disabled"],
  waiting: ["대기", "Waiting"],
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
  contact: ["문 열림", "Contact"],
  battery: ["배터리", "Battery"],
  shade: ["블라인드", "Blind"],
  level: ["밝기", "Brightness"],
  position: ["열림 정도", "Position"],
  motion: ["움직임", "Motion"],
  kelvin: ["색온도", "Color temperature"],
  hue: ["색상", "Hue"],
  saturation: ["채도", "Saturation"],
  button: ["버튼", "Button"],
  hub: ["SmartThings 허브", "SmartThings hub"],
  ha: ["Home Assistant", "Home Assistant"],
  mqtt: ["MQTT", "MQTT"],
  source: ["기기 브로커", "Device broker"],
  destination: ["HA 브로커", "HA broker"],
};
const titles = { bridge: "SmartThings Bridge", dawon: "Dawon2MQTT" };
function App() {
  const [layout, setLayout] = useState(0),
    [product, setProduct] = useState<Product>("bridge"),
    [en, english] = useState(false),
    [reverse, toggle] = useState(false);
  const [filter, select] = useState(0),
    [search, query] = useState(""),
    [id, open] = useState(""),
    [details, show] = useState(false);
  useEffect(() => {
    const close = () => show(false);
    window.addEventListener("popstate", close);
    return () => window.removeEventListener("popstate", close);
  }, []);
  const origin = useRef<HTMLButtonElement | null>(null);
  const api = useQuery({
    queryKey: ["status"],
    queryFn: loadStatus,
    enabled: !preview,
    refetchInterval: 5000,
    refetchOnWindowFocus: "always",
    retry: false,
  });
  const doc = preview ? sample(product, en) : api.data;
  const ko = (a: string, b: string) => (en ? b : a);
  const name = (key: string) => labels[key]?.[+en] ?? key;
  const dark = reverse !== (layout === 1);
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
  if (!doc || api.isError)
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
    devices = doc.devices,
    all = devices.length,
    good = devices.filter((d) => state(d) === "current").length;
  const list = devices.filter(
    (d) =>
      (filter === 0 || (filter === 1) === (state(d) === "current")) &&
      [d.name, d.model].join(" ").toLowerCase().includes(search.toLowerCase()),
  );
  const count = all - good,
    chosen = devices.find((d) => d.id === id),
    connections = doc.connections;
  const sum = devices
    .flatMap((d) => d.fields)
    .filter(
      (f) =>
        f.id === "power" &&
        f.status === "current" &&
        typeof f.value === "number",
    );
  const total = sum.length
    ? sum.reduce((a, f) => a + Number(f.value), 0).toFixed(1)
    : "—";
  const stat = (s: Status) => statuses[s][+en];
  const age = (f?: Field) => {
    if (f?.at == null || !doc.updated_at) return "—";
    const seconds = Math.max(0, Math.floor(doc.updated_at - f.at));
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
      : key === "temperature"
        ? Thermometer
        : key === "contact"
          ? DoorClosed
          : key === "level"
            ? Lightbulb
            : PlugZap;
  }
  function inspect(e: React.MouseEvent<HTMLButtonElement>, device = "") {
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
      aria-label={ko("연결 상태 상세", "Connection details")}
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
            ? doc.stale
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
              <span className="track">
                <ArrowRight size={16} />
              </span>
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
        [ko("정상", "Current"), good],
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
    <div data-dark={dark} className={"app option" + tabs[layout]}>
      <div className="switcher">
        <div className="wrap flex items-center justify-between gap-3">
          <div className="tabs">
            {tabs.map((x, i) => {
              const Icon = [Route, List, LayoutGrid][i];
              return (
                <button
                  key={x}
                  aria-label={
                    [
                      ko("A 흐름", "A Flow"),
                      ko("B 목록", "B List"),
                      ko("C 카드", "C Cards"),
                    ][i]
                  }
                  aria-pressed={layout === i}
                  onClick={() => {
                    setLayout(i);
                    toggle(false);
                  }}
                >
                  <Icon size={16} />
                  {x}
                  <span>
                    {
                      [
                        ko("흐름", "Flow"),
                        ko("목록", "List"),
                        ko("카드", "Cards"),
                      ][i]
                    }
                  </span>
                </button>
              );
            })}
          </div>
          {preview && (
            <div className="tabs products">
              {(["bridge", "dawon"] as Product[]).map((p) => (
                <button
                  key={p}
                  aria-pressed={product === p}
                  onClick={() => {
                    setProduct(p);
                    reset();
                  }}
                >
                  {p === "bridge" ? "Bridge" : "Dawon"}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
      <header>
        <div className="wrap flex items-center gap-3">
          <span className="logo">
            <Logo />
          </span>
          <b>{titles[doc.product]}</b>
          <span className="tag">
            {doc.demo
              ? ko("모의 데이터", "Demo")
              : ko("읽기 전용", "Read only")}
          </span>
          <div className="flex ml-auto">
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
                  "상태 보고서를 읽을 수 없습니다.",
                  "Unable to read the status report.",
                )
              : doc.updated_at == null
                ? ko(
                    "첫 상태 보고서를 기다리고 있습니다.",
                    "Waiting for the first report.",
                  )
                : ko(
                    "상태 보고서가 만료됐습니다. 연결을 확인하세요.",
                    "Report expired. Check connections.",
                  )}
          </p>
        )}
        <div className="intro">
          <h1>
            {layout === 0
              ? ko("연결 현황", "Overview")
              : layout === 1
                ? ko("기기 모니터", "Device monitor")
                : ko("내 기기", "My devices")}
          </h1>
          <span>
            <Activity size={16} />
            {doc.demo
              ? ko("모의 데이터", "Demo")
              : ko("마지막 확인", "Checked")}{" "}
            ·{" "}
            {doc.updated_at
              ? new Date(doc.updated_at * 1000).toLocaleTimeString("en-GB")
              : "—"}
          </span>
        </div>
        <div className="board">
          <aside>
            {layout === 0 && path}
            {layout !== 0 && (
              <div className="focus">
                <small>
                  {b
                    ? ko("최신 속성", "Current fields")
                    : ko("수신 전력 합계", "Reported power")}
                </small>
                <div className="figure">
                  {b
                    ? devices.reduce(
                        (n, d) =>
                          n +
                          d.fields.filter((f) => f.status === "current").length,
                        0,
                      )
                    : total}
                  <span>
                    {b
                      ? " / " + devices.reduce((n, d) => n + d.fields.length, 0)
                      : " W"}
                  </span>
                </div>
                <div className="meter">
                  {devices.flatMap((d) =>
                    d.fields
                      .filter((f) => b || f.id === "power")
                      .map((f) => <i key={d.id + f.id} className={f.status} />),
                  )}
                </div>
                <small>
                  {b
                    ? ko("속성별 수신 상태", "Field status")
                    : ko(
                        sum.length + "대의 유효한 측정값",
                        sum.length + " current readings",
                      )}
                </small>
              </div>
            )}
            {stats}
            {layout !== 0 && path}
          </aside>
          <section id="inventory">
            <div className="tools">
              <h2>
                {ko("기기", "Devices")} <span>{list.length}</span>
              </h2>
              <button
                className="filter"
                aria-pressed={filter === 2}
                onClick={() => select(filter === 2 ? 0 : 2)}
              >
                <Clock3 size={15} />
                {ko("확인 필요", "Review")} {count}
              </button>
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
            </div>
            <div className="inventory">
              <div className="line headings">
                <span>{ko("기기 이름", "Name")}</span>
                <span>{b ? ko("속성", "Attribute") : ko("모델", "Model")}</span>
                <span>
                  {b ? ko("최근 값", "Value") : ko("소비전력", "Power")}
                </span>
                <span>{ko("상태", "Status")}</span>
                <span>{ko("마지막 수신", "Last report")}</span>
              </div>
              {list.map((d) => {
                const f =
                    d.fields.find((x) => x.status === state(d)) ?? d.fields[0],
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
                      {b
                        ? name(f?.id ?? "—")
                        : (d.model?.replace("_", "-") ?? "—")}
                    </span>
                    <strong>
                      {b && f?.status === "current" && f.value == null
                        ? ko("수신됨", "Received")
                        : reading(
                            b ? f : d.fields.find((x) => x.id === "power"),
                          )}
                    </strong>
                    {badge(state(d))}
                    <small>{age(f)}</small>
                    <ChevronRight size={16} className="more" />
                  </button>
                );
              })}
              {!list.length && (
                <div className="empty">
                  <Unplug />
                  {ko("표시할 기기가 없습니다.", "No matching devices")}
                  <Button variant="outline" onClick={reset}>
                    {ko("초기화", "Reset")}
                  </Button>
                </div>
              )}
            </div>
          </section>
        </div>
        <footer>
          {ko("연결", "Connections")} {connected} /{" "}
          {connections.filter((c) => c.status !== "disabled").length} ·{" "}
          {ko("읽기 전용", "Read only")}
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
            className="sheet"
            onCloseAutoFocus={(e) => {
              e.preventDefault();
              origin.current?.focus();
            }}
          >
            <Dialog.Title>
              {chosen?.name ?? ko("연결 상태", "Connections")}
            </Dialog.Title>
            <Dialog.Description>
              {chosen?.model ?? titles[doc.product]} ·{" "}
              {ko("읽기 전용", "Read only")}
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
            {chosen
              ? chosen.fields.map((f) => (
                  <div className="detail" key={f.id}>
                    <div>
                      {name(f.id)}
                      <small>{age(f)}</small>
                    </div>
                    <b>
                      {f.status === "current" && f.value == null
                        ? ko("수신됨", "Received")
                        : reading(f)}
                    </b>
                    {badge(f.status)}
                  </div>
                ))
              : connections.map((c) => (
                  <div className="detail" key={c.id}>
                    {name(c.id)}
                    {badge(c.status)}
                  </div>
                ))}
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
