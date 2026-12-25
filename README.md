<div align="center">

<img src="src/icons/timber.svg" width="96" alt="Timber icon">

# Timber

**Make everything on your Linux PC sound better.**<br>
A small, system wide sound enhancer and a free alternative to FxSound.

[![License: MIT](https://img.shields.io/badge/license-MIT-black)](LICENSE)
![Platform: Linux](https://img.shields.io/badge/platform-Linux-black)
![GTK 3](https://img.shields.io/badge/GTK-3-black)

<img src="screenshots/hero.png" alt="Timber in its default black and white theme and a Matugen theme">

</div>

## Why this exists

I liked what [FxSound](https://www.fxsound.com/) does, but there is no Linux version. So I made Timber, mostly for my own personal use on Arch and Hyprland. I am sharing it in case it helps someone else too.

Since it is a personal project, expect it to fit my setup best. Issues and ideas are welcome, but I can't promise quick replies.

## What it can do

**Sound**
- Works on all your system audio, no per app setup
- Clarity, bass boost, dynamic boost, warmth and dialogue controls
- Volume boost up to +12 dB, with a limiter to avoid harsh clipping
- 10 band equalizer with a preamp

**3D and fun**
- Virtual 3D surround and stereo widening
- Ambience with adjustable room size
- 8D rotation with adjustable speed
- Vocal remover for karaoke
- Underwater, Next room, Old radio and Vinyl filters

**Everyday comfort**
- 19 built in presets (Music, Movies, Gaming, Voice, Laptop, Night and more), plus your own
- Live spectrum visualizer
- "Original" button to compare with the untouched sound
- Tray icon, so it keeps running in the background
- Remembers separate settings for speakers, headphones and other devices
- Switches to new devices when you plug them in
- Lets you exclude specific apps
- Follows your [Matugen](https://github.com/InioX/matugen) colors, or stays black and white without it

The surround effect is a virtual one made in software. It is not Dolby Atmos.

<img src="screenshots/tour.png" alt="Equalizer, per app and settings tabs">

## Setup

You need Linux with **PipeWire** and `pipewire-pulse`, which most modern distros already use.

### 1. Install the requirements

Arch and Arch based distros:

```bash
sudo pacman -S --needed git gcc pkgconf libpulse python-gobject gtk3 python-cairo libayatana-appindicator librsvg
```

Debian and Ubuntu (not tested by me):

```bash
sudo apt install git gcc pkg-config libpulse-dev pulseaudio-utils python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 librsvg2-common
```

Fedora (not tested by me):

```bash
sudo dnf install git gcc pkgconf-pkg-config pulseaudio-libs-devel pulseaudio-utils python3-gobject python3-cairo gtk3 libayatana-appindicator-gtk3 librsvg2
```

### 2. Get Timber

```bash
git clone https://github.com/ullamua/Timber.git
cd Timber
./install.sh
```

This installs into `~/.local/share/timber` and builds the sound engine on your machine. No root needed.

Want it somewhere else? Set the folder first:

```bash
TIMBER_HOME="$HOME/Apps/Timber" ./install.sh
```

### 3. Open it

Search for **Timber** in your app launcher, or run `timber`. If your shell can't find the command, add `~/.local/bin` to your `PATH`.

### 4. Start it at login (optional)

On Hyprland, add this to your config:

```
exec-once = ~/.local/bin/timber hidden
```

On other desktops, add `timber hidden` to your startup apps. The tray icon needs a system tray, such as the `tray` module in Waybar.

## Using it

| Key or action | What it does |
| --- | --- |
| `Space` | Turn enhancing on or off |
| `B` | Compare with the original sound |
| `Esc` | Hide the window to the tray |
| Double click a slider | Reset it |
| `+ Save` | Save your current sound as a preset |
| Right click your preset | Delete it |

You can also control it from a terminal or a keybind:

```bash
timber toggle
timber bypass
timber preset movies
timber quit
```

## Good to know

- While it is on, Timber creates a virtual output called `Timber` and sends your sound through it. Turning it off or quitting gives your audio back to your real device.
- Hear crackles? Raise the buffer in **Settings**.
- For Matugen colors, Timber reads `~/.config/matugen/generated/waybar-colors.css`.

## Updating and removing

```bash
git pull && ./install.sh
```

```bash
./uninstall.sh
./uninstall.sh --purge
```

The first keeps your settings, `--purge` removes them too. If you used `TIMBER_HOME`, set it again here.

## Credits

- [FxSound](https://www.fxsound.com/) ([source](https://github.com/fxsound2/fxsound-app)) is the inspiration for Timber. The General, Music, Voice, Streaming, TV, Bass Boost and Volume Boost presets use values from FxSound's preset files. FxSound is licensed under AGPL-3.0.
- Timber is an independent project. It is not affiliated with or endorsed by FxSound.

## License

Timber is released under the [MIT License](LICENSE).
