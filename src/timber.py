#!/usr/bin/python3
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import audio

if __name__ == "__main__" and "--restore" in sys.argv:
    audio.restore()
    sys.exit(0)

import re

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

try:
    from gi.repository import GLibUnix
    signal_add = GLibUnix.signal_add
except (ImportError, AttributeError):
    signal_add = GLib.unix_signal_add

try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as Indicator
except (ValueError, ImportError):
    Indicator = None

from presets import DEFAULTS, EQ_LABELS, FACTORY

APP = Path(__file__).resolve().parent
STATE = APP.parent / "data" / "state.json"
MATUGEN = Path.home() / ".config/matugen/generated/waybar-colors.css"
PALETTE = {
    "bg": ("background", "surface"), "card": ("surface_container", "surface_container_high"),
    "fg": ("on_surface", "on_background", "foreground"), "primary": ("primary",),
    "onprimary": ("on_primary",), "soft": ("secondary_container", "primary_container"),
}
FALLBACK = {"bg": "#101010", "card": "#1b1b1b", "fg": "#ececec",
            "primary": "#f2f2f2", "onprimary": "#111111", "soft": "#3a3a3a"}

SOUND = [("clarity", "Clarity", "Crisp highs and presence"),
         ("bass", "Bass boost", "Deeper lows, audible on small speakers too"),
         ("dynamic", "Dynamic boost", "Lifts quiet parts, tames loud ones"),
         ("warmth", "Warmth", "Soft tube-like saturation"),
         ("dialogue", "Dialogue", "Pushes voices forward"),
         ("boost", "Volume boost", "Up to +12 dB with a limiter")]
SPACE = [("surround", "3D surround", "Virtual speakers around you, best on headphones"),
         ("width", "Stereo width", "Spreads instruments apart"),
         ("ambience", "Ambience", "Room reflections"),
         ("room", "Room size", "From small studio to big hall"),
         ("spin", "8D rotation", "Sound circles your head, headphones only"),
         ("speed", "8D speed", "How fast it circles"),
         ("karaoke", "Vocal remover", "Fades centre vocals for karaoke")]
FILTERS = ["None", "Underwater", "Next room", "Old radio", "Vinyl"]
LATENCIES = [("Low (20 ms)", 20), ("Balanced (45 ms)", 45), ("Safe (90 ms)", 90)]

CSS = """
window.timber {{ background: alpha({bg}, 0.88); color: {fg}; }}
window.timber label {{ color: {fg}; }}
window.timber label.title {{ font-size: 22px; font-weight: 800; letter-spacing: 1px; }}
window.timber label.dim {{ opacity: 0.55; font-size: 11px; }}
window.timber label.value {{ opacity: 0.7; font-size: 12px; }}
.card {{ background: alpha({card}, 0.85); border-radius: 20px; padding: 14px 16px; }}
window.timber button, popover button {{ background-image: none; background-color: alpha({fg}, 0.07);
  border: none; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none; color: {fg};
  border-radius: 99px; padding: 6px 13px; transition: all 180ms ease; }}
window.timber button:hover {{ background-color: alpha({primary}, 0.22); }}
window.timber button:checked {{ background-color: {primary}; }}
window.timber button:checked label {{ color: {onprimary}; }}
window.timber flowboxchild {{ padding: 0; }}
window.timber flowbox button {{ padding: 4px 8px; font-size: 12px; }}
window.timber stackswitcher button {{ border-radius: 0; }}
window.timber stackswitcher button:first-child {{ border-radius: 99px 0 0 99px; }}
window.timber stackswitcher button:last-child {{ border-radius: 0 99px 99px 0; }}
window.timber combobox button, window.timber entry {{ background-image: none;
  background-color: alpha({fg}, 0.07); color: {fg}; border: none; box-shadow: none; border-radius: 12px; }}
menu, popover, popover.background {{ background: {card}; color: {fg}; border-radius: 14px; }}
menu menuitem label {{ color: {fg}; }}
window.timber scale trough {{ background: alpha({fg}, 0.12); border: none; border-radius: 8px;
  min-height: 5px; min-width: 5px; }}
window.timber scale highlight {{ background: {primary}; border: none; border-radius: 8px; }}
window.timber scale slider {{ background: {primary}; border: none; box-shadow: none; min-width: 15px;
  min-height: 15px; border-radius: 99px; margin: -5px; transition: all 150ms ease; }}
window.timber scale slider:hover {{ box-shadow: 0 0 0 6px alpha({primary}, 0.18); }}
window.timber switch {{ background: alpha({fg}, 0.15); border: none; border-radius: 99px; }}
window.timber switch:checked {{ background: {primary}; }}
window.timber switch slider {{ background: {fg}; border: none; border-radius: 99px; box-shadow: none; }}
window.timber switch:checked slider {{ background: {onprimary}; }}
window.timber switch image {{ color: transparent; }}
window.timber scrolledwindow, window.timber viewport {{ background: transparent; border: none; }}
"""


