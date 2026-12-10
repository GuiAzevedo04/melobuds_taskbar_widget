"""BlueZ D-Bus BLE discovery and GATT control client for QCY Melobuds ANC."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import dbus
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from qcy_proto import (
    CHAR_BATTERY,
    CHAR_CMD,
    CHAR_NOTIFY,
    CHAR_VERSION,
    CMD_ANC_LEGACY,
    CMD_ANC_SETTING,
    CMD_BATTERY,
    CMD_GAME_MODE,
    CMD_VERSION,
    QCY_ALT_COMPANY_IDS,
    SERVICE_MAIN,
    AncState,
    BatteryState,
    QcyAdvert,
    decode_anc_legacy,
    decode_anc_setting,
    decode_frame,
    decode_game_mode,
    decode_version,
    encode_anc,
    encode_game_mode,
    encode_request,
    parse_advert,
    parse_battery_payload,
)

BLUEZ_SERVICE = "org.bluez"
ADAPTER_PATH = "/org/bluez/hci0"
OM_IFACE = "org.freedesktop.DBus.ObjectManager"
PROPS_IFACE = "org.freedesktop.DBus.Properties"
ADAPTER_IFACE = "org.bluez.Adapter1"
DEVICE_IFACE = "org.bluez.Device1"
BATTERY_IFACE = "org.bluez.Battery1"
GATT_SERVICE_IFACE = "org.bluez.GattService1"
GATT_CHAR_IFACE = "org.bluez.GattCharacteristic1"

DEFAULT_CACHE_PATH = Path.home() / ".cache" / "qcy-ctl" / "ble_mac.json"


class QcyBleError(RuntimeError):
    """Raised when BLE discovery or GATT communication fails."""


@dataclass(frozen=True)
class ClassicInfo:
    path: str
    mac: str
    name: str
    connected: bool
    battery_percent: int | None = None


@dataclass(frozen=True)
class ScannedAdvert:
    path: str
    ble_mac: str
    name: str
    rssi: int | None
    advert: QcyAdvert


@dataclass
class DeviceStatus:
    classic: ClassicInfo | None = None
    ble_mac: str | None = None
    vendor_id: int | None = None
    firmware: str | None = None
    battery: BatteryState = field(default_factory=BatteryState)
    anc: AncState | None = None
    game_mode: bool | None = None
    ble_connected: bool = False
    ble_note: str | None = None
    debug_log: list[str] = field(default_factory=list)


_DBUS_INIT = False


def _get_bus() -> dbus.SystemBus:
    global _DBUS_INIT
    if not _DBUS_INIT:
        DBusGMainLoop(set_as_default=True)
        _DBUS_INIT = True
    return dbus.SystemBus()


def _managed_objects(bus: dbus.SystemBus) -> dict:
    om = dbus.Interface(bus.get_object(BLUEZ_SERVICE, "/"), OM_IFACE)
    return om.GetManagedObjects()


def mac_to_dev_path(mac: str, adapter_path: str = ADAPTER_PATH) -> str:
    return f"{adapter_path}/dev_{mac.strip().upper().replace(':', '_')}"


def find_classic_device(
    target_mac: str | None = None, name_hint: str = "QCY Melobuds ANC"
) -> ClassicInfo | None:
    """Find the paired/connected Classic Bluetooth audio device in BlueZ."""
    bus = _get_bus()
    objs = _managed_objects(bus)
    target_norm = target_mac.strip().upper() if target_mac else None
    hint_norm = name_hint.strip().lower()

    candidates: list[ClassicInfo] = []
    for path, ifaces in objs.items():
        dev = ifaces.get(DEVICE_IFACE)
        if not dev:
            continue
        addr = str(dev.get("Address", "")).upper()
        name = str(dev.get("Name", "") or dev.get("Alias", ""))
        paired = bool(dev.get("Paired", False))
        connected = bool(dev.get("Connected", False))
        bat_iface = ifaces.get(BATTERY_IFACE)
        bat_pct = int(bat_iface["Percentage"]) if bat_iface and "Percentage" in bat_iface else None

        if target_norm:
            if addr == target_norm:
                return ClassicInfo(path=str(path), mac=addr, name=name, connected=connected, battery_percent=bat_pct)
        elif paired and (hint_norm in name.lower() or "melobuds anc" in name.lower()):
            candidates.append(
                ClassicInfo(path=str(path), mac=addr, name=name, connected=connected, battery_percent=bat_pct)
            )

    if not candidates:
        return None
    candidates.sort(key=lambda c: (c.connected, c.battery_percent is not None), reverse=True)
    return candidates[0]


def load_mac_cache(cache_path: Path = DEFAULT_CACHE_PATH) -> dict[str, dict]:
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def save_mac_cache(
    classic_mac: str,
    ble_mac: str,
    vendor_id: int | None = None,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> None:
    data = load_mac_cache(cache_path)
    data[classic_mac.upper()] = {
        "ble_mac": ble_mac.upper(),
        "vendor_id": vendor_id,
        "updated_at": int(time.time()),
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, cache_path)


def _extract_qcy_advert(props: dict) -> QcyAdvert | None:
    mfr = props.get("ManufacturerData")
    if not mfr:
        return None
    for cid in QCY_ALT_COMPANY_IDS:
        if cid in mfr:
            return parse_advert(bytes(mfr[cid]))
    return None


def scan_adverts(
    timeout: float = 8.0,
    classic_mac: str | None = None,
    adapter_path: str = ADAPTER_PATH,
) -> list[ScannedAdvert]:
    """Scan BLE advertisements for QCY 0x521C/0x522C manufacturer packets."""
    bus = _get_bus()
    adapter = dbus.Interface(bus.get_object(BLUEZ_SERVICE, adapter_path), ADAPTER_IFACE)

    found: dict[str, ScannedAdvert] = {}
    loop = GLib.MainLoop()
    target_mac = classic_mac.strip().upper() if classic_mac else None

    def record(path: str, props: dict) -> None:
        adv = _extract_qcy_advert(props)
        if adv is None:
            return
        prev = found.get(path)
        addr = str(props.get("Address", prev.ble_mac if prev else "")).upper()
        if not addr and "/dev_" in path:
            addr = path.rsplit("/dev_", 1)[-1].replace("_", ":").upper()
        name = str(props.get("Name") or (prev.name if prev else ""))
        rssi_raw = props.get("RSSI", prev.rssi if prev else None)
        rssi = int(rssi_raw) if rssi_raw is not None else None
        entry = ScannedAdvert(path=path, ble_mac=addr, name=name, rssi=rssi, advert=adv)
        found[path] = entry
        if target_mac and adv.matches_mac(target_mac) and adv.has_battery and loop.is_running():
            loop.quit()

    for path, ifaces in _managed_objects(bus).items():
        dev = ifaces.get(DEVICE_IFACE)
        if dev and str(path).startswith(adapter_path + "/"):
            record(str(path), dev)
    if target_mac and any(e.advert.matches_mac(target_mac) and e.advert.has_battery for e in found.values()):
        return list(found.values())

    def on_added(path, ifaces):
        if DEVICE_IFACE in ifaces and str(path).startswith(adapter_path + "/"):
            record(str(path), ifaces[DEVICE_IFACE])

    def on_changed(iface, changed, invalidated, path=None):
        if iface == DEVICE_IFACE and path and str(path).startswith(adapter_path + "/"):
            if "ManufacturerData" in changed:
                # Fetch Name/Address from existing props if absent in changed dict
                if "Address" not in changed or "Name" not in changed:
                    try:
                        p = dbus.Interface(bus.get_object(BLUEZ_SERVICE, path), PROPS_IFACE)
                        all_props = p.GetAll(DEVICE_IFACE)
                        record(str(path), all_props)
                        return
                    except dbus.DBusException:
                        pass
                record(str(path), changed)

    m1 = bus.add_signal_receiver(on_added, dbus_interface=OM_IFACE, signal_name="InterfacesAdded")
    m2 = bus.add_signal_receiver(
        on_changed, dbus_interface=PROPS_IFACE, signal_name="PropertiesChanged", path_keyword="path"
    )

    started_discovery = False
    try:
        try:
            adapter.SetDiscoveryFilter(
                {"Transport": dbus.String("le"), "DuplicateData": dbus.Boolean(True)}
            )
            adapter.StartDiscovery()
            started_discovery = True
        except dbus.DBusException as exc:
            if exc.get_dbus_name() != "org.bluez.Error.InProgress":
                raise QcyBleError(f"Failed to start BLE scan: {exc.get_dbus_message() or exc}") from exc

        GLib.timeout_add(int(max(0.2, timeout) * 1000), loop.quit)
        loop.run()
    finally:
        m1.remove()
        m2.remove()
        if started_discovery:
            try:
                adapter.StopDiscovery()
            except dbus.DBusException:
                pass

    results = list(found.values())
    results.sort(
        key=lambda e: (
            e.advert.has_battery,
            e.rssi if e.rssi is not None else -127,
        ),
        reverse=True,
    )
    return results


def _run_loop(seconds: float, stop_when=None) -> None:
    """Pump GLib mainloop for up to `seconds`, returning early if `stop_when()` is True."""
    loop = GLib.MainLoop()
    done = False
    tid: int | None = None
    pid: int | None = None

    def on_timeout():
        nonlocal done, tid
        done = True
        tid = None
        if loop.is_running():
            loop.quit()
        return False

    def on_poll():
        nonlocal pid
        if stop_when is not None and stop_when():
            pid = None
            if loop.is_running():
                loop.quit()
            return False
        if done:
            pid = None
            return False
        return True

    tid = GLib.timeout_add(int(max(0.05, seconds) * 1000), on_timeout)
    pid = GLib.timeout_add(50, on_poll) if stop_when is not None else None
    try:
        loop.run()
    finally:
        if tid is not None:
            GLib.source_remove(tid)
        if pid is not None:
            GLib.source_remove(pid)


class QcyGattSession:
    """Short-lived BlueZ D-Bus GATT session for reading/writing QCY 0xA001."""

    def __init__(
        self,
        ble_path: str,
        classic_path: str | None = None,
        connect_timeout: float = 12.0,
    ) -> None:
        self.bus = _get_bus()
        self.ble_path = ble_path
        self.classic_path = classic_path
        self.connect_timeout = connect_timeout
        self.chars: dict[str, tuple[str, list[str]]] = {}
        self.notify_active: list[str] = []
        self.debug_log: list[str] = []
        self._matches: list = []

        self.battery = BatteryState()
        self.firmware: str | None = None
        self.anc: AncState | None = None
        self.game_mode: bool | None = None
        self._seen_cmds: set[int] = set()

    def __enter__(self) -> QcyGattSession:
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _on_char_changed(self, iface, changed, invalidated, path=None) -> None:
        if iface != GATT_CHAR_IFACE or "Value" not in changed or not path:
            return
        raw = bytes(changed["Value"])
        self.debug_log.append(f"notify {path.rsplit('/', 1)[-1]}: {raw.hex(' ')}")
        self._handle_packet(path, raw)

    def _handle_packet(self, char_path: str, raw: bytes) -> None:
        bat_path = self.chars.get(CHAR_BATTERY, (None, []))[0]
        if char_path == bat_path:
            parsed = parse_battery_payload(raw)
            if parsed.has_any:
                self.battery = parsed
            return

        for cmd_id, params in decode_frame(raw):
            self._seen_cmds.add(cmd_id)
            if cmd_id == CMD_GAME_MODE:
                val = decode_game_mode(params)
                if val is not None:
                    self.game_mode = val
            elif cmd_id == CMD_ANC_LEGACY:
                anc = decode_anc_legacy(params)
                if anc is not None:
                    self.anc = anc
            elif cmd_id == CMD_ANC_SETTING:
                anc = decode_anc_setting(params)
                if anc is not None:
                    self.anc = anc
            elif cmd_id == CMD_BATTERY:
                bat = parse_battery_payload(params)
                if bat.has_any:
                    self.battery = bat
            elif cmd_id == CMD_VERSION:
                ver = decode_version(params)
                if ver:
                    self.firmware = ver

    def connect(self) -> None:
        dev_obj = self.bus.get_object(BLUEZ_SERVICE, self.ble_path)
        dev_iface = dbus.Interface(dev_obj, DEVICE_IFACE)
        props_iface = dbus.Interface(dev_obj, PROPS_IFACE)

        try:
            props = props_iface.GetAll(DEVICE_IFACE)
        except dbus.DBusException as exc:
            raise QcyBleError(f"BLE device {self.ble_path} not present in BlueZ: {exc}") from exc

        connected = bool(props.get("Connected", False))
        resolved = bool(props.get("ServicesResolved", False))

        if not connected:
            try:
                dev_iface.Connect()
            except dbus.DBusException as exc:
                raise QcyBleError(f"BLE Connect failed: {exc.get_dbus_message() or exc}") from exc

        if not resolved:
            def is_resolved() -> bool:
                try:
                    p = props_iface.GetAll(DEVICE_IFACE)
                    return bool(p.get("ServicesResolved", False))
                except dbus.DBusException:
                    return False

            _run_loop(self.connect_timeout, stop_when=is_resolved)
            if not is_resolved():
                raise QcyBleError("BLE connected, but GATT ServicesResolved timed out")

        objs = _managed_objects(self.bus)
        service_path = None
        for path, ifaces in objs.items():
            svc = ifaces.get(GATT_SERVICE_IFACE)
            if not svc:
                continue
            if str(svc.get("Device", "")) == self.ble_path and str(svc.get("UUID", "")).lower() == SERVICE_MAIN:
                service_path = str(path)
                break

        if not service_path:
            uuids = [
                str(ifaces[GATT_SERVICE_IFACE].get("UUID", ""))
                for ifaces in objs.values()
                if GATT_SERVICE_IFACE in ifaces and str(ifaces[GATT_SERVICE_IFACE].get("Device", "")) == self.ble_path
            ]
            raise QcyBleError(f"QCY GATT service {SERVICE_MAIN} not found (services={uuids})")

        for path, ifaces in objs.items():
            ch = ifaces.get(GATT_CHAR_IFACE)
            if not ch:
                continue
            if str(ch.get("Service", "")) == service_path:
                uuid = str(ch.get("UUID", "")).lower()
                flags = [str(f) for f in ch.get("Flags", [])]
                self.chars[uuid] = (str(path), flags)

        if CHAR_CMD not in self.chars or CHAR_NOTIFY not in self.chars:
            raise QcyBleError(f"Missing 1001/1002 characteristics under {SERVICE_MAIN}")

        m = self.bus.add_signal_receiver(
            self._on_char_changed,
            dbus_interface=PROPS_IFACE,
            signal_name="PropertiesChanged",
            path_keyword="path",
        )
        self._matches.append(m)

        for uuid in (CHAR_NOTIFY, CHAR_BATTERY):
            if uuid not in self.chars:
                continue
            c_path, flags = self.chars[uuid]
            if "notify" in flags or "indicate" in flags:
                try:
                    c_iface = dbus.Interface(self.bus.get_object(BLUEZ_SERVICE, c_path), GATT_CHAR_IFACE)
                    c_iface.StartNotify()
                    self.notify_active.append(c_path)
                except dbus.DBusException as exc:
                    self.debug_log.append(f"StartNotify {uuid} err: {exc.get_dbus_message() or exc}")

    def read_char(self, uuid: str) -> bytes | None:
        entry = self.chars.get(uuid)
        if not entry:
            return None
        c_path, flags = entry
        if "read" not in flags:
            return None
        c_iface = dbus.Interface(self.bus.get_object(BLUEZ_SERVICE, c_path), GATT_CHAR_IFACE)
        raw = bytes(c_iface.ReadValue({}))
        self.debug_log.append(f"read {uuid[4:8]}: {raw.hex(' ')}")
        return raw

    def write_cmd(self, payload: bytes) -> None:
        c_path, flags = self.chars[CHAR_CMD]
        c_iface = dbus.Interface(self.bus.get_object(BLUEZ_SERVICE, c_path), GATT_CHAR_IFACE)
        write_type = "request" if "write" in flags else "command"
        opts = {"type": dbus.String(write_type)}
        arr = dbus.Array([dbus.Byte(b) for b in payload], signature="y")
        self.debug_log.append(f"write 1001 ({write_type}): {payload.hex(' ')}")
        c_iface.WriteValue(arr, opts)

    def query_status(self, wait_s: float = 1.2) -> None:
        ver_raw = self.read_char(CHAR_VERSION)
        if ver_raw:
            self.firmware = decode_version(ver_raw) or self.firmware
        bat_raw = self.read_char(CHAR_BATTERY)
        if bat_raw:
            bat = parse_battery_payload(bat_raw)
            if bat.has_any:
                self.battery = bat

        wanted = [CMD_ANC_LEGACY, CMD_GAME_MODE]
        if not self.battery.has_any:
            wanted.append(CMD_BATTERY)
        self._seen_cmds.clear()
        for idx, cid in enumerate(wanted):
            self.write_cmd(encode_request(cid))
            if idx + 1 < len(wanted):
                _run_loop(0.15)

        _run_loop(wait_s, stop_when=lambda: all(c in self._seen_cmds for c in (CMD_ANC_LEGACY, CMD_GAME_MODE)))

    def set_anc(self, mode: str, level: int | None = None) -> None:
        self._seen_cmds.discard(CMD_ANC_LEGACY)
        self._seen_cmds.discard(CMD_ANC_SETTING)
        self.write_cmd(encode_anc(mode, level))
        _run_loop(0.30)
        self.write_cmd(encode_request(CMD_ANC_LEGACY))
        _run_loop(0.90, stop_when=lambda: CMD_ANC_LEGACY in self._seen_cmds or CMD_ANC_SETTING in self._seen_cmds)

    def set_game_mode(self, enabled: bool) -> None:
        self._seen_cmds.discard(CMD_GAME_MODE)
        self.write_cmd(encode_game_mode(enabled))
        _run_loop(0.30)
        self.write_cmd(encode_request(CMD_GAME_MODE))
        _run_loop(0.90, stop_when=lambda: CMD_GAME_MODE in self._seen_cmds)

    def close(self) -> None:
        for c_path in self.notify_active:
            try:
                c_iface = dbus.Interface(self.bus.get_object(BLUEZ_SERVICE, c_path), GATT_CHAR_IFACE)
                c_iface.StopNotify()
            except dbus.DBusException:
                pass
        self.notify_active.clear()
        for m in self._matches:
            try:
                m.remove()
            except Exception:
                pass
        self._matches.clear()
        # Never disconnect the Classic BT audio device.
        if self.ble_path and self.ble_path != self.classic_path:
            try:
                dev_iface = dbus.Interface(self.bus.get_object(BLUEZ_SERVICE, self.ble_path), DEVICE_IFACE)
                dev_iface.Disconnect()
            except dbus.DBusException:
                pass


def resolve_ble_target(
    classic: ClassicInfo | None,
    target_mac: str | None = None,
    scan_timeout: float = 6.0,
) -> tuple[str | None, str | None, QcyAdvert | None, str | None]:
    """Resolve (ble_path, ble_mac, advert, note) from BlueZ cache, local cache, or LE scan."""
    bus = _get_bus()
    objs = _managed_objects(bus)
    classic_mac = (target_mac or (classic.mac if classic else "")).upper() or None

    # 1. Check local BLE MAC cache if that device object currently exists in BlueZ
    if classic_mac:
        cached = load_mac_cache().get(classic_mac)
        if cached and cached.get("ble_mac"):
            c_ble_mac = str(cached["ble_mac"]).upper()
            c_ble_path = mac_to_dev_path(c_ble_mac)
            if c_ble_path in objs:
                return c_ble_path, c_ble_mac, None, "from cached BLE address"

    # 2. Scan BLE advertisements for 0x521C matching our classic MAC
    adverts = scan_adverts(timeout=scan_timeout, classic_mac=classic_mac)
    matched = [a for a in adverts if classic_mac and a.advert.matches_mac(classic_mac)]
    if not matched and not classic_mac:
        matched = adverts

    if matched:
        best = matched[0]
        if classic_mac:
            save_mac_cache(classic_mac, best.ble_mac, best.advert.vendor_id)
        return best.path, best.ble_mac, best.advert, None

    if adverts:
        others = ", ".join(f"{a.name or a.ble_mac} (control={a.advert.control_mac})" for a in adverts)
        note = (
            f"No BLE advert matching {classic_mac}; saw other QCY adverts: {others}. "
            "BLE on the earbuds may be asleep or held by a phone app."
        )
    else:
        note = (
            "No QCY BLE advert detected (BLE is dormant or held by a phone app). "
            "Showing Classic BT audio status only."
        )
    return None, None, None, note


def fetch_status(
    target_mac: str | None = None, scan_timeout: float = 6.0
) -> DeviceStatus:
    """Fetch Classic + (if awake) BLE GATT status without disturbing Classic audio."""
    classic = find_classic_device(target_mac=target_mac)
    status = DeviceStatus(classic=classic)
    ble_path, ble_mac, advert, note = resolve_ble_target(
        classic=classic, target_mac=target_mac, scan_timeout=scan_timeout
    )
    status.ble_mac = ble_mac
    if advert:
        status.vendor_id = advert.vendor_id
        if advert.battery.has_any:
            status.battery = advert.battery
    if note:
        status.ble_note = note
    if not ble_path:
        return status

    classic_path = classic.path if classic else None
    try:
        with QcyGattSession(ble_path, classic_path=classic_path) as sess:
            sess.query_status()
            status.ble_connected = True
            status.firmware = sess.firmware
            if sess.battery.has_any:
                status.battery = sess.battery
            status.anc = sess.anc
            status.game_mode = sess.game_mode
            status.debug_log = sess.debug_log
    except QcyBleError as exc:
        status.ble_note = str(exc)
    return status


def apply_anc(
    mode: str,
    level: int | None = None,
    target_mac: str | None = None,
    scan_timeout: float = 6.0,
) -> DeviceStatus:
    classic = find_classic_device(target_mac=target_mac)
    ble_path, ble_mac, advert, note = resolve_ble_target(
        classic=classic, target_mac=target_mac, scan_timeout=scan_timeout
    )
    if not ble_path:
        raise QcyBleError(note or "QCY BLE endpoint not reachable")
    classic_path = classic.path if classic else None
    with QcyGattSession(ble_path, classic_path=classic_path) as sess:
        sess.set_anc(mode, level)
        if not sess.battery.has_any:
            bat_raw = sess.read_char(CHAR_BATTERY)
            if bat_raw:
                sess.battery = parse_battery_payload(bat_raw)
        return DeviceStatus(
            classic=classic,
            ble_mac=ble_mac,
            vendor_id=advert.vendor_id if advert else None,
            battery=sess.battery if sess.battery.has_any else (advert.battery if advert else BatteryState()),
            anc=sess.anc,
            game_mode=sess.game_mode,
            ble_connected=True,
            debug_log=sess.debug_log,
        )


def apply_game_mode(
    action: str,
    target_mac: str | None = None,
    scan_timeout: float = 6.0,
) -> DeviceStatus:
    classic = find_classic_device(target_mac=target_mac)
    ble_path, ble_mac, advert, note = resolve_ble_target(
        classic=classic, target_mac=target_mac, scan_timeout=scan_timeout
    )
    if not ble_path:
        raise QcyBleError(note or "QCY BLE endpoint not reachable")
    classic_path = classic.path if classic else None
    with QcyGattSession(ble_path, classic_path=classic_path) as sess:
        act = action.strip().lower()
        if act == "toggle":
            sess.query_status(wait_s=0.8)
            target_state = not bool(sess.game_mode)
        elif act == "on":
            target_state = True
        elif act == "off":
            target_state = False
        else:
            raise ValueError(f"Invalid game mode action: {action!r}")

        sess.set_game_mode(target_state)
        return DeviceStatus(
            classic=classic,
            ble_mac=ble_mac,
            vendor_id=advert.vendor_id if advert else None,
            battery=sess.battery if sess.battery.has_any else (advert.battery if advert else BatteryState()),
            anc=sess.anc,
            game_mode=sess.game_mode,
            ble_connected=True,
            debug_log=sess.debug_log,
        )
