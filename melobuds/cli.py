#!/usr/bin/python3
"""CLI for inspecting and controlling QCY Melobuds ANC (HT05) over BlueZ."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from melobuds.ble import (
    QcyBleError,
    apply_anc,
    apply_game_mode,
    fetch_status,
    find_classic_device,
    scan_adverts,
)
from melobuds.proto import HT05_VENDOR_IDS


def _fmt_bat(pct: int | None, chg: bool) -> str:
    if pct is None:
        return "n/a"
    return f"{pct}%{' (charging)' if chg else ''}"


def _fmt_anc(anc) -> str:
    if anc is None:
        return "unknown"
    if anc.scene and anc.level is not None:
        return f"{anc.mode} ({anc.scene} lvl {anc.level})"
    if anc.level is not None:
        return f"{anc.mode} (lvl {anc.level})"
    if anc.raw is not None and anc.mode == "unknown":
        return f"unknown (0x{anc.raw:02x})"
    return anc.mode


def _status_to_dict(st) -> dict:
    return {
        "classic": asdict(st.classic) if st.classic else None,
        "ble_mac": st.ble_mac,
        "vendor_id": st.vendor_id,
        "firmware": st.firmware,
        "ble_connected": st.ble_connected,
        "ble_note": st.ble_note,
        "battery": asdict(st.battery),
        "anc": asdict(st.anc) if st.anc else None,
        "game_mode": st.game_mode,
        "debug_log": st.debug_log,
    }


def _print_status(st, as_json: bool = False, debug: bool = False) -> None:
    if as_json:
        payload = _status_to_dict(st)
        if not debug:
            payload.pop("debug_log", None)
        print(json.dumps(payload, indent=2))
        return

    if st.classic:
        c = st.classic
        conn = "connected" if c.connected else "disconnected"
        hfp_bat = f"{c.battery_percent}%" if c.battery_percent is not None else "n/a"
        print(f"Device:    {c.name} ({c.mac}) [{conn}]")
        print(f"HFP Bat:   {hfp_bat}")
    else:
        print("Device:    not paired/found in BlueZ")

    if st.ble_mac:
        vid_s = f" (vendorId={st.vendor_id})" if st.vendor_id is not None else ""
        print(f"BLE Addr:  {st.ble_mac}{vid_s}")
    if st.firmware:
        print(f"Firmware:  {st.firmware}")

    b = st.battery
    if b.has_any:
        print(
            f"Battery:   L={_fmt_bat(b.left, b.left_charging)}  "
            f"R={_fmt_bat(b.right, b.right_charging)}  "
            f"Case={_fmt_bat(b.case, b.case_charging)}"
        )
    print(f"ANC:       {_fmt_anc(st.anc)}")
    gm = "on" if st.game_mode is True else "off" if st.game_mode is False else "unknown"
    print(f"Game Mode: {gm}")
    if st.ble_note:
        print(f"Note:      {st.ble_note}")
    if debug and st.debug_log:
        print("Debug:")
        for line in st.debug_log:
            print(f"  {line}")


def cmd_scan(args: argparse.Namespace) -> int:
    classic = None if args.all else find_classic_device()
    classic_mac = None if args.all else (classic.mac if classic else None)
    results = scan_adverts(timeout=args.timeout, classic_mac=classic_mac)

    if not args.all and classic_mac:
        matched = [r for r in results if r.advert.matches_mac(classic_mac)]
        if matched:
            results = matched

    if args.json:
        out = [
            {
                "ble_mac": r.ble_mac,
                "name": r.name,
                "rssi": r.rssi,
                "vendor_id": r.advert.vendor_id,
                "is_ht05": r.advert.vendor_id in HT05_VENDOR_IDS,
                "control_mac": r.advert.control_mac,
                "other_mac": r.advert.other_mac,
                "battery": asdict(r.advert.battery),
                "raw_hex": r.advert.raw_hex,
            }
            for r in results
        ]
        print(json.dumps(out, indent=2))
        return 0

    if not results:
        print("No QCY BLE advertisements detected.")
        return 0

    for r in results:
        a = r.advert
        b = a.battery
        tag = " [HT05]" if a.vendor_id in HT05_VENDOR_IDS else ""
        print(
            f"{r.ble_mac}  name={r.name or '-':<18} rssi={r.rssi}  "
            f"vendor={a.vendor_id}{tag}  control={a.control_mac}  "
            f"L={_fmt_bat(b.left, b.left_charging)} "
            f"R={_fmt_bat(b.right, b.right_charging)} "
            f"Case={_fmt_bat(b.case, b.case_charging)}"
        )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    st = fetch_status(target_mac=args.mac, scan_timeout=args.scan_timeout)
    _print_status(st, as_json=args.json, debug=args.debug)
    return 0


def cmd_anc(args: argparse.Namespace) -> int:
    st = apply_anc(
        mode=args.mode,
        level=args.level,
        target_mac=args.mac,
        scan_timeout=args.scan_timeout,
    )
    _print_status(st, as_json=args.json, debug=args.debug)
    return 0


def cmd_game(args: argparse.Namespace) -> int:
    st = apply_game_mode(
        action=args.state,
        target_mac=args.mac,
        scan_timeout=args.scan_timeout,
    )
    _print_status(st, as_json=args.json, debug=args.debug)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="melobuds.cli", description="QCY Melobuds ANC (HT05) CLI")
    sub = p.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan for QCY BLE advertisements")
    p_scan.add_argument("--timeout", type=float, default=8.0, help="Scan duration in seconds")
    p_scan.add_argument("--all", action="store_true", help="Show all QCY devices, not only paired HT05")
    p_scan.add_argument("--json", action="store_true", help="Output JSON")
    p_scan.set_defaults(func=cmd_scan)

    p_st = sub.add_parser("status", help="Show Classic + BLE GATT status")
    p_st.add_argument("--mac", help="Classic Bluetooth MAC address")
    p_st.add_argument("--scan-timeout", type=float, default=6.0, help="BLE scan timeout in seconds")
    p_st.add_argument("--json", action="store_true", help="Output JSON")
    p_st.add_argument("--debug", action="store_true", help="Include raw GATT traffic log")
    p_st.set_defaults(func=cmd_status)

    p_anc = sub.add_parser("anc", help="Set ANC / Transparency mode")
    p_anc.add_argument(
        "mode",
        choices=["off", "anc", "indoor", "commuting", "noisy", "transparency"],
        help="Target noise mode",
    )
    p_anc.add_argument("level", nargs="?", type=int, help="Level (1-3 for ANC scenes, 0-6 for transparency)")
    p_anc.add_argument("--mac", help="Classic Bluetooth MAC address")
    p_anc.add_argument("--scan-timeout", type=float, default=6.0, help="BLE scan timeout in seconds")
    p_anc.add_argument("--json", action="store_true", help="Output JSON")
    p_anc.add_argument("--debug", action="store_true", help="Include raw GATT traffic log")
    p_anc.set_defaults(func=cmd_anc)

    p_gm = sub.add_parser("game", help="Set or toggle Game Mode (low latency)")
    p_gm.add_argument("state", choices=["on", "off", "toggle"], help="Target state")
    p_gm.add_argument("--mac", help="Classic Bluetooth MAC address")
    p_gm.add_argument("--scan-timeout", type=float, default=6.0, help="BLE scan timeout in seconds")
    p_gm.add_argument("--json", action="store_true", help="Output JSON")
    p_gm.add_argument("--debug", action="store_true", help="Include raw GATT traffic log")
    p_gm.set_defaults(func=cmd_game)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (QcyBleError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