def colors():
    found = dict(FALLBACK)
    try:
        defined = dict(re.findall(r"@define-color\s+([\w-]+)\s+([^;]+);", MATUGEN.read_text()))
    except OSError:
        return found
    for key, names in PALETTE.items():
        for name in names:
            value = defined.get(name, "").strip()
            if value.startswith(("#", "rgb")):
                found[key] = value
                break
    return found


def styled(widget, name):
    widget.get_style_context().add_class(name)
    return widget


def label(text, style=None, xalign=0.0):
    widget = Gtk.Label(label=text, xalign=xalign)
    return styled(widget, style) if style else widget


def card(spacing=10):
    return styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing), "card")


def scrolled(child):
    view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    view.add(child)
    return view


class Core:
    """Settings, audio routing and the engine process."""

    def __init__(self):
        try:
            self.state = json.loads(STATE.read_text())
        except (OSError, ValueError):
            self.state = {}
        self.params = dict(DEFAULTS, **self.state.get("params", {}))
        self.params["bypass"] = 0
        self.preset = self.state.get("preset", "Music")
        if "params" not in self.state:
            self.params.update(FACTORY["Music"])
        self.custom = self.state.setdefault("custom", {})
        self.profiles = self.state.setdefault("profiles", {})
        self.excluded = self.state.setdefault("excluded", [])
        self.latency = self.state.get("latency", 45)
        self.follow = self.state.get("follow", True)
        self.remember = self.state.get("remember", True)
        self.output = self.state.get("output")
        self.on = False
        self.engine = None
        self.watch = 0
        self.save_id = 0
        self.sync_id = 0
        self.crashes = 0
        self.port = None
        self.seen_sinks = set()
        self.seen_inputs = set()
        self.ui = None

    def save_soon(self):
        if not self.save_id:
            self.save_id = GLib.timeout_add(600, self.save)

    def save(self):
        self.save_id = 0
        self.state.update(params=self.params, preset=self.preset, latency=self.latency,
                          follow=self.follow, remember=self.remember, output=self.output)
        STATE.parent.mkdir(parents=True, exist_ok=True)
        temp = STATE.with_suffix(".tmp")
        temp.write_text(json.dumps(self.state, indent=1))
        temp.replace(STATE)
        return False

    def send(self, name, value):
        if self.engine and self.engine.poll() is None:
            try:
                self.engine.stdin.write(f"{name} {value:.4f}\n".encode())
                self.engine.stdin.flush()
            except OSError:
                pass

    def set(self, name, value):
        self.params[name] = value
        self.send(name, value)
        if name != "bypass":
            self.preset = "Custom"
            self.remember_profile()
            self.save_soon()

    def apply(self, name):
        values = self.custom.get(name) or FACTORY.get(name)
        if values is None:
            return False
        bypass = self.params["bypass"]
        self.params = dict(DEFAULTS, **values)
        self.params["bypass"] = bypass
        self.preset = name
        self.send_all()
        self.remember_profile()
        self.save_soon()
        return True

    def send_all(self):
        for name, value in self.params.items():
            self.send(name, value)

    def profile_key(self):
        return f"{self.output}:{self.port}"

    def remember_profile(self):
        if self.remember and self.output:
            params = {k: v for k, v in self.params.items() if k != "bypass"}
            self.profiles[self.profile_key()] = {"preset": self.preset, "params": params}

    def load_profile(self):
        saved = self.profiles.get(self.profile_key()) if self.remember else None
        if saved:
            bypass = self.params["bypass"]
            self.params = dict(DEFAULTS, **saved["params"])
            self.params["bypass"] = bypass
            self.preset = saved["preset"]
            self.send_all()

    def start(self):
        if self.on:
            return True
        try:
            audio.restore()
            sinks = audio.sinks()
            default = audio.default_sink()
            names = [s["name"] for s in sinks if audio.usable(s)]
            if default in names:
                self.output = default
            elif self.output not in names:
                if not names:
                    raise RuntimeError("No output device found")
                self.output = names[0]
            inputs = audio.inputs()
            index = {s["name"]: s["index"] for s in sinks}
            audio.create(self.output)
            self.on = True
            self.seen_sinks = set(names)
            self.port = audio.port(sinks, self.output)
            self.load_profile()
            self.run_engine()
            audio.set_default(audio.SINK)
            for item in inputs:
                if item["sink"] == index.get(self.output) and audio.app_name(item) not in self.excluded:
                    audio.move(item["index"], audio.SINK)
            self.listen()
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            self.stop()
            self.fail(f"Could not start: {error}")
            return False
        return True

    def stop(self):
        if self.watch:
            GLib.source_remove(self.watch)
            self.watch = 0
        self.stop_engine()
        try:
            audio.restore()
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            print(error, file=sys.stderr)
        self.on = False

    def fail(self, message):
        print(message, file=sys.stderr)
        if self.ui:
            self.ui.error = message
            self.ui.refresh()

    def run_engine(self):
        self.stop_engine()
        self.engine = subprocess.Popen(
            [str(APP / "engine"), f"{audio.SINK}.monitor", self.output, str(self.latency),
             str(APP / "timber.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        os.set_blocking(self.engine.stdout.fileno(), False)
        self.pending = b""
        self.watch = GLib.io_add_watch(
            self.engine.stdout.fileno(), GLib.PRIORITY_DEFAULT,
            GLib.IOCondition.IN | GLib.IOCondition.HUP, self.read_engine)
        self.send_all()
        self.send("meter", 1 if self.ui and self.ui.is_visible() else 0)

    def read_engine(self, fd, condition):
        try:
            data = os.read(fd, 65536)
        except BlockingIOError:
            return True
        if not data:
            self.watch = 0
            GLib.timeout_add(1000, self.engine_died, self.engine)
            return False
        self.pending += data
        *lines, self.pending = self.pending.split(b"\n")
        if lines and self.ui:
            self.ui.meter([float(v) for v in lines[-1].split()[1:]])
        return True

    def engine_died(self, process):
        if process is not self.engine or not self.on:
            return False
        self.crashes += 1
        if self.crashes > 3:
            self.stop()
            self.fail("The sound engine stopped. Check: journalctl --user -u pipewire-pulse")
        else:
            self.schedule_sync()
        return False

    def stop_engine(self):
        if self.watch:
            GLib.source_remove(self.watch)
            self.watch = 0
        if self.engine:
            try:
                self.engine.stdin.write(b"quit\n")
                self.engine.stdin.close()
            except OSError:
                pass
            try:
                self.engine.wait(1)
            except subprocess.TimeoutExpired:
                self.engine.kill()
                self.engine.wait()
            self.engine = None

    def listen(self):
        self.events = subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE,
                                       env=audio.ENV)
        os.set_blocking(self.events.stdout.fileno(), False)
        GLib.io_add_watch(self.events.stdout.fileno(), GLib.PRIORITY_DEFAULT,
                          GLib.IOCondition.IN | GLib.IOCondition.HUP, self.read_events,
                          self.events)

    def read_events(self, fd, condition, process):
        if process is not self.events or not self.on:
            process.kill()
            return False
        data = os.read(fd, 65536)
        if not data:
            GLib.timeout_add(2000, self.reconnect)
            return False
        if re.search(rb"on (server|sink|sink-input|card) #", data):
            self.schedule_sync()
        return True

    def reconnect(self):
        if self.on:
            self.stop()
            self.start()
            if self.ui:
                self.ui.refresh()
        return False

    def schedule_sync(self):
        if not self.sync_id:
            self.sync_id = GLib.timeout_add(350, self.sync)

    def sync(self):
        self.sync_id = 0
        if not self.on:
            return False
        try:
            self.route()
        except (OSError, RuntimeError, KeyError, ValueError, subprocess.SubprocessError) as error:
            print(f"sync: {error}", file=sys.stderr)
        if self.ui:
            self.ui.refresh()
        return False

    def route(self):
        sinks = audio.sinks()
        names = [s["name"] for s in sinks if audio.usable(s)]
        if audio.SINK not in [s["name"] for s in sinks]:
            self.on = False
            self.stop_engine()
            self.start()
            return
        default = audio.default_sink()
        added = [n for n in names if n not in self.seen_sinks]
        self.seen_sinks = set(names)
        target = self.output
        if default != audio.SINK and default in names:
            target = default
        elif added and self.follow:
            target = added[-1]
        elif target not in names:
            target = names[0] if names else None
        if target is None:
            return
        old = self.output
        port = audio.port(sinks, target)
        dead = self.engine is None or self.engine.poll() is not None
        if target != old or port != self.port:
            self.output, self.port = target, port
            self.load_profile()
            self.save_soon()
        if target != old or dead:
            self.run_engine()
        if default != audio.SINK:
            audio.set_default(audio.SINK)

        index = {s["name"]: s["index"] for s in sinks}
        current = set()
        for item in audio.inputs():
            current.add(item["index"])
            if self.engine and audio.is_process(item, self.engine.pid):
                if item["sink"] != index.get(self.output):
                    audio.move(item["index"], self.output)
                continue
            fresh = item["index"] not in self.seen_inputs
            moved_output = target != old and item["sink"] in (index.get(old), index.get(target))
            if audio.app_name(item) in self.excluded:
                if item["sink"] == index.get(audio.SINK):
                    audio.move(item["index"], self.output)
            elif (fresh or moved_output) and item["sink"] == index.get(self.output):
                audio.move(item["index"], audio.SINK)
        self.seen_inputs = current

    def choose_output(self, name):
        if name == self.output:
            return
        if not self.on:
            self.output = name
            audio.set_default(name)
        else:
            audio.set_default(name)
            self.schedule_sync()
        self.save_soon()

    def set_excluded(self, app, excluded):
        if excluded and app not in self.excluded:
            self.excluded.append(app)
        elif not excluded and app in self.excluded:
            self.excluded.remove(app)
        self.save_soon()
        if not self.on:
            return
        for item in audio.inputs():
            if audio.app_name(item) == app:
                audio.move(item["index"], self.output if excluded else audio.SINK)


class Spectrum(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self.set_size_request(-1, 96)
        self.values = [0.0] * 24
        self.peaks = [0.0] * 24
        self.tint = Gdk.RGBA(1, 1, 1, 1)
        self.fed = 0
        self.connect("draw", self.paint)
        GLib.timeout_add(60, self.settle)

    def settle(self):
        quiet = GLib.get_monotonic_time() - self.fed > 150000
        if quiet and self.get_mapped() and max(self.peaks) > 0.001:
            self.decay([0.0] * 24)
        return True

    def update(self, values):
        self.fed = GLib.get_monotonic_time()
        self.decay(values)

    def decay(self, values):
        for i, value in enumerate(values[:24]):
            self.values[i] = max(value, self.values[i] * 0.78)
            self.peaks[i] = max(self.values[i], self.peaks[i] - 0.015)
        self.queue_draw()

    def paint(self, _, context):
        width, height = self.get_allocated_width(), self.get_allocated_height()
        step = width / 24
        bar = step * 0.56
        for i, value in enumerate(self.values):
            x = i * step + (step - bar) / 2
            tall = max(bar, value * (height - 8))
            context.set_source_rgba(self.tint.red, self.tint.green, self.tint.blue, 0.35 + value * 0.65)
            self.pill(context, x, height - tall, bar, tall)
            if self.peaks[i] > 0.05:
                context.set_source_rgba(self.tint.red, self.tint.green, self.tint.blue, 0.6)
                self.pill(context, x, height - max(bar, self.peaks[i] * (height - 8)) - 6, bar, 3)

    @staticmethod
    def pill(context, x, y, w, h):
        radius = min(w, h) / 2
        context.new_sub_path()
        context.arc(x + w - radius, y + radius, radius, -1.5708, 0)
        context.arc(x + w - radius, y + h - radius, radius, 0, 1.5708)
        context.arc(x + radius, y + h - radius, radius, 1.5708, 3.1416)
        context.arc(x + radius, y + radius, radius, 3.1416, 4.7124)
        context.fill()


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, core):
        super().__init__(application=app, title="Timber")
        self.app, self.core = app, core
        self.error = ""
        self.busy = False
        styled(self, "timber")
        self.set_default_size(700, 800)
        self.set_default_icon_name("timber")
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=16)
        self.add(root)
        root.pack_start(self.header(), False, False, 0)

        screen_card = card()
        self.spectrum = Spectrum()
        screen_card.add(self.spectrum)
        self.outputs = Gtk.ComboBoxText()
        self.outputs.connect("changed", self.output_changed)
        screen_card.add(self.outputs)
        root.pack_start(screen_card, False, False, 0)

        self.chips = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=6,
                                 row_spacing=6, max_children_per_line=10)
        root.pack_start(self.chips, False, False, 0)

        self.scales = {}
        stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                          transition_duration=220)
        stack.add_titled(scrolled(self.sliders(SOUND)), "sound", "Sound")
        stack.add_titled(scrolled(self.space_page()), "space", "3D")
        stack.add_titled(self.equalizer(), "eq", "Equalizer")
        self.apps = card()
        stack.add_titled(scrolled(self.apps), "apps", "Apps")
        stack.add_titled(scrolled(self.settings()), "settings", "Settings")
        switcher = Gtk.StackSwitcher(stack=stack, halign=Gtk.Align.CENTER)
        root.pack_start(switcher, False, False, 0)
        root.pack_start(stack, True, True, 0)

        self.build_chips()
        self.connect("delete-event", lambda *_: self.hide() or True)
        self.connect("map", lambda *_: self.core.send("meter", 1) or self.refresh())
        self.connect("unmap", lambda *_: self.core.send("meter", 0))
        root.show_all()

    def header(self):
        row = Gtk.Box(spacing=12)
        try:
            logo = GdkPixbuf.Pixbuf.new_from_file_at_size(str(APP / "icons/timber.svg"), 44, 44)
            row.pack_start(Gtk.Image.new_from_pixbuf(logo), False, False, 0)
        except GLib.Error:
            pass
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        titles.add(label("Timber", "title"))
        self.status = label("", "dim")
        self.status.set_line_wrap(True)
        self.status.set_max_width_chars(48)
        titles.add(self.status)
        row.pack_start(titles, True, True, 0)
        self.power = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.power.connect("notify::active", lambda s, _: self.busy or self.app.power(s.get_active()))
        row.pack_end(self.power, False, False, 0)
        self.original = Gtk.ToggleButton(label="Original", valign=Gtk.Align.CENTER,
                                         tooltip_text="Compare with the untouched sound (B)")
        self.original.connect("toggled", lambda b: self.busy or self.app.bypass(b.get_active()))
        row.pack_end(self.original, False, False, 0)
        return row

    def slider(self, key, name, tip):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        top = Gtk.Box()
        top.pack_start(label(name), False, False, 0)
        value = label("", "value", 1.0)
        top.pack_end(value, False, False, 0)
        box.add(top)
        box.add(label(tip, "dim"))
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        scale.set_draw_value(False)

        def changed(widget):
            value.set_text(f"{widget.get_value():.0f}%")
            if not self.busy:
                self.core.set(key, widget.get_value() / 100)
                self.mark_chips()

        scale.connect("value-changed", changed)
        scale.connect("button-press-event", self.reset_on_double, key, 100)
        scale.connect("scroll-event", lambda *_: True)
        box.add(scale)
        self.scales[key] = (scale, 100)
        return box

    def reset_on_double(self, scale, event, key, factor):
        if event.type == Gdk.EventType._2BUTTON_PRESS:
            scale.set_value(DEFAULTS[key] * factor)
            return True
        return False

    def sliders(self, rows):
        box = card(12)
        for row in rows:
            box.add(self.slider(*row))
        return box

    def space_page(self):
        box = self.sliders(SPACE)
        row = Gtk.Box(spacing=10)
        row.pack_start(label("Fun filter"), False, False, 0)
        self.filter = Gtk.ComboBoxText()
        for name in FILTERS:
            self.filter.append_text(name)
        self.filter.connect("changed", self.filter_changed)
        row.pack_end(self.filter, False, False, 0)
        box.add(row)
        return box

    def filter_changed(self, combo):
        if not self.busy:
            self.core.set("filter", combo.get_active())
            self.mark_chips()

    def equalizer(self):
        box = card()
        row = Gtk.Box(homogeneous=True, spacing=4)
        for key, name in [("preamp", "Pre")] + [(f"eq{i}", n) for i, n in enumerate(EQ_LABELS)]:
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            value = label("", "value", 0.5)
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, -12, 12, 0.5)
            scale.set_inverted(True)
            scale.set_draw_value(False)
            scale.add_mark(0, Gtk.PositionType.LEFT, None)

            def changed(widget, key=key, value=value):
                value.set_text(f"{widget.get_value():+.0f}" if widget.get_value() else "0")
                if not self.busy:
                    self.core.set(key, widget.get_value())
                    self.mark_chips()

            scale.connect("value-changed", changed)
            scale.connect("button-press-event", self.reset_on_double, key, 1)
            column.add(value)
            column.pack_start(scale, True, True, 0)
            column.add(label(name, "dim", 0.5))
            row.add(column)
            self.scales[key] = (scale, 1)
        box.pack_start(row, True, True, 0)
        flat = Gtk.Button(label="Reset equalizer", halign=Gtk.Align.CENTER)
        flat.connect("clicked", lambda _: [self.scales[k][0].set_value(0) for k in
                                           ["preamp"] + [f"eq{i}" for i in range(10)]])
        box.add(flat)
        return box

    def settings(self):
        box = card(14)

        def toggle(text, tip, value, on_change):
            row = Gtk.Box(spacing=12)
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            words.add(label(text))
            words.add(label(tip, "dim"))
            row.pack_start(words, True, True, 0)
            switch = Gtk.Switch(active=value, valign=Gtk.Align.CENTER)
            switch.connect("notify::active", lambda s, _: on_change(s.get_active()))
            row.pack_end(switch, False, False, 0)
            box.add(row)

        def follow(value):
            self.core.follow = value
            self.core.save_soon()

        def remember(value):
            self.core.remember = value
            self.core.remember_profile()
            self.core.save_soon()

        toggle("Switch to new devices", "Move to headphones or Bluetooth when they connect",
               self.core.follow, follow)
        toggle("Remember sound per device", "Speakers and headphones keep their own settings",
               self.core.remember, remember)

        row = Gtk.Box(spacing=10)
        row.pack_start(label("Buffer"), False, False, 0)
        combo = Gtk.ComboBoxText()
        for name, value in LATENCIES:
            combo.append(str(value), name)
        combo.set_active_id(str(self.core.latency))

        def latency(widget):
            self.core.latency = int(widget.get_active_id())
            self.core.save_soon()
            if self.core.on:
                self.core.run_engine()

        combo.connect("changed", latency)
        row.pack_end(combo, False, False, 0)
        box.add(row)
        box.add(label("Raise the buffer if you hear crackles.", "dim"))
        return box

    def build_chips(self):
        for child in self.chips.get_children():
            child.destroy()
        self.buttons = {}
        for name in list(FACTORY) + list(self.core.custom):
            chip = Gtk.ToggleButton(label=name)
            chip.connect("toggled", self.chip_toggled, name)
            if name in self.core.custom:
                chip.set_tooltip_text("Right click to delete")
                chip.connect("button-press-event", self.chip_menu, name)
            self.buttons[name] = chip
            self.chips.add(chip)
        save = Gtk.Button(label="+ Save")
        save.connect("clicked", self.save_preset)
        self.chips.add(save)
        self.chips.show_all()

    def chip_toggled(self, chip, name):
        if not self.busy:
            self.core.apply(name)
            self.refresh()

    def chip_menu(self, chip, event, name):
        if event.button != 3:
            return False
        del self.core.custom[name]
        self.core.save_soon()
        GLib.idle_add(lambda: self.build_chips() or self.refresh())
        return True

    def save_preset(self, button):
        dialog = Gtk.Dialog(title="Save preset", transient_for=self, modal=True)
        styled(dialog, "timber")
        entry = Gtk.Entry(placeholder_text="Preset name", activates_default=True, margin=14)
        dialog.get_content_area().add(entry)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        name = entry.get_text().strip() if dialog.run() == Gtk.ResponseType.OK else ""
        dialog.destroy()
        if name and name not in FACTORY:
            self.core.custom[name] = {k: v for k, v in self.core.params.items() if k != "bypass"}
            self.core.preset = name
            self.core.save_soon()
            self.build_chips()
            self.refresh()

    def mark_chips(self):
        busy, self.busy = self.busy, True
        for name, chip in self.buttons.items():
            chip.set_active(name == self.core.preset)
        self.busy = busy

    def output_changed(self, combo):
        if not self.busy and combo.get_active_id():
            self.core.choose_output(combo.get_active_id())

    def refresh(self):
        self.busy = True
        core = self.core
        self.power.set_active(core.on)
        self.original.set_active(bool(core.params["bypass"]))
        for key, (scale, factor) in self.scales.items():
            scale.set_value(core.params[key] * factor)
        self.filter.set_active(int(core.params["filter"]))
        self.mark_chips()
        try:
            sinks = [s for s in audio.sinks() if audio.usable(s)]
            current = core.output or audio.default_sink()
            self.outputs.remove_all()
            for sink in sinks:
                self.outputs.append(sink["name"], sink.get("description") or sink["name"])
            self.outputs.set_active_id(current)
            self.list_apps()
            if core.on:
                self.error = ""
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            self.error = str(error)
        state = "Enhancing all sound" if core.on else "Off, sound is untouched"
        if core.on and core.params["bypass"]:
            state = "Playing the original sound"
        self.status.set_text(self.error or state)
        self.busy = False
        self.app.update_tray()

    def list_apps(self):
        apps = {audio.app_name(i) for i in audio.inputs()
                if not (self.core.engine and audio.is_process(i, self.core.engine.pid))}
        for child in self.apps.get_children():
            child.destroy()
        self.apps.add(label("Turn an app off to keep its sound untouched.", "dim"))
        for app in sorted(apps | set(self.core.excluded), key=str.lower):
            row = Gtk.Box(spacing=10)
            row.pack_start(label(app), True, True, 0)
            if app not in apps:
                row.pack_start(label("not playing", "dim"), False, False, 0)
            switch = Gtk.Switch(active=app not in self.core.excluded)
            switch.connect("notify::active",
                           lambda s, _, app=app: self.core.set_excluded(app, not s.get_active()))
            row.pack_end(switch, False, False, 0)
            self.apps.add(row)
        self.apps.show_all()

    def meter(self, values):
        found, tint = self.get_style_context().lookup_color("timber_primary")
        if found:
            self.spectrum.tint = tint
        self.spectrum.update(values)


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.ullamua.Timber",
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.core = None
        self.window = None
        self.tray = None
        self.quiet = False
        self.provider = Gtk.CssProvider()

    def load_css(self):
        palette = colors()
        sheet = f"@define-color timber_primary {palette['primary']};\n" + CSS.format(**palette)
        self.provider.load_from_data(sheet.encode())
        if self.window:
            self.window.queue_draw()
        return False

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.load_css()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        if MATUGEN.parent.is_dir():
            self.monitor = Gio.File.new_for_path(str(MATUGEN.parent)).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.monitor.connect("changed", lambda *_: GLib.timeout_add(250, self.load_css))
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal_add(GLib.PRIORITY_HIGH, number, lambda: self.quit() or True)
        self.hold()
        self.core = Core()
        self.make_tray()
        self.window = Window(self, self.core)
        self.core.ui = self.window
        self.window.connect("key-press-event", self.key)
        if self.core.state.get("power", True):
            self.try_start(8)
        self.window.refresh()

    def try_start(self, attempts):
        if not self.core.start() and attempts > 1:
            GLib.timeout_add(2000, self.try_start, attempts - 1)
        self.window and self.window.refresh()
        return False

    def make_tray(self):
        if not Indicator:
            return
        self.tray = Indicator.Indicator.new_with_path(
            "timber", "timber-on", Indicator.IndicatorCategory.APPLICATION_STATUS, str(APP / "icons"))
        self.tray.set_status(Indicator.IndicatorStatus.ACTIVE)
        self.tray.set_title("Timber")
        menu = Gtk.Menu()

        def item(text, action, kind=Gtk.MenuItem):
            entry = kind(label=text)
            entry.connect("activate", action)
            menu.append(entry)
            return entry

        show = item("Open Timber", lambda _: self.window.present())
        self.tray_power = item("Enhance", lambda i: self.quiet or self.power(i.get_active()),
                               Gtk.CheckMenuItem)
        self.tray_original = item("Original sound", lambda i: self.quiet or self.bypass(i.get_active()),
                                  Gtk.CheckMenuItem)
        presets = item("Presets", lambda _: None)
        self.tray_presets = Gtk.Menu()
        presets.set_submenu(self.tray_presets)
        menu.append(Gtk.SeparatorMenuItem())
        item("Quit", lambda _: self.quit())
        menu.show_all()
        self.tray.set_menu(menu)
        self.tray.set_secondary_activate_target(show)

    def update_tray(self):
        if not self.tray:
            return
        self.quiet = True
        core = self.core
        self.tray.set_icon_full("timber-on" if core.on and not core.params["bypass"] else "timber-off",
                                "Timber")
        self.tray_power.set_active(core.on)
        self.tray_original.set_active(bool(core.params["bypass"]))
        names = list(FACTORY) + list(core.custom)
        entries = self.tray_presets.get_children()
        if [e.get_label() for e in entries] != names:
            for entry in entries:
                entry.destroy()
            for name in names:
                entry = Gtk.CheckMenuItem(label=name, draw_as_radio=True)
                entry.connect("activate", self.tray_preset, name)
                self.tray_presets.append(entry)
            self.tray_presets.show_all()
        for entry in self.tray_presets.get_children():
            entry.set_active(entry.get_label() == core.preset)
        self.quiet = False

    def tray_preset(self, entry, name):
        if not self.quiet:
            self.core.apply(name)
            self.window.refresh()

    def power(self, on):
        if on:
            self.core.crashes = 0
            self.core.start()
        else:
            self.core.stop()
        self.core.state["power"] = on
        self.core.save_soon()
        self.window.refresh()

    def bypass(self, on):
        self.core.set("bypass", 1 if on else 0)
        self.window.refresh()

    def key(self, window, event):
        if isinstance(window.get_focus(), Gtk.Entry):
            return False
        name = Gdk.keyval_name(event.keyval)
        if name == "Escape":
            window.hide()
        elif name in ("b", "B"):
            self.bypass(not self.core.params["bypass"])
        elif name == "space":
            self.power(not self.core.on)
        else:
            return False
        return True

    def do_command_line(self, command_line):
        args = command_line.get_arguments()[1:]
        action = args[0] if args else "show"
        if action == "show":
            self.window.present()
        elif action == "toggle":
            self.power(not self.core.on)
        elif action == "bypass":
            self.bypass(not self.core.params["bypass"])
        elif action == "preset":
            wanted = " ".join(args[1:]).lower()
            for name in list(FACTORY) + list(self.core.custom):
                if name.lower() == wanted:
                    self.core.apply(name)
                    self.window.refresh()
                    break
        elif action == "quit":
            self.quit()
        elif action != "hidden":
            self.window.present()
        return 0

    def do_shutdown(self):
        if self.core:
            self.core.stop()
            self.core.save()
        Gtk.Application.do_shutdown(self)


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
