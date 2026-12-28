import argparse
import json
from pathlib import Path

from .adapters.edgepack import generate
from .adapters.ha import inventory
from .adapters.mqtt import discovery
from .adapters.rules import cli, sync
from .adapters.setup import input_definition, scan, write_snapshot
from .model import validate
from .service import serve


def main():
    p = argparse.ArgumentParser(prog="capbridge")
    p.add_argument("-c", "--config", default="config.json")
    p.add_argument("--cli", default="smartthings")
    commands = p.add_subparsers(dest="verb", required=True)
    for v in ("serve", "doctor", "status", "check", "scan-st", "input-definition"):
        commands.add_parser(v)
    for name in ("bindings", "compare", "compare-events"):
        commands.add_parser(name).add_argument("input")
    commands.add_parser("observation")
    commands.add_parser("probe")
    dashboard = commands.add_parser("dashboard")
    source = dashboard.add_mutually_exclusive_group()
    dashboard.add_argument("--setup-config", type=Path)
    dashboard.add_argument("--inventory", type=Path)
    commands.add_parser("sample-inventory").add_argument("output", type=Path)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--report", type=Path)
    dashboard.add_argument("--ui-dir", type=Path)
    dashboard.add_argument("--port", type=int, default=8765)
    init = commands.add_parser("init")
    init.add_argument("directory")
    init.add_argument("--instance", required=True)
    init.add_argument("--listen", required=True)
    init.add_argument("--hub", required=True)
    init.add_argument("--port", type=int, default=18443)
    commands.add_parser("scan-ha").add_argument("registry")
    commands.add_parser("snapshot").add_argument("output")
    for action in ("backup", "restore"):
        commands.add_parser(action).add_argument("destination")
    commands.add_parser("review").add_argument("request")
    catalog = commands.add_parser("catalog")
    catalog.add_argument("registry")
    catalog.add_argument("output")
    catalog.add_argument("--driver")
    catalog.add_argument("--apply-metadata", action="store_true")
    onboard = commands.add_parser("add")
    onboard.add_argument("output")
    onboard.add_argument("ids", nargs="+")
    onboard.add_argument("--ha-registry")
    onboard.add_argument("--smartthings", action="store_true")
    build = commands.add_parser("package")
    build.add_argument("root")
    build.add_argument("target")
    provision = commands.add_parser("rules")
    provision.add_argument("driver")
    provision.add_argument("journal")
    for flag in ("apply", "control", "prune", "remove"):
        provision.add_argument("--" + flag, action="store_true")
    cleanup = commands.add_parser("cleanup")
    cleanup.add_argument("--apply", action="store_true")
    watch = commands.add_parser("watch")
    watch.add_argument("output", type=Path)
    watch.add_argument("--interval", type=int, default=0)
    watch.add_argument("--driver")
    watch.add_argument("--journal", type=Path)
    watch.add_argument("--apply", action="store_true")
    opts = p.parse_args()
    if opts.verb == "cleanup":
        from .watch import cleanup

        cleanup(Path(opts.config), opts.apply)
        return
    if opts.verb == "watch":
        from .watch import watch_devices

        watch_devices(opts)
        return
    if opts.verb == "sample-inventory":
        from .guided import sample

        sample(opts.output)
        return
    if opts.verb == "dashboard":
        from .dashboard import run

        if not 1 <= opts.port <= 65535:
            p.error("choose a valid dashboard port")
        from .guided import Setup

        if opts.setup_config and opts.demo:
            p.error("demo mode cannot edit configuration")
        if opts.inventory and not opts.setup_config:
            p.error("inventory requires --setup-config")
        if not (opts.setup_config or opts.demo or opts.report):
            p.error("choose --demo, --report or --setup-config")
        setup = Setup(opts.setup_config, opts.inventory) if opts.setup_config else None
        run(opts.report, opts.ui_dir, opts.port, setup)
        return
    if opts.verb in ("backup", "restore"):
        from .recovery import copy_install

        copy_install(opts.config, opts.destination, restore=opts.verb == "restore")
        return
    if opts.verb == "init":
        from .provision import initialize

        initialize(opts.directory, opts.listen, opts.hub, opts.instance, opts.port)
        return
    if opts.verb == "input-definition":
        print(json.dumps(input_definition()))
        return
    if opts.verb == "scan-ha":
        print(
            json.dumps(
                inventory(json.loads(Path(opts.registry).read_text())["data"]["entities"])
            )
        )
        return
    if opts.verb == "scan-st":
        print(json.dumps(list(scan(cli(opts.cli, ["devices"]))), ensure_ascii=False))
        return
    cfg = json.loads(Path(opts.config).read_text(encoding="utf-8-sig"))
    validate(cfg)
    if opts.verb in ("bindings", "compare", "compare-events", "observation"):
        from .audit import bindings, compare, observation, reconcile_samples

        if opts.verb == "observation":
            result = observation(cfg)
        else:
            fn = {
                "bindings": bindings,
                "compare": compare,
                "compare-events": reconcile_samples,
            }[opts.verb]
            result = fn(cfg, json.loads(Path(opts.input).read_text(encoding="utf-8-sig")))
        print(json.dumps(result))
        return
    if opts.verb == "probe":
        from .adapters.setup import probe

        result = probe(cfg, opts.cli)
        print(json.dumps(result))
        if not result["complete"]:
            raise SystemExit(1)
        return
    if opts.verb in ("doctor", "status"):
        from .doctor import inspect, status

        result = inspect(cfg) if opts.verb == "doctor" else status(cfg)
        print(json.dumps(result))
        if result.get("issues") or result.get("stale"):
            raise SystemExit(1)
        return
    if opts.verb == "review":
        from .catalog import review

        print(
            json.dumps(
                review(cfg, json.loads(Path(opts.request).read_text(encoding="utf-8-sig")))
            )
        )
    elif opts.verb == "catalog":
        from collections import Counter

        from .catalog import sync_metadata
        from .extensions import reconcile

        if opts.apply_metadata and (not opts.driver or cfg.get("mode") != "active"):
            p.error("metadata changes require active mode and the installation driver ID")
        report = reconcile(cfg, json.loads(Path(opts.registry).read_text(encoding="utf-8-sig")))
        if opts.apply_metadata and any(
            action.startswith("review-") for action in report.values()
        ):
            p.error("resolve device conflicts before metadata writes")
        with Path(opts.output).open("x", encoding="utf-8") as f:
            if opts.driver:
                print(
                    "metadata", sync_metadata(cfg, opts.driver, opts.cli, opts.apply_metadata)
                )
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        print(dict(Counter(report.values())))
    elif opts.verb == "add":
        from .onboard import extend

        ha = (
            json.loads(Path(opts.ha_registry).read_text(encoding="utf-8-sig"))["data"][
                "entities"
            ]
            if opts.ha_registry
            else []
        )
        st = cli(opts.cli, ["devices", "-l", cfg["location"]]) if opts.smartthings else []
        result = extend(cfg, ha, st, opts.ids)
        with Path(opts.output).open("x", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        print("selected", len(result))
    elif opts.verb == "package":
        generate(cfg, opts.target, opts.root)
    elif opts.verb == "serve":
        serve(opts.config)
    elif opts.verb == "rules":
        print(
            sync(
                cfg,
                opts.driver,
                opts.cli,
                opts.journal,
                apply=opts.apply,
                control=opts.control,
                prune=opts.prune,
                remove=opts.remove,
            )
        )
    elif opts.verb == "snapshot":
        write_snapshot(cfg, opts.cli, opts.output)
    else:
        print("devices", len(cfg["devices"]), "discovery", len(discovery(cfg)))


if __name__ == "__main__":
    main()
