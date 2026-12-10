# melobuds_taskbar_widget

**English** | [Português (Brasil)](README.pt-BR.md)

Lightweight, zero-dependency Linux system tray widget and CLI to monitor battery levels and control ANC / Game Mode on **QCY Melobuds ANC (HT05)** earbuds directly over BlueZ D-Bus.

## Preview

![Taskbar indicator](assets/tray-indicator.png)

![Tray menu](assets/tray-menu.png)

## Requirements

- Linux with BlueZ + AppIndicator/StatusNotifier tray host (tested on Ubuntu 24.04.5 LTS, GNOME Shell 46 + `ubuntu-appindicators`, BlueZ 5.72)
- System Python 3 with `python3-dbus` (CLI only) and `python3-gi` (`/usr/bin/python3`)

## Project Structure

```text
melobuds/
  i18n.py    # EN / PT-BR string tables & XDG language preference storage
  proto.py   # HT05 BLE advert & 0xA001 GATT TLV frame codec + MAC cache
  ble.py     # Short-lived BlueZ D-Bus GATT client for CLI actions
  cli.py     # Command-line interface (`python3 -m melobuds.cli`)
  tray.py    # Pure-Gio StatusNotifierItem + DBusMenu tray daemon (`python3 -m melobuds.tray`)
tests/
  test_proto.py
  test_tray.py
assets/
  tray-indicator.png
  tray-menu.png
README.pt-BR.md
```

## Tray Widget

Run directly in the background from the repo root:

```bash
nohup /usr/bin/python3 -m melobuds.tray --replace >/dev/null 2>&1 &
```

Install the login autostart entry (`~/.config/autostart/qcy-tray.desktop`, or `$XDG_CONFIG_HOME/autostart/qcy-tray.desktop`) pointing at your checkout:

```bash
/usr/bin/python3 -m melobuds.tray --install-autostart
```

Features:
- Displays battery % and active ANC / Game Mode (`G`) in the taskbar (`L` / `R` in tooltip & menu).
- Keeps a persistent BLE GATT link (auto-attaching when the earbuds connect) so toggles are instant and physical earbud taps update the tray in real time.
- Menu controls for `ANC`, `Transparency`, `Off (Normal)`, `ANC Scene & Level` (`Noisy` / `Commuting` / `Indoor` 1–3, `Transparency` 0–6), `Game Mode`, and `Wake BLE`.
- Language selector (`English` / `Português (Brasil)`) saved in `~/.config/qcy-ctl/config.json`, plus quick links for `About` (repository) and `Report a Bug` (GitHub issues).

## CLI Usage

```bash
# Scan for QCY BLE advertisements
/usr/bin/python3 -m melobuds.cli scan

# Show Classic BT + BLE GATT status (battery, ANC, game mode)
/usr/bin/python3 -m melobuds.cli status

# Set ANC / Transparency mode
/usr/bin/python3 -m melobuds.cli anc off
/usr/bin/python3 -m melobuds.cli anc noisy 3        # indoor | commuting | noisy (levels 1-3)
/usr/bin/python3 -m melobuds.cli anc transparency 4 # levels 0-6

# Toggle or set Game Mode
/usr/bin/python3 -m melobuds.cli game on
/usr/bin/python3 -m melobuds.cli game off
/usr/bin/python3 -m melobuds.cli game toggle
```

> **Note:** QCY earbuds stop BLE advertising after an idle timeout or while another app (such as the QCY phone app) holds the BLE control slot. If BLE is sleeping, close the phone app and use **Wake BLE** in the tray menu or briefly place the buds in the case and take them out.

## Tests

```bash
/usr/bin/python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
