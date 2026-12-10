# melobuds_taskbar_widegt

Lightweight Linux CLI (and upcoming system tray widget) to inspect battery levels and control ANC / Game Mode on **QCY Melobuds ANC (HT05)** earbuds directly over BlueZ D-Bus, with zero external Python dependencies.

## Requirements

- Linux with BlueZ (tested on Ubuntu 24.04.5 LTS, BlueZ 5.72)
- System Python 3 with `python3-dbus` and `python3-gi` (`/usr/bin/python3`)

## Usage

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

> **Note:** QCY earbuds stop BLE advertising after an idle timeout or while another app (such as the QCY phone app) holds the BLE control slot. If `status` reports only Classic HFP battery and no BLE advert, close the phone app and briefly place the buds in the case and take them out to wake BLE.

## Tests

```bash
/usr/bin/python3 -m unittest discover -s . -v
```

## License

[MIT](LICENSE)
