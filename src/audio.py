"""Small wrappers around pactl for routing sound through Timber."""
import json
import os
import subprocess
from pathlib import Path

SINK = "timber"
SAVED = Path(__file__).resolve().parent.parent / "data" / "restore.json"
ENV = dict(os.environ, LC_ALL="C.UTF-8")


def pactl(*args):
    done = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=5, env=ENV)
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or f"pactl {args[0]} failed")
    return done.stdout.strip()


def listing(kind):
    return json.loads(pactl("-f", "json", "list", kind) or "[]")


def sinks():
    return listing("sinks")


def inputs():
    return listing("sink-inputs")


def default_sink():
    return pactl("get-default-sink")


def set_default(name):
    pactl("set-default-sink", name)


def usable(sink):
    name = sink["name"]
    return name != SINK and not name.startswith("backdrop")


def port(all_sinks, name):
    return next((s.get("active_port") for s in all_sinks if s["name"] == name), None)


def app_name(item):
    props = item.get("properties", {})
    return (props.get("application.name") or props.get("application.process.binary")
            or props.get("media.name") or "Unknown app")


def is_process(item, pid):
    return item.get("properties", {}).get("application.process.id") == str(pid)


def move(index, sink):
    try:
        pactl("move-sink-input", str(index), sink)
    except RuntimeError:
        pass


def create(output):
    SAVED.parent.mkdir(parents=True, exist_ok=True)
    SAVED.write_text(json.dumps({"output": output}))
    pactl("load-module", "module-null-sink", f"sink_name={SINK}", "rate=48000", "channels=2",
          "sink_properties=device.description=Timber monitor.channel-volumes=true")
    pactl("set-sink-volume", SINK, "100%")


def restore():
    """Give sound back to the real device and remove the Timber sink."""
    modules = [line.split("\t") for line in pactl("list", "short", "modules").splitlines()]
    ours = [m[0] for m in modules if len(m) > 2 and f"sink_name={SINK} " in m[2] + " "]
    if not ours:
        return
    all_sinks = sinks()
    names = [s["name"] for s in all_sinks if usable(s)]
    try:
        saved = json.loads(SAVED.read_text())["output"]
    except (OSError, ValueError, KeyError):
        saved = None
    default = default_sink()
    target = default if default in names else saved if saved in names else next(iter(names), None)
    if target:
        set_default(target)
        index = next((s["index"] for s in all_sinks if s["name"] == SINK), None)
        for item in inputs():
            if item["sink"] == index:
                move(item["index"], target)
    for module in ours:
        pactl("unload-module", module)
