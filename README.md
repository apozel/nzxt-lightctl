# nzxt-lightctl

Linux LED controller for NZXT Function keyboards. The CLI has no extra runtime dependencies.

> **Status**: Works with NZXT Function TKL ANSI and Function 2 MiniTKL ISO (German layout). Other variants are defined but untested.

## Supported Devices

### NZXT Function (2022)

| Keyboard | USB PID | Zones | Status |
|---|---|---|---|
| Function TKL (ANSI) | `2104` | 8 | Tested |
| Function TKL (ISO) | `2107` | 8 | Untested |
| Function Full-size (ANSI) | `2103` | 10 | Untested |
| Function Full-size (ISO) | `2106` | 10 | Untested |
| Function MiniTKL (ANSI) | `2105` | 8 | Untested |
| Function MiniTKL (ISO) | `2108` | 8 | Untested |

### NZXT Function 2 (2023–2024)

| Keyboard | USB PID | Zones | Status |
|---|---|---|---|
| Function 2 MiniTKL (ISO) | `2137` | 8 | Tested |
| Function 2 MiniTKL (ANSI) | unknown | 8 | PID not yet observed |
| Function 2 Full-size (ANSI/ISO) | unknown | 10 | PID not yet observed |

The Function 2 uses the same HID transport as the original Function (interface 1, report ID `0x43`, 64-byte reports) and is compatible with the same zone protocol.

All devices share USB VID `1E71` (NZXT).

## Prerequisites

- Linux (uses `/dev/hidraw` and systemd/udev)
- [Rust toolchain](https://rustup.rs/) (for building)

## Install

```bash
git clone https://github.com/dyllybot/nzxt-lightctl.git
cd nzxt-lightctl
cargo build --release
sudo cp target/release/nzxt-lightctl /usr/local/bin/
```

## Setup

Install the udev rule (device permissions) and systemd service (auto-apply your saved color on plug-in):

```bash
sudo nzxt-lightctl install-service
```

Then unplug and replug the keyboard.

To remove:

```bash
sudo nzxt-lightctl uninstall-service
```

## Usage

### Graphical interface

The optional desktop interface requires Python 3.11 or newer and PyQt6
(`python3-pyqt6` on Debian/Ubuntu, with a Python version that meets the requirement).
Open it from a graphical session with:

```bash
nzxt-lightctl gui
# From a source checkout
cargo run -- gui
```

Choose a solid color, a rainbow, individual zone colors, or off. You can click a
zone in the keyboard preview to edit it. To change one zone from a uniform
base, choose the solid color first, then select the zone and choose its color.
**Éteindre la zone** sets just that zone to black. On the original Function MiniTKL,
use **Luminosité** to preview a level between 0% and 100%. Click **Appliquer au clavier**
to send the colors and any pending brightness change. Check **Mémoriser ce réglage**
before applying to save the settings in the same config file the CLI and plug-in service use.

The preview works with the keyboard unplugged. After reconnecting, click
**Actualiser** to detect the keyboard and enable applying changes. Device access
uses the same udev setup as the CLI.

Open **Diagnostic LED** to test a single LED with a temporary color while the
other LEDs are off. The diagram highlights the selected key in purple and the
other keys in its current zone in blue. **Afficher les numéros LED** replaces
the key labels with LED numbers and marks unidentified keys with `?`.
Try the suggested LED number or step
through the available numbers. Once the physical key lights up, choose a
destination zone and click **Enregistrer l’affectation**. **Rétablir
l’affectation d’origine** resets the selected assignment. After a test or a
mapping change, closing the diagnostic reapplies the colors from the main preview.
Use **Éteindre cette touche** in the diagnostic to keep its LED off across
lighting modes. **Rallumer cette touche** restores its zone color.
To swap two LED numbers, select one key, enter the other key's LED number, and
click **Échanger**. Each key keeps its custom zone and on/off setting.

Assignments are saved per USB product ID in `mapping-<pid>.toml` alongside the
lighting configuration. The CLI and plug-in service apply them when setting
colors. The original MiniTKL ISO diagram uses French AZERTY legends and shows the
default rainbow in vertical bands where LED positions are known.

### Command line

```bash
# Set all zones to a color (hex or named)
nzxt-lightctl set --color red
nzxt-lightctl set --color ff4500

# Rainbow pattern across zones
nzxt-lightctl set --rainbow

# Set specific zones
nzxt-lightctl set --zone esc-row red --zone ctrl-row blue

# Change only the brightness on the original Function MiniTKL
nzxt-lightctl brightness 50

# Turn off LEDs
nzxt-lightctl off

# Save a setting to auto-apply on plug-in
nzxt-lightctl set --color purple --save
# On the original Function MiniTKL, include brightness in the saved setting
nzxt-lightctl set --color purple --brightness 50 --save

# Apply saved config
nzxt-lightctl apply

# List zones for your keyboard
nzxt-lightctl zones

# List available named colors
nzxt-lightctl colors

# Show device info and saved config
nzxt-lightctl status
```

### Named Colors

red, green, blue, white, purple, cyan, yellow, orange, pink, magenta, teal, lime, coral, ice, gold, lavender

### Zones (TKL)

| Zone | Region |
|---|---|
| esc-row | Esc, F1-F6 area |
| number-row | F7-F12, number row |
| tab-row | Tab row |
| caps-row | Caps Lock row |
| shift-row | Shift row |
| ctrl-row | Ctrl, Alt, Space row |
| nav-cluster | Ins, Del, PgUp, PgDn |
| arrows | Arrow keys area |

Full-size variants add `numpad-upper` and `numpad-lower` zones.
On the original Function MiniTKL, F13 and the NZXT key belong to `nav-cluster`.

## How It Works

NZXT Function keyboards expose a vendor-specific HID interface for LED control. This tool sends HID output reports (report ID `0x43`, 64-byte packets) to the `/dev/hidraw` device on interface 1.

This tool controls LEDs by zone. Each zone covers a row or region of the keyboard. The protocol was reverse-engineered from [SignalRGB plugins](https://gitlab.com/signalrgb/signal-plugins/-/tree/master/Plugins/Nzxt/Peripheral%20Protocol), including the [navigation mask for the original MiniTKL](https://gitlab.com/signalrgb/signal-plugins/-/blob/master/Plugins/Nzxt/Peripheral%20Protocol/NZXT_Function_MiniTKL_Keyboard.js).

### Config

Settings are stored at `~/.config/nzxt-lightctl/config.toml`. The systemd service reads this file to restore your LED state when the keyboard is plugged in.

## Contributing

If you have a different NZXT Function variant (ISO, Full-size, MiniTKL) and can test it, reports and PRs are welcome. The protocol is identical across variants — only zone counts and minor mapping bytes differ.

## License

MIT
