# melobuds_taskbar_widegt

Lightweight Linux system tray widget and CLI to monitor battery levels and control ANC / Game Mode on **QCY Melobuds ANC (HT05)** earbuds directly over BlueZ D-Bus, with zero external Python dependencies.

## Requirements

- Linux with BlueZ + AppIndicator/StatusNotifier tray host (tested on Ubuntu 24.04.5 LTS, GNOME Shell 46 + `ubuntu-appindicators`, BlueZ 5.72)
- System Python 3 with `python3-dbus` and `python3-gi` (`/usr/bin/python3`)

## Tray Widget

Run directly in the background:

```bash
nohup /usr/bin/python3 /home/zetta/bluetooth-app/qcy_tray.py >/dev/null 2>&1 &
```

Features:
- Displays battery % and active ANC / Game Mode (`G`) in the taskbar (`L`/`R`/`Case` in tooltip & menu).
- Keeps a persistent BLE GATT link (auto-attaching when the earbuds connect) so toggles are instant and physical earbud taps update the tray in real time.
- Menu controls for `ANC`, `Transparency`, `Off (Normal)`, `ANC Scene & Level` (`Noisy`/`Commuting`/`Indoor` 1–3, `Transparency` 0–6), and `Game Mode`.
- Login autostart entry installed at `~/.config/autostart/qcy-tray.desktop`.

## CLI Usage

```bash
# Scan for QCY BLE advertisements
/usr/bin/python3 qcy_ctl.py scan

# Show Classic BT + BLE GATT status (battery, ANC, game mode)
/usr/bin/python3 qcy_ctl.py status

# Set ANC / Transparency mode
/usr/bin/python3 qcy_ctl.py anc off
/usr/bin/python3 qcy_ctl.py anc noisy 3        # indoor | commuting | noisy (levels 1-3)
/usr/bin/python3 qcy_ctl.py anc transparency 4 # levels 0-6

# Toggle or set Game Mode
/usr/bin/python3 qcy_ctl.py game on
/usr/bin/python3 qcy_ctl.py game off
/usr/bin/python3 qcy_ctl.py game toggle
```

> **Note:** QCY earbuds stop BLE advertising after an idle timeout or while another app (such as the QCY phone app) holds the BLE control slot. If BLE is sleeping, close the phone app and briefly place the buds in the case and take them out (or reconnect) to wake BLE.

## Tests

```bash
/usr/bin/python3 -m unittest discover -s . -v
```

## License

[MIT](LICENSE)
