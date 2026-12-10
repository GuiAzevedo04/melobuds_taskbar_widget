"""Pure protocol codec for QCY Melobuds ANC (HT05, WuQi chipset, standard BLE GATT)."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CACHE_PATH = (
    Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
    / "qcy-ctl"
    / "ble_mac.json"
)

QCY_COMPANY_ID = 0x521C
QCY_ALT_COMPANY_IDS = (0x521C, 0x522C)
HT05_VENDOR_IDS = (19777, 19778)

SERVICE_MAIN = "0000a001-0000-1000-8000-00805f9b34fb"
CHAR_CMD = "00001001-0000-1000-8000-00805f9b34fb"
CHAR_NOTIFY = "00001002-0000-1000-8000-00805f9b34fb"
CHAR_VERSION = "00000007-0000-1000-8000-00805f9b34fb"
CHAR_BATTERY = "00000008-0000-1000-8000-00805f9b34fb"

CMD_GAME_MODE = 0x09
CMD_ANC_LEGACY = 0x0C
CMD_ANC_SETTING = 0x17
CMD_BATTERY = 0x2F
CMD_VERSION = 0x30
CMD_REQUEST = 0xFE

_CONTROL_MAC_IDX = (12, 11, 13, 16, 15, 14)
_OTHER_MAC_IDX = (19, 18, 20, 23, 22, 21)

_ANC_SCENES = {
    "indoor": 0x40,
    "commuting": 0x50,
    "noisy": 0x60,
}

_SETTING_SUBSCENES = {
    1: "indoor",
    2: "commuting",
    3: "noisy",
    4: "anti-wind",
    5: "adaptive",
}


@dataclass(frozen=True)
class BatteryState:
    left: int | None = None
    left_charging: bool = False
    right: int | None = None
    right_charging: bool = False
    case: int | None = None
    case_charging: bool = False

    @property
    def has_earbud_battery(self) -> bool:
        return self.left is not None or self.right is not None

    @property
    def has_any(self) -> bool:
        return self.has_earbud_battery or self.case is not None


@dataclass(frozen=True)
class QcyAdvert:
    vendor_id: int
    control_mac: str
    other_mac: str | None
    battery: BatteryState
    raw_hex: str

    @property
    def has_battery(self) -> bool:
        return self.battery.has_earbud_battery

    def matches_mac(self, mac: str) -> bool:
        target = mac.strip().upper()
        if not target:
            return False
        return target == self.control_mac or (
            self.other_mac is not None and target == self.other_mac
        )


@dataclass(frozen=True)
class AncState:
    mode: str
    scene: str | None = None
    level: int | None = None
    raw: int | None = None


def decode_battery_byte(byte_val: int) -> tuple[int | None, bool]:
    """Decode QCY battery byte: bit 7 is charging, bits 0-6 are percent (1-100)."""
    charging = bool(byte_val & 0x80)
    level = byte_val & 0x7F
    if level == 0 or level > 100:
        return None, False
    return level, charging


def parse_battery_payload(data: bytes) -> BatteryState:
    """Parse 3-byte [left, right, case] battery payload."""
    if len(data) < 3:
        return BatteryState()
    left, l_chg = decode_battery_byte(data[0])
    right, r_chg = decode_battery_byte(data[1])
    case, c_chg = decode_battery_byte(data[2])
    return BatteryState(
        left=left,
        left_charging=l_chg,
        right=right,
        right_charging=r_chg,
        case=case,
        case_charging=c_chg,
    )


def _format_mac(buf: bytes, indices: tuple[int, ...]) -> str:
    return ":".join(f"{buf[i]:02X}" for i in indices)


def parse_advert(data: bytes) -> QcyAdvert | None:
    """Parse QCY 0x521C manufacturer data payload into vendor ID, MACs, and battery."""
    if len(data) < 17:
        return None
    buf = data[:24].ljust(24, b"\x00")
    vendor_id = (buf[0] << 8) | buf[1]
    control_mac = _format_mac(buf, _CONTROL_MAC_IDX)
    other_mac = _format_mac(buf, _OTHER_MAC_IDX)
    if other_mac == "00:00:00:00:00:00":
        other_mac = None
    return QcyAdvert(
        vendor_id=vendor_id,
        control_mac=control_mac,
        other_mac=other_mac,
        battery=parse_battery_payload(buf[5:8]),
        raw_hex=data.hex(),
    )


def encode_frame(blocks: list[tuple[int, bytes]]) -> bytes:
    """Encode TLV command blocks into [0xFF, body_len, cmd, param_len, params...]."""
    body = bytearray()
    for cmd_id, params in blocks:
        if len(params) > 255:
            raise ValueError(f"Parameter length {len(params)} exceeds 255")
        body.append(cmd_id & 0xFF)
        body.append(len(params))
        body.extend(params)
    if len(body) > 255:
        raise ValueError(f"Frame body length {len(body)} exceeds 255")
    return bytes([0xFF, len(body)]) + bytes(body)


def decode_frame(data: bytes) -> list[tuple[int, bytes]]:
    """Decode [0xFF, body_len, cmd, param_len, params...] into (cmd, params) blocks."""
    if len(data) < 2 or data[0] != 0xFF:
        return []
    body_len = data[1]
    end = min(len(data), 2 + body_len)
    blocks: list[tuple[int, bytes]] = []
    idx = 2
    while idx + 2 <= end:
        cmd_id = data[idx]
        param_len = data[idx + 1]
        idx += 2
        if idx + param_len > end:
            break
        blocks.append((cmd_id, bytes(data[idx : idx + param_len])))
        idx += param_len
    return blocks


def encode_request(cmd_id: int) -> bytes:
    """Build a 0xFE read request frame for cmd_id."""
    return encode_frame([(CMD_REQUEST, bytes([cmd_id & 0xFF]))])


def encode_game_mode(enabled: bool) -> bytes:
    """Encode Game Mode (0x09): 0x01=on, 0x02=off."""
    return encode_frame([(CMD_GAME_MODE, bytes([0x01 if enabled else 0x02]))])


def decode_game_mode(params: bytes) -> bool | None:
    """Decode Game Mode (0x09) payload: 0x01=on, other=off."""
    if not params:
        return None
    return params[0] == 0x01


def _clamp(val: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, val))


def encode_anc(mode: str, level: int | None = None) -> bytes:
    """Encode HT05 ANC command (0x0C 1-byte format)."""
    key = mode.strip().lower()
    if key in ("off", "normal"):
        code = 0x02
    elif key in ("anc", "on"):
        code = 0x60 + _clamp(3 if level is None else level, 1, 3)
    elif key in _ANC_SCENES:
        code = _ANC_SCENES[key] + _clamp(3 if level is None else level, 1, 3)
    elif key in ("transparency", "ambient"):
        code = 0xA0 + _clamp(4 if level is None else level, 0, 6)
    else:
        raise ValueError(f"Unsupported ANC mode: {mode!r}")
    return encode_frame([(CMD_ANC_LEGACY, bytes([code]))])


def decode_anc_legacy(params: bytes) -> AncState | None:
    """Decode 1-byte 0x0C ANC response for HT05 (plus simple 0x00/0x01/0x03 fallback)."""
    if not params:
        return None
    b = params[0]
    if b in (0x02, 0x00):
        return AncState(mode="off", raw=b)
    if b == 0x01:
        return AncState(mode="anc", raw=b)
    if b == 0x03:
        return AncState(mode="transparency", raw=b)
    if 0x41 <= b <= 0x43:
        return AncState(mode="anc", scene="indoor", level=b - 0x40, raw=b)
    if 0x51 <= b <= 0x53:
        return AncState(mode="anc", scene="commuting", level=b - 0x50, raw=b)
    if 0x61 <= b <= 0x63:
        return AncState(mode="anc", scene="noisy", level=b - 0x60, raw=b)
    if 0xA0 <= b <= 0xA6:
        return AncState(mode="transparency", level=b - 0xA0, raw=b)
    return AncState(mode="unknown", raw=b)


def decode_anc_setting(params: bytes) -> AncState | None:
    """Decode 3-byte 0x17 ANC setting response fallback."""
    if len(params) < 3:
        return None
    mode_b, sub_b, val_b = params[0], params[1], params[2]
    packed = (mode_b << 16) | (sub_b << 8) | val_b
    if mode_b == 0x02 or (mode_b == 0x00 and sub_b == 0x00):
        return AncState(mode="off", raw=packed)
    if mode_b == 0x01:
        scene = _SETTING_SUBSCENES.get(sub_b, f"scene-{sub_b}")
        lvl = val_b + 1 if sub_b in (1, 2, 3) else None
        return AncState(mode="anc", scene=scene, level=lvl, raw=packed)
    if mode_b == 0x03:
        return AncState(mode="transparency", level=val_b, raw=packed)
    return AncState(mode="unknown", raw=packed)


def decode_version(data: bytes) -> str:
    """Decode 0x0007 / 0x30 firmware version payload."""
    if not data:
        return ""
    stripped = data.rstrip(b"\x00")
    if stripped and all(0x20 <= b < 0x7F for b in stripped):
        text = stripped.decode("ascii", errors="replace").strip()
        if any(ch in text for ch in (".", "v", "V")) and len(text) >= 3:
            return text
    if len(data) == 3:
        return f"{data[0]}.{data[1]}.{data[2]}"
    if len(data) >= 6:
        left = f"{data[0]}.{data[1]}.{data[2]}"
        right = f"{data[3]}.{data[4]}.{data[5]}"
        return left if left == right else f"L {left} / R {right}"
    return ".".join(str(b) for b in data)


def mac_to_dev_path(mac: str, adapter_path: str = "/org/bluez/hci0") -> str:
    return f"{adapter_path}/dev_{mac.strip().upper().replace(':', '_')}"


def adapter_path_from_device(device_path: str | None, default: str = "/org/bluez/hci0") -> str:
    if device_path and "/dev_" in device_path:
        return device_path.rsplit("/dev_", 1)[0]
    return default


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
