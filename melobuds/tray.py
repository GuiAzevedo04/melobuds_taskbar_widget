#!/usr/bin/python3
"""Standalone system tray widget for QCY Melobuds ANC (HT05) on Ubuntu/GNOME."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from gi.repository import Gio, GLib

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from melobuds.i18n import (
    SUPPORTED_LANGUAGES,
    load_language,
    save_language,
    tr,
    translate_ble_note,
)
from melobuds.proto import (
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
    adapter_path_from_device,
    decode_anc_legacy,
    decode_anc_setting,
    decode_frame,
    decode_game_mode,
    decode_version,
    encode_anc,
    encode_game_mode,
    encode_request,
    load_mac_cache,
    mac_to_dev_path,
    parse_advert,
    parse_battery_payload,
    save_mac_cache,
)

APP_BUS_NAME = "io.github.guiazevedo04.QcyMelobudsTray"
REPO_URL = "https://github.com/GuiAzevedo04/melobuds_taskbar_widget"
ISSUES_URL = "https://github.com/GuiAzevedo04/melobuds_taskbar_widget/issues"
SNI_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
WATCHER_NAME = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"
WATCHER_IFACE = "org.kde.StatusNotifierWatcher"
SNI_IFACE = "org.kde.StatusNotifierItem"
DBUSMENU_IFACE = "com.canonical.dbusmenu"

BLUEZ_SERVICE = "org.bluez"
ADAPTER_PATH = "/org/bluez/hci0"
OM_IFACE = "org.freedesktop.DBus.ObjectManager"
PROPS_IFACE = "org.freedesktop.DBus.Properties"
ADAPTER_IFACE = "org.bluez.Adapter1"
DEVICE_IFACE = "org.bluez.Device1"
BATTERY_IFACE = "org.bluez.Battery1"
GATT_SERVICE_IFACE = "org.bluez.GattService1"
GATT_CHAR_IFACE = "org.bluez.GattCharacteristic1"

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="ContextMenu">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="XAyatanaSecondaryActivate">
      <arg name="timestamp" type="u" direction="in"/>
    </method>
    <method name="Scroll">
      <arg name="delta" type="i" direction="in"/>
      <arg name="orientation" type="s" direction="in"/>
    </method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewAttentionIcon"/>
    <signal name="NewOverlayIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus">
      <arg name="status" type="s"/>
    </signal>
    <signal name="XAyatanaNewLabel">
      <arg name="label" type="s"/>
      <arg name="guide" type="s"/>
    </signal>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="IconAccessibleDesc" type="s" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <property name="XAyatanaLabel" type="s" access="read"/>
    <property name="XAyatanaLabelGuide" type="s" access="read"/>
    <property name="XAyatanaOrderingIndex" type="u" access="read"/>
  </interface>
</node>
"""

DBUSMENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <method name="GetLayout">
      <arg name="parentId" type="i" direction="in"/>
      <arg name="recursionDepth" type="i" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="revision" type="u" direction="out"/>
      <arg name="layout" type="(ia{sv}av)" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg name="ids" type="ai" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="properties" type="a(ia{sv})" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg name="id" type="i" direction="in"/>
      <arg name="name" type="s" direction="in"/>
      <arg name="value" type="v" direction="out"/>
    </method>
    <method name="Event">
      <arg name="id" type="i" direction="in"/>
      <arg name="eventId" type="s" direction="in"/>
      <arg name="data" type="v" direction="in"/>
      <arg name="timestamp" type="u" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg name="events" type="a(isvu)" direction="in"/>
      <arg name="idErrors" type="ai" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg name="id" type="i" direction="in"/>
      <arg name="needUpdate" type="b" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg name="ids" type="ai" direction="in"/>
      <arg name="updatesNeeded" type="ai" direction="out"/>
      <arg name="idErrors" type="ai" direction="out"/>
    </method>
    <signal name="ItemsPropertiesUpdated">
      <arg name="updatedProps" type="a(ia{sv})"/>
      <arg name="removedProps" type="a(ias)"/>
    </signal>
    <signal name="LayoutUpdated">
      <arg name="revision" type="u"/>
      <arg name="parent" type="i"/>
    </signal>
    <signal name="ItemActivationRequested">
      <arg name="id" type="i"/>
      <arg name="timestamp" type="u"/>
    </signal>
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
  </interface>
</node>
"""


@dataclass
class TrayState:
    classic_connected: bool = False
    classic_name: str = "QCY Melobuds ANC"
    classic_mac: str = ""
    hfp_battery: int | None = None
    ble_connected: bool = False
    ble_mac: str | None = None
    ble_busy: bool = False
    ble_note: str | None = None
    firmware: str | None = None
    battery: BatteryState = field(default_factory=BatteryState)
    anc: AncState | None = None
    game_mode: bool | None = None
    lang: str = "en"


def _on_open_url_done(_src: Any, res: Gio.AsyncResult) -> None:
    try:
        Gio.AppInfo.launch_default_for_uri_finish(res)
    except GLib.Error as exc:
        print(f"Failed to open URL: {exc.message}", file=sys.stderr)


def open_external_url(url: str) -> None:
    Gio.AppInfo.launch_default_for_uri_async(url, None, None, _on_open_url_done, None)


def _fmt_bud(pct: int | None, chg: bool) -> str | None:
    if pct is None:
        return None
    return f"{pct}%{'⚡' if chg else ''}"


def format_battery_line(state: TrayState) -> str:
    b = state.battery
    lang = state.lang
    parts: list[str] = []
    left = _fmt_bud(b.left, b.left_charging)
    right = _fmt_bud(b.right, b.right_charging)
    case = _fmt_bud(b.case, b.case_charging)
    if left:
        parts.append(f"{tr(lang, 'bud_left')} {left}")
    if right:
        parts.append(f"{tr(lang, 'bud_right')} {right}")
    if case:
        parts.append(f"{tr(lang, 'bud_case')} {case}")
    if parts:
        return " · ".join(parts)
    if state.hfp_battery is not None:
        return f"{state.hfp_battery}% (HFP)"
    return tr(lang, "na")


def format_anc_label(anc: AncState | None, lang: str = "en") -> str:
    if anc is None:
        return tr(lang, "unknown")
    if anc.mode == "anc":
        if anc.scene and anc.level is not None:
            scene_key = f"scene_{anc.scene}"
            scene_label = tr(lang, scene_key) if anc.scene in ("noisy", "commuting", "indoor") else anc.scene.capitalize()
            return f"{tr(lang, 'anc')} ({scene_label} {anc.level})"
        return tr(lang, "anc")
    if anc.mode == "transparency":
        if anc.level is not None:
            return f"{tr(lang, 'transparency')} ({anc.level})"
        return tr(lang, "transparency")
    if anc.mode == "off":
        return tr(lang, "off")
    return tr(lang, "unknown")


def format_tray_label(state: TrayState) -> str:
    if not state.classic_connected and not state.ble_connected:
        return ""

    lang = state.lang
    parts: list[str] = []
    b = state.battery
    if b.left is not None and b.right is not None:
        parts.append(f"{min(b.left, b.right)}%")
    elif b.left is not None:
        parts.append(f"{b.left}%")
    elif b.right is not None:
        parts.append(f"{b.right}%")
    elif state.hfp_battery is not None:
        parts.append(f"{state.hfp_battery}%")

    if state.ble_connected:
        if state.anc is not None:
            if state.anc.mode == "anc":
                parts.append(tr(lang, "anc"))
            elif state.anc.mode == "transparency":
                parts.append(tr(lang, "transparency_short"))
            elif state.anc.mode == "off":
                parts.append(tr(lang, "normal"))
        if state.game_mode is True:
            parts.append("G")

    return " · ".join(parts)


def format_tooltip(state: TrayState) -> tuple[str, str]:
    lang = state.lang
    title = state.classic_name or "QCY Melobuds ANC"
    if not state.classic_connected and not state.ble_connected:
        return title, tr(lang, "disconnected")

    lines = [f"{tr(lang, 'battery_prefix')}: {format_battery_line(state)}"]
    if state.ble_connected:
        lines.append(f"{tr(lang, 'anc')}: {format_anc_label(state.anc, lang=lang)}")
        if state.game_mode is True:
            gm = tr(lang, "on")
        elif state.game_mode is False:
            gm = tr(lang, "off_state")
        else:
            gm = tr(lang, "unknown")
        lines.append(f"{tr(lang, 'game_mode')}: {gm}")
        if state.firmware:
            lines.append(f"FW: {state.firmware}")
    else:
        if state.ble_busy:
            lines.append(tr(lang, "ble_connecting"))
        elif state.ble_note:
            lines.append(translate_ble_note(lang, state.ble_note))
        else:
            lines.append(tr(lang, "ble_sleeping"))
    return title, "\n".join(lines)


@dataclass
class MenuNode:
    id: int
    props: dict[str, GLib.Variant] = field(default_factory=dict)
    children: list[MenuNode] = field(default_factory=list)
    on_click: Callable[[], None] | None = None


def _item(
    item_id: int,
    label: str,
    *,
    enabled: bool = True,
    visible: bool = True,
    toggle_type: str | None = None,
    checked: bool | None = None,
    submenu: list[MenuNode] | None = None,
    on_click: Callable[[], None] | None = None,
) -> MenuNode:
    props: dict[str, GLib.Variant] = {
        "label": GLib.Variant("s", label),
        "enabled": GLib.Variant("b", enabled),
        "visible": GLib.Variant("b", visible),
    }
    if toggle_type is not None:
        props["toggle-type"] = GLib.Variant("s", toggle_type)
        props["toggle-state"] = GLib.Variant("i", 1 if checked else 0)
    if submenu is not None:
        props["children-display"] = GLib.Variant("s", "submenu")
    return MenuNode(id=item_id, props=props, children=submenu or [], on_click=on_click)


def _variants_equal(a: GLib.Variant, b: GLib.Variant) -> bool:
    return a.get_type_string() == b.get_type_string() and a.equal(b)


def _structure_signature(node: MenuNode) -> tuple:
    return (node.id, tuple(_structure_signature(c) for c in node.children))


def _separator(item_id: int) -> MenuNode:
    return MenuNode(
        id=item_id,
        props={
            "type": GLib.Variant("s", "separator"),
            "visible": GLib.Variant("b", True),
        },
    )


ID_ROOT = 0
ID_HEADER = 10
ID_BATTERY = 11
ID_BLE_STATUS = 12

ID_SEP_TOP = 20
ID_ANC = 21
ID_TRANSPARENCY = 22
ID_OFF = 23
ID_SCENE_SUBMENU = 24

ID_SEP_GAME = 30
ID_GAME_MODE = 31

ID_SEP_ACTIONS = 40
ID_RECONNECT = 41
ID_WAKE_BLE = 42
ID_SEP_APP = 50
ID_LANG_SUBMENU = 51
ID_ABOUT = 52
ID_REPORT_BUG = 53
ID_SEP_QUIT = 60
ID_QUIT = 43


def build_menu_tree(state: TrayState, handlers: dict[str, Callable[..., None]]) -> MenuNode:
    lang = state.lang
    conn_text = tr(lang, "connected") if state.classic_connected else tr(lang, "disconnected")
    header_label = f"{state.classic_name or 'QCY Melobuds ANC'} — {conn_text}"
    bat_label = f"{tr(lang, 'battery_prefix')}: {format_battery_line(state)}"

    ble_ready = state.ble_connected
    anc_mode = state.anc.mode if state.anc else None
    anc_scene = state.anc.scene if state.anc else None
    anc_level = state.anc.level if state.anc else None

    scene_children: list[MenuNode] = []
    for scene_idx, (scene_key, scene_title) in enumerate(
        (
            ("noisy", tr(lang, "scene_noisy")),
            ("commuting", tr(lang, "scene_commuting")),
            ("indoor", tr(lang, "scene_indoor")),
        )
    ):
        base_id = 100 + scene_idx * 10
        for lvl in (1, 2, 3):
            is_cur = anc_mode == "anc" and anc_scene == scene_key and anc_level == lvl
            scene_children.append(
                _item(
                    base_id + lvl,
                    tr(lang, "scene_level_fmt", scene=scene_title, level=lvl),
                    enabled=ble_ready,
                    toggle_type="radio",
                    checked=is_cur,
                    on_click=lambda s=scene_key, l=lvl: handlers["set_anc"](s, l),
                )
            )
    scene_children.append(_separator(130))
    for lvl in range(0, 7):
        is_cur = anc_mode == "transparency" and anc_level == lvl
        scene_children.append(
            _item(
                140 + lvl,
                tr(lang, "transparency_level_fmt", level=lvl),
                enabled=ble_ready,
                toggle_type="radio",
                checked=is_cur,
                on_click=lambda l=lvl: handlers["set_anc"]("transparency", l),
            )
        )

    set_lang_cb = handlers.get("set_lang")
    open_url_cb = handlers.get("open_url")
    lang_children = [
        _item(
            200 + idx,
            label,
            enabled=True,
            toggle_type="radio",
            checked=(lang == code),
            on_click=(lambda c=code, cb=set_lang_cb: cb(c) if cb else None),
        )
        for idx, (code, label) in enumerate(SUPPORTED_LANGUAGES)
    ]

    reconnect_label = (
        tr(lang, "connecting_ble")
        if state.ble_busy
        else (tr(lang, "refresh_ble") if ble_ready else tr(lang, "reconnect_ble"))
    )
    ble_hint = tr(lang, "ble_connecting") if state.ble_busy else tr(lang, "ble_asleep_hint")
    show_ble_hint = state.classic_connected and not ble_ready
    show_wake_ble = state.classic_connected and not ble_ready and not state.ble_busy

    children = [
        _item(ID_HEADER, header_label, enabled=False),
        _item(ID_BATTERY, bat_label, enabled=False),
        _item(ID_BLE_STATUS, ble_hint, enabled=False, visible=show_ble_hint),
        _separator(ID_SEP_TOP),
        _item(
            ID_ANC,
            tr(lang, "anc"),
            enabled=ble_ready,
            toggle_type="radio",
            checked=(anc_mode == "anc"),
            on_click=lambda: handlers["set_anc"]("anc", None),
        ),
        _item(
            ID_TRANSPARENCY,
            tr(lang, "transparency"),
            enabled=ble_ready,
            toggle_type="radio",
            checked=(anc_mode == "transparency"),
            on_click=lambda: handlers["set_anc"]("transparency", None),
        ),
        _item(
            ID_OFF,
            tr(lang, "off_normal"),
            enabled=ble_ready,
            toggle_type="radio",
            checked=(anc_mode == "off"),
            on_click=lambda: handlers["set_anc"]("off", None),
        ),
        _item(
            ID_SCENE_SUBMENU,
            tr(lang, "scene_submenu"),
            enabled=ble_ready,
            submenu=scene_children,
        ),
        _separator(ID_SEP_GAME),
        _item(
            ID_GAME_MODE,
            tr(lang, "game_mode"),
            enabled=ble_ready,
            toggle_type="checkmark",
            checked=bool(state.game_mode),
            on_click=lambda: handlers["toggle_game"](),
        ),
        _separator(ID_SEP_ACTIONS),
        _item(
            ID_RECONNECT,
            reconnect_label,
            enabled=not state.ble_busy,
            on_click=lambda: handlers["reconnect"](),
        ),
        _item(
            ID_WAKE_BLE,
            tr(lang, "wake_ble"),
            enabled=True,
            visible=show_wake_ble,
            on_click=lambda: handlers["wake_ble"](),
        ),
        _separator(ID_SEP_APP),
        _item(
            ID_LANG_SUBMENU,
            tr(lang, "language"),
            enabled=True,
            submenu=lang_children,
        ),
        _item(
            ID_ABOUT,
            tr(lang, "about"),
            enabled=True,
            on_click=lambda cb=open_url_cb: cb(REPO_URL) if cb else None,
        ),
        _item(
            ID_REPORT_BUG,
            tr(lang, "report_bug"),
            enabled=True,
            on_click=lambda cb=open_url_cb: cb(ISSUES_URL) if cb else None,
        ),
        _separator(ID_SEP_QUIT),
        _item(
            ID_QUIT,
            tr(lang, "quit"),
            enabled=True,
            on_click=lambda: handlers["quit"](),
        ),
    ]
    return MenuNode(id=ID_ROOT, props={"children-display": GLib.Variant("s", "submenu")}, children=children)


class MenuExporter:
    """Exports com.canonical.dbusmenu on a Gio.DBusConnection."""

    def __init__(
        self,
        handlers: dict[str, Callable[..., None]],
        initial_state: TrayState | None = None,
    ) -> None:
        self.handlers = handlers
        self.revision = 1
        self._nodes: dict[int, MenuNode] = {}
        self._root = MenuNode(id=0)
        self._structure: tuple = ()
        self._last_state_key: tuple | None = None
        self._conn: Gio.DBusConnection | None = None
        self._reg_id: int = 0
        self._dirty = False
        self.update_state(initial_state or TrayState())

    def _index(self, node: MenuNode) -> None:
        self._nodes[node.id] = node
        for child in node.children:
            self._index(child)

    def update_state(self, state: TrayState) -> None:
        state_key = (
            state.classic_connected,
            state.classic_name,
            state.hfp_battery,
            state.ble_connected,
            state.ble_busy,
            state.battery,
            state.anc,
            state.game_mode,
            state.lang,
        )
        if state_key == self._last_state_key and self._nodes:
            return
        self._last_state_key = state_key

        old_nodes = dict(self._nodes)
        old_structure = self._structure

        self._root = build_menu_tree(state, self.handlers)
        self._nodes.clear()
        self._index(self._root)
        new_structure = _structure_signature(self._root)
        self._structure = new_structure

        updated_props: list[tuple[int, dict[str, GLib.Variant]]] = []
        removed_props: list[tuple[int, list[str]]] = []
        if old_nodes:
            for item_id, new_node in self._nodes.items():
                old_node = old_nodes.get(item_id)
                if old_node is None:
                    continue
                changed = {
                    k: v
                    for k, v in new_node.props.items()
                    if k not in old_node.props or not _variants_equal(old_node.props[k], v)
                }
                if changed:
                    updated_props.append((item_id, changed))
                removed = [k for k in old_node.props if k not in new_node.props]
                if removed:
                    removed_props.append((item_id, removed))

        structure_changed = new_structure != old_structure
        if structure_changed:
            self.revision += 1
            self._dirty = True
        elif updated_props or removed_props:
            self.revision += 1

        if self._conn is not None:
            if structure_changed:
                try:
                    self._conn.emit_signal(
                        None,
                        MENU_PATH,
                        DBUSMENU_IFACE,
                        "LayoutUpdated",
                        GLib.Variant("(ui)", (self.revision, 0)),
                    )
                except GLib.Error:
                    pass
            if updated_props or removed_props:
                try:
                    self._conn.emit_signal(
                        None,
                        MENU_PATH,
                        DBUSMENU_IFACE,
                        "ItemsPropertiesUpdated",
                        GLib.Variant("(a(ia{sv})a(ias))", (updated_props, removed_props)),
                    )
                except GLib.Error:
                    pass

    def _filter_props(self, node: MenuNode, prop_names: list[str]) -> dict[str, GLib.Variant]:
        if not prop_names:
            return dict(node.props)
        return {k: v for k, v in node.props.items() if k in prop_names}

    def encode_layout_node(self, node: MenuNode, depth: int, prop_names: list[str]) -> GLib.Variant:
        props = self._filter_props(node, prop_names)
        if depth == 0:
            children_variants: list[GLib.Variant] = []
        else:
            next_depth = depth - 1 if depth > 0 else -1
            children_variants = [
                self.encode_layout_node(c, next_depth, prop_names) for c in node.children
            ]
        return GLib.Variant("(ia{sv}av)", (node.id, props, children_variants))

    def get_layout(self, parent_id: int, depth: int, prop_names: list[str]) -> tuple[int, GLib.Variant]:
        if parent_id == ID_ROOT:
            self._dirty = False
        node = self._nodes.get(parent_id, self._root)
        return self.revision, self.encode_layout_node(node, depth, prop_names)

    def get_group_properties(
        self, ids: list[int], prop_names: list[str]
    ) -> list[tuple[int, dict[str, GLib.Variant]]]:
        out: list[tuple[int, dict[str, GLib.Variant]]] = []
        for item_id in ids:
            node = self._nodes.get(item_id)
            if node is not None:
                out.append((item_id, self._filter_props(node, prop_names)))
        return out

    def handle_event(self, item_id: int, event_id: str) -> None:
        if event_id != "clicked":
            return
        node = self._nodes.get(item_id)
        if node and node.on_click is not None:
            node.on_click()

    def register(self, conn: Gio.DBusConnection) -> None:
        self._conn = conn
        info = Gio.DBusNodeInfo.new_for_xml(DBUSMENU_XML).interfaces[0]
        self._reg_id = conn.register_object(
            MENU_PATH,
            info,
            self._on_method_call,
            self._on_get_property,
            None,
        )

    def unregister(self) -> None:
        if self._conn is not None and self._reg_id:
            self._conn.unregister_object(self._reg_id)
            self._reg_id = 0

    def _on_get_property(self, conn, sender, path, iface, prop_name):
        if prop_name == "Version":
            return GLib.Variant("u", 3)
        if prop_name == "TextDirection":
            return GLib.Variant("s", "ltr")
        if prop_name == "Status":
            return GLib.Variant("s", "normal")
        if prop_name == "IconThemePath":
            return GLib.Variant("as", [])
        return None

    def _on_method_call(self, conn, sender, path, iface, method, params, invocation):
        args = params.unpack()
        if method == "GetLayout":
            parent_id, depth, prop_names = args
            rev, layout = self.get_layout(parent_id, depth, list(prop_names))
            invocation.return_value(GLib.Variant.new_tuple(GLib.Variant("u", rev), layout))
            return
        if method == "GetGroupProperties":
            ids, prop_names = args
            props_list = self.get_group_properties(list(ids), list(prop_names))
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (props_list,)))
            return
        if method == "GetProperty":
            item_id, name = args
            node = self._nodes.get(item_id)
            val = node.props.get(name) if node else None
            if val is None:
                val = GLib.Variant("s", "")
            invocation.return_value(GLib.Variant("(v)", (val,)))
            return
        if method == "Event":
            item_id, event_id, _data, _ts = args
            self.handle_event(item_id, event_id)
            invocation.return_value(None)
            return
        if method == "EventGroup":
            for item_id, event_id, _data, _ts in args[0]:
                self.handle_event(item_id, event_id)
            invocation.return_value(GLib.Variant("(ai)", ([],)))
            return
        if method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (self._dirty,)))
            return
        if method == "AboutToShowGroup":
            updates = [ID_ROOT] if self._dirty and ID_ROOT in args[0] else []
            invocation.return_value(GLib.Variant("(aiai)", (updates, [])))
            return
        invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", f"Unknown {method}")


class StatusNotifierExporter:
    """Exports org.kde.StatusNotifierItem and registers with StatusNotifierWatcher."""

    def __init__(self, state: TrayState) -> None:
        self.state = state
        self._conn: Gio.DBusConnection | None = None
        self._reg_id: int = 0
        self._watch_id: int = 0
        self._last_snapshot: tuple[str, str, str, str] | None = None

    def register(self, conn: Gio.DBusConnection) -> None:
        self._conn = conn
        info = Gio.DBusNodeInfo.new_for_xml(SNI_XML).interfaces[0]
        self._reg_id = conn.register_object(
            SNI_PATH,
            info,
            self._on_method_call,
            self._on_get_property,
            None,
        )
        self._watch_id = Gio.bus_watch_name_on_connection(
            conn,
            WATCHER_NAME,
            Gio.BusNameWatcherFlags.NONE,
            self._on_watcher_appeared,
            None,
        )

    def unregister(self) -> None:
        if self._watch_id:
            Gio.bus_unwatch_name(self._watch_id)
            self._watch_id = 0
        if self._conn is not None and self._reg_id:
            self._conn.unregister_object(self._reg_id)
            self._reg_id = 0

    def _on_watcher_appeared(self, conn: Gio.DBusConnection, name: str, owner: str) -> None:
        conn.call(
            WATCHER_NAME,
            WATCHER_PATH,
            WATCHER_IFACE,
            "RegisterStatusNotifierItem",
            GLib.Variant("(s)", (SNI_PATH,)),
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
            self._on_register_done,
        )

    def _on_register_done(self, conn, res) -> None:
        try:
            conn.call_finish(res)
        except GLib.Error as exc:
            print(f"StatusNotifierItem registration warning: {exc.message}", file=sys.stderr)

    def update_state(self, state: TrayState) -> None:
        self.state = state
        if self._conn is None:
            return
        label = format_tray_label(state)
        title, body = format_tooltip(state)
        icon_name = self._icon_name()
        snap = (label, title, body, icon_name)
        if snap == self._last_snapshot:
            return
        self._last_snapshot = snap
        changed = {
            "XAyatanaLabel": GLib.Variant("s", label),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", (icon_name, [], title, body)),
            "Title": GLib.Variant("s", title),
            "IconName": GLib.Variant("s", icon_name),
            "Status": GLib.Variant("s", "Active"),
        }
        try:
            self._conn.emit_signal(
                None,
                SNI_PATH,
                PROPS_IFACE,
                "PropertiesChanged",
                GLib.Variant("(sa{sv}as)", (SNI_IFACE, changed, [])),
            )
        except GLib.Error:
            pass
        for sig, arg in (
            ("XAyatanaNewLabel", GLib.Variant("(ss)", (label, ""))),
            ("NewToolTip", None),
            ("NewIcon", None),
            ("NewStatus", GLib.Variant("(s)", ("Active",))),
        ):
            try:
                self._conn.emit_signal(None, SNI_PATH, SNI_IFACE, sig, arg)
            except GLib.Error:
                pass

    def _icon_name(self) -> str:
        return "audio-headphones-symbolic"

    def _on_get_property(self, conn, sender, path, iface, prop_name):
        title, body = format_tooltip(self.state)
        label = format_tray_label(self.state)
        mapping = {
            "Category": GLib.Variant("s", "Hardware"),
            "Id": GLib.Variant("s", "qcy-melobuds-anc"),
            "Title": GLib.Variant("s", title),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", self._icon_name()),
            "IconThemePath": GLib.Variant("s", ""),
            "IconAccessibleDesc": GLib.Variant("s", title),
            "AttentionIconName": GLib.Variant("s", ""),
            "OverlayIconName": GLib.Variant("s", ""),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", (self._icon_name(), [], title, body)),
            "ItemIsMenu": GLib.Variant("b", True),
            "Menu": GLib.Variant("o", MENU_PATH),
            "XAyatanaLabel": GLib.Variant("s", label),
            "XAyatanaLabelGuide": GLib.Variant("s", ""),
            "XAyatanaOrderingIndex": GLib.Variant("u", 0),
        }
        return mapping.get(prop_name)

    def _on_method_call(self, conn, sender, path, iface, method, params, invocation):
        if method in ("ContextMenu", "SecondaryActivate", "XAyatanaSecondaryActivate", "Scroll"):
            invocation.return_value(None)
            return
        invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", f"Unknown {method}")


class BluezTrayController:
    """Maintains persistent BlueZ BLE GATT state without disturbing Classic audio."""

    adapter_path: str = ADAPTER_PATH

    def __init__(self, on_state_changed: Callable[[TrayState], None], initial_lang: str = "en") -> None:
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.on_state_changed = on_state_changed
        self.state = TrayState(lang=initial_lang)

        self.adapter_path = ADAPTER_PATH
        self.classic_path: str | None = None
        self.ble_path: str | None = None
        self.chars: dict[str, tuple[str, list[str]]] = {}
        self._char_paths: set[str] = set()
        self.notify_paths: list[str] = []

        self._sub_ids: list[int] = []
        self._write_queue: deque[bytes] = deque()
        self._writing = False
        self._scanning = False
        self._started_discovery = False
        self._ble_connecting = False
        self._ble_fallback_scan = False
        self._setting_up_gatt = False
        self._pending_notifies = 0
        self._notify_failed = False
        self._waking_ble = False
        self._auto_retry_count = 0
        self._cached_mac_for: str | None = None
        self._cached_mac_val: str | None = None
        self._scan_timer_id: int | None = None
        self._attach_timer_id: int | None = None
        self._wake_timer_id: int | None = None
        self._poll_timer_id: int | None = None
        self._ble_connect_timer_id: int | None = None
        self._retry_timer_id: int | None = None
        self._write_timer_id: int | None = None
        self._closing = False

    def _cancel_timer(self, attr: str) -> None:
        tid = getattr(self, attr)
        if tid is not None:
            GLib.source_remove(tid)
            setattr(self, attr, None)

    def start(self) -> None:
        self._sub_ids.append(
            self.bus.signal_subscribe(
                BLUEZ_SERVICE,
                PROPS_IFACE,
                "PropertiesChanged",
                None,
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_props_changed,
            )
        )
        self._sub_ids.append(
            self.bus.signal_subscribe(
                BLUEZ_SERVICE,
                OM_IFACE,
                "InterfacesAdded",
                "/",
                None,
                Gio.DBusSignalFlags.NONE,
                self._on_interfaces_added,
            )
        )
        self._poll_timer_id = GLib.timeout_add_seconds(60, self._on_battery_poll)
        self.refresh_all()

    def stop(self) -> None:
        self._closing = True
        for tid_attr in (
            "_scan_timer_id",
            "_attach_timer_id",
            "_wake_timer_id",
            "_poll_timer_id",
            "_ble_connect_timer_id",
            "_retry_timer_id",
            "_write_timer_id",
        ):
            self._cancel_timer(tid_attr)
        if self._scanning or self._started_discovery:
            self._stop_discovery()
        for sid in self._sub_ids:
            self.bus.signal_unsubscribe(sid)
        self._sub_ids.clear()
        self._teardown_ble(disconnect_ble=True)

    def _emit_state(self) -> None:
        self.on_state_changed(self.state)

    def _get_managed_objects(self) -> dict[str, dict[str, dict[str, Any]]]:
        res = self.bus.call_sync(
            BLUEZ_SERVICE,
            "/",
            OM_IFACE,
            "GetManagedObjects",
            None,
            GLib.VariantType("(a{oa{sa{sv}}})"),
            Gio.DBusCallFlags.NONE,
            5000,
            None,
        )
        return res.unpack()[0]

    def refresh_all(self) -> None:
        try:
            objs = self._get_managed_objects()
        except GLib.Error as exc:
            self.state.ble_note = f"BlueZ error: {exc.message}"
            self._emit_state()
            return

        self._update_classic_from_objects(objs)
        self._emit_state()

        if self.state.classic_connected and not self.state.ble_connected and not self.state.ble_busy:
            self.attach_ble()

    def _update_classic_from_objects(self, objs: dict[str, dict[str, dict[str, Any]]]) -> None:
        candidates: list[tuple[str, dict[str, Any], int | None]] = []
        for path, ifaces in objs.items():
            dev = ifaces.get(DEVICE_IFACE)
            if not dev:
                continue
            name = str(dev.get("Name", "") or dev.get("Alias", ""))
            paired = bool(dev.get("Paired", False))
            if paired and "melobuds anc" in name.lower():
                bat_iface = ifaces.get(BATTERY_IFACE)
                bat_pct = int(bat_iface["Percentage"]) if bat_iface and "Percentage" in bat_iface else None
                candidates.append((path, dev, bat_pct))

        if not candidates:
            adapters: list[tuple[bool, bool, str]] = []
            for path, ifaces in objs.items():
                props = ifaces.get(ADAPTER_IFACE)
                if props is not None:
                    adapters.append((bool(props.get("Powered", False)), path == ADAPTER_PATH, path))
            if adapters:
                adapters.sort(key=lambda item: (item[0], item[1]), reverse=True)
                self.adapter_path = adapters[0][2]
            return
        candidates.sort(key=lambda item: (bool(item[1].get("Connected", False)), item[2] is not None), reverse=True)
        path, dev, bat_pct = candidates[0]
        self.adapter_path = adapter_path_from_device(path, self.adapter_path)
        self.classic_path = path
        self.state.classic_mac = str(dev.get("Address", "")).upper()
        self.state.classic_name = str(dev.get("Name", "") or dev.get("Alias", "QCY Melobuds ANC"))
        self.state.classic_connected = bool(dev.get("Connected", False))
        self.state.hfp_battery = bat_pct

    def _cached_ble_mac(self) -> str | None:
        if not self.state.classic_mac:
            return None
        if self._cached_mac_for != self.state.classic_mac:
            cached = load_mac_cache().get(self.state.classic_mac)
            self._cached_mac_for = self.state.classic_mac
            self._cached_mac_val = str(cached["ble_mac"]).upper() if cached and cached.get("ble_mac") else None
        return self._cached_mac_val

    def attach_ble(self) -> None:
        if self._closing or self.state.ble_busy:
            return
        self._auto_retry_count = 0
        self._begin_ble_attach()

    def _begin_ble_attach(self) -> None:
        if self._closing or self.state.ble_connected:
            return
        self._cancel_timer("_retry_timer_id")
        self.state.ble_busy = True
        self.state.ble_note = None

        try:
            objs = self._get_managed_objects()
        except GLib.Error as exc:
            self.state.ble_busy = False
            self.state.ble_note = f"BlueZ error: {exc.message}"
            self._emit_state()
            return

        self._update_classic_from_objects(objs)
        self._emit_state()

        c_mac = self._cached_ble_mac()
        if c_mac:
            c_path = mac_to_dev_path(c_mac, adapter_path=self.adapter_path)
            if c_path in objs:
                self._connect_ble_path(c_path, c_mac, fallback_scan=True)
                return

        self._start_le_scan(objs)

    def _start_le_scan(self, objs: dict[str, dict[str, dict[str, Any]]] | None = None) -> None:
        if self._closing:
            return
        if objs is not None:
            for path, ifaces in objs.items():
                dev = ifaces.get(DEVICE_IFACE)
                if dev and self._check_advert(path, dev, live_scan=False):
                    return

        self._scanning = True
        self._started_discovery = False
        try:
            self.bus.call_sync(
                BLUEZ_SERVICE,
                self.adapter_path,
                ADAPTER_IFACE,
                "SetDiscoveryFilter",
                GLib.Variant("(a{sv})", ({"Transport": GLib.Variant("s", "le"), "DuplicateData": GLib.Variant("b", True)},)),
                None,
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            )
            self.bus.call_sync(
                BLUEZ_SERVICE,
                self.adapter_path,
                ADAPTER_IFACE,
                "StartDiscovery",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            )
            self._started_discovery = True
        except GLib.Error as exc:
            if "InProgress" not in exc.message:
                self._scanning = False
                self._started_discovery = False
                self.state.ble_busy = False
                self.state.ble_note = "BLE scan unavailable"
                self._emit_state()
                return

        self._cancel_timer("_scan_timer_id")
        self._scan_timer_id = GLib.timeout_add_seconds(8, self._on_scan_timeout)

    def _stop_discovery(self) -> None:
        self._cancel_timer("_scan_timer_id")
        self._scanning = False
        if not self._started_discovery:
            return
        self._started_discovery = False
        try:
            self.bus.call_sync(
                BLUEZ_SERVICE,
                self.adapter_path,
                ADAPTER_IFACE,
                "StopDiscovery",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
        except GLib.Error:
            pass

    def _on_scan_timeout(self) -> bool:
        self._scan_timer_id = None
        self._stop_discovery()
        if not self.state.ble_connected and self.state.ble_busy:
            self.state.ble_busy = False
            self.state.ble_note = "BLE sleeping (wake via case/reconnect)"
            self._emit_state()
        return False

    def _extract_advert(self, props: dict[str, Any]) -> QcyAdvert | None:
        mfr = props.get("ManufacturerData")
        if not mfr:
            return None
        for cid in QCY_ALT_COMPANY_IDS:
            if cid in mfr:
                return parse_advert(bytes(mfr[cid]))
        return None

    def _check_advert(self, path: str, props: dict[str, Any], live_scan: bool = False) -> bool:
        if not path.startswith(self.adapter_path + "/"):
            return False
        adv = self._extract_advert(props)
        cached_mac = self._cached_ble_mac()
        cached_hit = False
        if adv is not None:
            if self.state.classic_mac and not adv.matches_mac(self.state.classic_mac):
                return False
        elif live_scan and cached_mac and path == mac_to_dev_path(cached_mac, adapter_path=self.adapter_path) and "RSSI" in props:
            cached_hit = True
        else:
            return False

        ble_mac = str(props.get("Address", "")).upper()
        if not ble_mac and "/dev_" in path:
            ble_mac = path.rsplit("/dev_", 1)[-1].replace("_", ":").upper()
        if cached_hit and not ble_mac:
            ble_mac = cached_mac or ""

        if adv is not None:
            if adv.battery.has_any:
                self.state.battery = adv.battery
            if self.state.classic_mac and ble_mac:
                save_mac_cache(self.state.classic_mac, ble_mac, adv.vendor_id)
                self._cached_mac_for = self.state.classic_mac
                self._cached_mac_val = ble_mac
        self._stop_discovery()
        self._connect_ble_path(path, ble_mac, fallback_scan=False)
        return True

    def _connect_ble_path(self, ble_path: str, ble_mac: str, fallback_scan: bool) -> None:
        self._cancel_timer("_ble_connect_timer_id")
        self._ble_connecting = False
        self._ble_fallback_scan = fallback_scan
        self.ble_path = ble_path
        self.state.ble_mac = ble_mac
        try:
            res = self.bus.call_sync(
                BLUEZ_SERVICE,
                ble_path,
                PROPS_IFACE,
                "GetAll",
                GLib.Variant("(s)", (DEVICE_IFACE,)),
                GLib.VariantType("(a{sv})"),
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            )
            props = res.unpack()[0]
        except GLib.Error:
            self._ble_fallback_scan = False
            if fallback_scan:
                self._start_le_scan()
            else:
                self.state.ble_busy = False
                self.state.ble_note = "BLE device lost"
                self._emit_state()
            return

        if bool(props.get("ServicesResolved", False)):
            self._ble_fallback_scan = False
            self._setup_gatt()
            return

        self._ble_connect_timer_id = GLib.timeout_add_seconds(10, self._on_ble_connect_timeout)
        if bool(props.get("Connected", False)):
            return

        self._ble_connecting = True
        self.bus.call(
            BLUEZ_SERVICE,
            ble_path,
            DEVICE_IFACE,
            "Connect",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            12000,
            None,
            lambda conn, res_async: self._on_ble_connect_done(conn, res_async, fallback_scan),
        )

    def _on_ble_connect_done(self, conn: Gio.DBusConnection, res: Gio.AsyncResult, fallback_scan: bool) -> None:
        self._ble_connecting = False
        if self._closing:
            return
        try:
            conn.call_finish(res)
        except GLib.Error as exc:
            self._cancel_timer("_ble_connect_timer_id")
            self._ble_fallback_scan = False
            if fallback_scan:
                self._start_le_scan()
                return
            self.state.ble_busy = False
            self.state.ble_note = f"BLE connect failed: {exc.message}"
            self._emit_state()
            self._maybe_schedule_retry()
            return

        if self.state.ble_connected or self._setting_up_gatt:
            self._cancel_timer("_ble_connect_timer_id")
            self._ble_fallback_scan = False
            return

        try:
            resolved = self.bus.call_sync(
                BLUEZ_SERVICE,
                self.ble_path,
                PROPS_IFACE,
                "Get",
                GLib.Variant("(ss)", (DEVICE_IFACE, "ServicesResolved")),
                GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            ).unpack()[0]
            if resolved:
                self._cancel_timer("_ble_connect_timer_id")
                self._ble_fallback_scan = False
                self._setup_gatt()
        except GLib.Error as exc:
            self._cancel_timer("_ble_connect_timer_id")
            self._ble_fallback_scan = False
            if fallback_scan:
                self._start_le_scan()
            else:
                self.state.ble_busy = False
                self.state.ble_note = f"BLE GATT check failed: {exc.message}"
                self._emit_state()
                self._maybe_schedule_retry()

    def _on_ble_connect_timeout(self) -> bool:
        self._ble_connect_timer_id = None
        self._ble_connecting = False
        if self._closing or self.state.ble_connected or self._setting_up_gatt:
            self._ble_fallback_scan = False
            return False
        fallback = self._ble_fallback_scan
        self._ble_fallback_scan = False
        if fallback:
            self._start_le_scan()
        else:
            self.state.ble_busy = False
            self.state.ble_note = "BLE connect timed out"
            self._emit_state()
            self._maybe_schedule_retry()
        return False

    def _setup_gatt(self) -> None:
        if self._closing or not self.ble_path or self.state.ble_connected or self._setting_up_gatt:
            return
        self._cancel_timer("_ble_connect_timer_id")
        self._ble_fallback_scan = False
        self._setting_up_gatt = True
        try:
            objs = self._get_managed_objects()
        except GLib.Error as exc:
            self._setting_up_gatt = False
            self.state.ble_busy = False
            self.state.ble_note = f"GATT error: {exc.message}"
            self._emit_state()
            self._maybe_schedule_retry()
            return

        service_path = None
        for path, ifaces in objs.items():
            svc = ifaces.get(GATT_SERVICE_IFACE)
            if svc and str(svc.get("Device", "")) == self.ble_path and str(svc.get("UUID", "")).lower() == SERVICE_MAIN:
                service_path = path
                break

        if not service_path:
            self._setting_up_gatt = False
            self.state.ble_busy = False
            self.state.ble_note = "QCY service 0xA001 not found"
            self._emit_state()
            self._maybe_schedule_retry()
            return

        self.chars.clear()
        for path, ifaces in objs.items():
            ch = ifaces.get(GATT_CHAR_IFACE)
            if ch and str(ch.get("Service", "")) == service_path:
                uuid = str(ch.get("UUID", "")).lower()
                flags = [str(f) for f in ch.get("Flags", [])]
                self.chars[uuid] = (path, flags)

        if CHAR_CMD not in self.chars or CHAR_NOTIFY not in self.chars:
            self.chars.clear()
            self._char_paths.clear()
            self._setting_up_gatt = False
            self.state.ble_busy = False
            self.state.ble_note = "Missing 1001/1002 characteristics"
            self._emit_state()
            self._maybe_schedule_retry()
            return
        self._char_paths = {c_path for c_path, _ in self.chars.values()}

        self._pending_notifies = 0
        self._notify_failed = False
        notify_targets: list[tuple[str, str]] = []
        for uuid in (CHAR_NOTIFY, CHAR_BATTERY):
            entry = self.chars.get(uuid)
            if not entry:
                continue
            c_path, flags = entry
            if "notify" in flags or "indicate" in flags:
                notify_targets.append((uuid, c_path))

        if not notify_targets:
            self._finish_gatt_setup()
            return

        self._pending_notifies = len(notify_targets)
        for uuid, c_path in notify_targets:
            self.bus.call(
                BLUEZ_SERVICE,
                c_path,
                GATT_CHAR_IFACE,
                "StartNotify",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                4000,
                None,
                lambda c, r, u=uuid, p=c_path: self._on_notify_started(c, r, u, p),
            )

    def _on_notify_started(self, conn: Gio.DBusConnection, res: Gio.AsyncResult, uuid: str, c_path: str) -> None:
        if self._closing or not self._setting_up_gatt:
            return
        try:
            conn.call_finish(res)
            if c_path not in self.notify_paths:
                self.notify_paths.append(c_path)
        except GLib.Error as exc:
            if uuid == CHAR_NOTIFY:
                self._notify_failed = True
                self.state.ble_note = f"Notify failed: {exc.message}"
        self._pending_notifies = max(0, self._pending_notifies - 1)
        if self._pending_notifies == 0:
            if self._notify_failed:
                note = self.state.ble_note or "BLE notify failed"
                self._teardown_ble(disconnect_ble=False)
                self.state.ble_note = note
                self._emit_state()
                self._maybe_schedule_retry()
            else:
                self._finish_gatt_setup()

    def _finish_gatt_setup(self) -> None:
        if self._closing or not self._setting_up_gatt:
            return
        self._setting_up_gatt = False
        self._auto_retry_count = 0
        self.state.ble_connected = True
        self.state.ble_busy = False
        self.state.ble_note = None
        self._emit_state()

        self._read_char_async(CHAR_VERSION, self._on_version_read)
        self._read_char_async(CHAR_BATTERY, self._on_battery_read)
        self.enqueue_write(encode_request(CMD_ANC_LEGACY))
        self.enqueue_write(encode_request(CMD_GAME_MODE))

    def _read_char_async(self, uuid: str, callback: Callable[[bytes], None]) -> None:
        entry = self.chars.get(uuid)
        if not entry:
            return
        c_path, flags = entry
        if "read" not in flags:
            return
        self.bus.call(
            BLUEZ_SERVICE,
            c_path,
            GATT_CHAR_IFACE,
            "ReadValue",
            GLib.Variant("(a{sv})", ({},)),
            GLib.VariantType("(ay)"),
            Gio.DBusCallFlags.NONE,
            4000,
            None,
            lambda conn, res: self._on_read_done(conn, res, callback),
        )

    def _on_read_done(self, conn: Gio.DBusConnection, res: Gio.AsyncResult, callback: Callable[[bytes], None]) -> None:
        try:
            raw = bytes(conn.call_finish(res).unpack()[0])
            callback(raw)
        except GLib.Error:
            pass

    def _on_version_read(self, raw: bytes) -> None:
        ver = decode_version(raw)
        if ver and ver != self.state.firmware:
            self.state.firmware = ver
            self._emit_state()

    def _on_battery_read(self, raw: bytes) -> None:
        bat = parse_battery_payload(raw)
        if bat.has_any and bat != self.state.battery:
            self.state.battery = bat
            self._emit_state()

    def enqueue_write(self, payload: bytes) -> None:
        if not self.state.ble_connected or CHAR_CMD not in self.chars:
            return
        self._write_queue.append(payload)
        if not self._writing:
            self._pump_writes()

    def _pump_writes(self) -> None:
        if self._closing or not self._write_queue or not self.state.ble_connected:
            self._writing = False
            return
        entry = self.chars.get(CHAR_CMD)
        if not entry:
            self._write_queue.clear()
            self._writing = False
            return

        self._writing = True
        payload = self._write_queue.popleft()
        c_path, flags = entry
        write_type = "request" if "write" in flags else "command"
        self.bus.call(
            BLUEZ_SERVICE,
            c_path,
            GATT_CHAR_IFACE,
            "WriteValue",
            GLib.Variant("(aya{sv})", (list(payload), {"type": GLib.Variant("s", write_type)})),
            None,
            Gio.DBusCallFlags.NONE,
            4000,
            None,
            self._on_write_done,
        )

    def _on_write_done(self, conn: Gio.DBusConnection, res: Gio.AsyncResult) -> None:
        try:
            conn.call_finish(res)
        except GLib.Error as exc:
            msg = exc.message or ""
            if any(tok in msg for tok in ("NotConnected", "Not Connected", "UnknownObject", "DoesNotExist")):
                self._teardown_ble(disconnect_ble=False)
                self.state.ble_note = "BLE disconnected"
                self._emit_state()
                if self.state.classic_connected and not self._waking_ble:
                    self._maybe_schedule_retry()
                return
            self.state.ble_note = f"Write error: {msg}"
            self._emit_state()
        if self._closing:
            self._writing = False
            return
        if self._write_queue:
            self._cancel_timer("_write_timer_id")
            self._write_timer_id = GLib.timeout_add(120, self._schedule_next_write)
        else:
            self._writing = False

    def _schedule_next_write(self) -> bool:
        self._write_timer_id = None
        self._pump_writes()
        return False

    def set_anc(self, mode: str, level: int | None = None) -> None:
        self.enqueue_write(encode_anc(mode, level))
        GLib.timeout_add(250, self._query_anc_after_write)

    def _query_anc_after_write(self) -> bool:
        if not self._closing:
            self.enqueue_write(encode_request(CMD_ANC_LEGACY))
        return False

    def toggle_game_mode(self) -> None:
        target = not bool(self.state.game_mode)
        self.enqueue_write(encode_game_mode(target))
        GLib.timeout_add(250, self._query_game_after_write)

    def _query_game_after_write(self) -> bool:
        if not self._closing:
            self.enqueue_write(encode_request(CMD_GAME_MODE))
        return False

    def set_language(self, lang: str) -> None:
        saved = save_language(lang)
        if saved != self.state.lang:
            self.state.lang = saved
            self._emit_state()

    def wake_ble_via_reconnect(self) -> None:
        """Reconnect Classic BT when user clicks Wake BLE so the earbuds re-advertise BLE."""
        if self._closing or not self.classic_path or self.state.ble_busy or self._waking_ble:
            return
        self._waking_ble = True
        self._auto_retry_count = 0
        self._cancel_timer("_attach_timer_id")
        self._cancel_timer("_retry_timer_id")
        self.state.ble_busy = True
        self.state.ble_note = "Reconnecting audio to wake BLE..."
        self._emit_state()
        self.bus.call(
            BLUEZ_SERVICE,
            self.classic_path,
            DEVICE_IFACE,
            "Disconnect",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
            self._on_wake_disconnect_done,
        )

    def _on_wake_disconnect_done(self, conn: Gio.DBusConnection, res: Gio.AsyncResult) -> None:
        try:
            conn.call_finish(res)
        except GLib.Error:
            pass
        if self._closing:
            return
        self._cancel_timer("_wake_timer_id")
        self._wake_timer_id = GLib.timeout_add(1500, self._on_wake_reconnect_timer)

    def _on_wake_reconnect_timer(self) -> bool:
        self._wake_timer_id = None
        if self._closing or not self.classic_path:
            self._waking_ble = False
            self.state.ble_busy = False
            self._emit_state()
            return False
        self.bus.call(
            BLUEZ_SERVICE,
            self.classic_path,
            DEVICE_IFACE,
            "Connect",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            10000,
            None,
            self._on_wake_connect_done,
        )
        return False

    def _on_wake_connect_done(self, conn: Gio.DBusConnection, res: Gio.AsyncResult) -> None:
        self._waking_ble = False
        if self._closing:
            return
        try:
            conn.call_finish(res)
        except GLib.Error as exc:
            self.state.ble_busy = False
            self.state.ble_note = f"Reconnect failed: {exc.message}"
            self._emit_state()
            return
        self._cancel_timer("_attach_timer_id")
        if not self.state.ble_connected:
            self._attach_timer_id = GLib.timeout_add(1500, self._delayed_attach)
        elif self.state.ble_busy:
            self.state.ble_busy = False
            self._emit_state()

    def _on_battery_poll(self) -> bool:
        if self.state.ble_connected:
            self._read_char_async(CHAR_BATTERY, self._on_battery_read)
        return not self._closing

    def _teardown_ble(self, disconnect_ble: bool = False) -> None:
        self._cancel_timer("_ble_connect_timer_id")
        self._cancel_timer("_write_timer_id")
        for c_path in list(self.notify_paths):
            try:
                self.bus.call_sync(
                    BLUEZ_SERVICE,
                    c_path,
                    GATT_CHAR_IFACE,
                    "StopNotify",
                    None,
                    None,
                    Gio.DBusCallFlags.NONE,
                    1500,
                    None,
                )
            except GLib.Error:
                pass
        self.notify_paths.clear()
        self.chars.clear()
        self._char_paths.clear()
        self._write_queue.clear()
        self._writing = False
        self._ble_connecting = False
        self._ble_fallback_scan = False
        self._setting_up_gatt = False
        self._pending_notifies = 0
        self._notify_failed = False

        if disconnect_ble and self.ble_path and self.ble_path != self.classic_path:
            try:
                self.bus.call_sync(
                    BLUEZ_SERVICE,
                    self.ble_path,
                    DEVICE_IFACE,
                    "Disconnect",
                    None,
                    None,
                    Gio.DBusCallFlags.NONE,
                    2000,
                    None,
                )
            except GLib.Error:
                pass

        self.state.ble_connected = False
        self.state.ble_busy = False

    def _handle_char_value(self, char_path: str, raw: bytes) -> None:
        bat_path = self.chars.get(CHAR_BATTERY, (None, []))[0]
        if char_path == bat_path:
            self._on_battery_read(raw)
            return

        changed = False
        for cmd_id, params in decode_frame(raw):
            if cmd_id == CMD_GAME_MODE:
                val = decode_game_mode(params)
                if val is not None and val != self.state.game_mode:
                    self.state.game_mode = val
                    changed = True
            elif cmd_id == CMD_ANC_LEGACY:
                anc = decode_anc_legacy(params)
                if anc is not None and anc != self.state.anc:
                    self.state.anc = anc
                    changed = True
            elif cmd_id == CMD_ANC_SETTING:
                anc = decode_anc_setting(params)
                if anc is not None and anc != self.state.anc:
                    self.state.anc = anc
                    changed = True
            elif cmd_id == CMD_BATTERY:
                bat = parse_battery_payload(params)
                if bat.has_any and bat != self.state.battery:
                    self.state.battery = bat
                    changed = True
            elif cmd_id == CMD_VERSION:
                ver = decode_version(params)
                if ver and ver != self.state.firmware:
                    self.state.firmware = ver
                    changed = True
        if changed:
            self._emit_state()

    def _maybe_schedule_retry(self) -> None:
        if (
            self._closing
            or not self.state.classic_connected
            or self.state.ble_connected
            or self.state.ble_busy
            or self._waking_ble
            or self._retry_timer_id is not None
            or self._auto_retry_count >= 2
        ):
            return
        self._auto_retry_count += 1
        self._retry_timer_id = GLib.timeout_add_seconds(4, self._on_retry_timer)

    def _on_retry_timer(self) -> bool:
        self._retry_timer_id = None
        if (
            not self._closing
            and self.state.classic_connected
            and not self.state.ble_connected
            and not self.state.ble_busy
            and not self._waking_ble
        ):
            self._begin_ble_attach()
        return False

    def _read_classic_hfp_battery(self) -> int | None:
        if not self.classic_path:
            return None
        try:
            res = self.bus.call_sync(
                BLUEZ_SERVICE,
                self.classic_path,
                PROPS_IFACE,
                "Get",
                GLib.Variant("(ss)", (BATTERY_IFACE, "Percentage")),
                GLib.VariantType("(v)"),
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            return int(res.unpack()[0])
        except GLib.Error:
            return None

    def _on_interfaces_added(self, conn, sender, obj_path, iface, signal_name, params) -> None:
        if self._closing:
            return
        added_path, ifaces = params.unpack()
        if added_path == self.classic_path and BATTERY_IFACE in ifaces and "Percentage" in ifaces[BATTERY_IFACE]:
            pct = int(ifaces[BATTERY_IFACE]["Percentage"])
            if pct != self.state.hfp_battery:
                self.state.hfp_battery = pct
                self._emit_state()
        elif self.classic_path is None and DEVICE_IFACE in ifaces:
            dev = ifaces[DEVICE_IFACE]
            name = str(dev.get("Name", "") or dev.get("Alias", ""))
            if bool(dev.get("Paired", False)) and "melobuds anc" in name.lower():
                self.refresh_all()
                return

        if not self._scanning:
            return
        dev = ifaces.get(DEVICE_IFACE)
        if dev:
            self._check_advert(added_path, dev, live_scan=True)

    def _on_props_changed(self, conn, sender, obj_path, iface, signal_name, params) -> None:
        if self._closing:
            return
        if (
            not self._scanning
            and obj_path != self.classic_path
            and obj_path != self.ble_path
            and obj_path not in self._char_paths
        ):
            return
        prop_iface, changed, _invalidated = params.unpack()

        if prop_iface == GATT_CHAR_IFACE and "Value" in changed:
            if obj_path in self._char_paths:
                self._handle_char_value(obj_path, bytes(changed["Value"]))
            return

        if prop_iface == BATTERY_IFACE and obj_path == self.classic_path and "Percentage" in changed:
            pct = int(changed["Percentage"])
            if pct != self.state.hfp_battery:
                self.state.hfp_battery = pct
                self._emit_state()
            return

        if prop_iface != DEVICE_IFACE:
            return

        if self._scanning:
            cached_mac = self._cached_ble_mac()
            cached_path = mac_to_dev_path(cached_mac, adapter_path=self.adapter_path) if cached_mac else None
            if "ManufacturerData" in changed or ("RSSI" in changed and cached_path == obj_path):
                try:
                    all_props = self.bus.call_sync(
                        BLUEZ_SERVICE,
                        obj_path,
                        PROPS_IFACE,
                        "GetAll",
                        GLib.Variant("(s)", (DEVICE_IFACE,)),
                        GLib.VariantType("(a{sv})"),
                        Gio.DBusCallFlags.NONE,
                        2000,
                        None,
                    ).unpack()[0]
                    if self._check_advert(obj_path, all_props, live_scan=True):
                        return
                except GLib.Error:
                    pass

        if obj_path == self.classic_path and "Connected" in changed:
            now_conn = bool(changed["Connected"])
            was_conn = self.state.classic_connected
            self.state.classic_connected = now_conn
            if not now_conn:
                self.state.hfp_battery = None
                self.state.battery = BatteryState()
                self.state.anc = None
                self.state.game_mode = None
                if not self._waking_ble:
                    self._cancel_timer("_attach_timer_id")
                    self._cancel_timer("_retry_timer_id")
                    self._cancel_timer("_ble_connect_timer_id")
                    self._stop_discovery()
                    if self.state.ble_connected or self.state.ble_busy or self._setting_up_gatt:
                        self._teardown_ble(disconnect_ble=False)
                self._emit_state()
            else:
                pct = self._read_classic_hfp_battery()
                if pct is not None:
                    self.state.hfp_battery = pct
                if (
                    not was_conn
                    and not self.state.ble_connected
                    and not self.state.ble_busy
                    and not self._waking_ble
                ):
                    self._auto_retry_count = 0
                    self._emit_state()
                    self._cancel_timer("_attach_timer_id")
                    self._attach_timer_id = GLib.timeout_add(1500, self._delayed_attach)
                else:
                    self._emit_state()

        if obj_path == self.ble_path:
            if changed.get("ServicesResolved") is True and not self.state.ble_connected and not self._setting_up_gatt:
                self._setup_gatt()
            elif changed.get("Connected") is False:
                if self._ble_connecting:
                    return
                if self.state.ble_connected or self.state.ble_busy or self._setting_up_gatt:
                    self._teardown_ble(disconnect_ble=False)
                    self.state.ble_note = "BLE disconnected"
                    self._emit_state()
                    if self.state.classic_connected and not self._waking_ble:
                        self._maybe_schedule_retry()

    def _delayed_attach(self) -> bool:
        self._attach_timer_id = None
        if self.state.classic_connected and not self.state.ble_connected:
            self._begin_ble_attach()
        elif not self.state.classic_connected and self.state.ble_busy and not self._waking_ble:
            self.state.ble_busy = False
            self._emit_state()
        return False


class QcyTrayApp:
    """Coordinates Session D-Bus tray exports and System D-Bus BlueZ controller."""

    def __init__(self, replace: bool = False) -> None:
        self.replace = replace
        self.loop = GLib.MainLoop()
        self.menu_exporter: MenuExporter | None = None
        self.sni_exporter: StatusNotifierExporter | None = None
        self.controller: BluezTrayController | None = None
        self._own_id: int = 0
        self._stopped = False

    def run(self) -> int:
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self._on_signal)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._on_signal)

        flags = Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT
        if self.replace:
            flags |= Gio.BusNameOwnerFlags.REPLACE

        self._own_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            APP_BUS_NAME,
            flags,
            None,
            self._on_name_acquired,
            self._on_name_lost,
        )
        self.loop.run()
        self.shutdown()
        return 0

    def _on_signal(self) -> bool:
        self.quit()
        return False

    def _on_name_acquired(self, conn: Gio.DBusConnection, name: str) -> None:
        if self.controller is not None:
            return
        initial_lang = load_language()
        initial_state = TrayState(lang=initial_lang)
        handlers = {
            "set_anc": self._handle_set_anc,
            "toggle_game": self._handle_toggle_game,
            "reconnect": self._handle_reconnect,
            "wake_ble": self._handle_wake_ble,
            "set_lang": self._handle_set_lang,
            "open_url": self._handle_open_url,
            "quit": self.quit,
        }
        self.menu_exporter = MenuExporter(handlers, initial_state=initial_state)
        self.sni_exporter = StatusNotifierExporter(initial_state)
        self.menu_exporter.register(conn)
        self.sni_exporter.register(conn)

        self.controller = BluezTrayController(self._on_state_changed, initial_lang=initial_lang)
        self.controller.start()

    def _on_name_lost(self, conn: Gio.DBusConnection | None, name: str) -> None:
        if not self._stopped:
            print(f"{APP_BUS_NAME} already running or D-Bus name lost; exiting.", file=sys.stderr)
            self.quit()

    def _on_state_changed(self, state: TrayState) -> None:
        if self.menu_exporter is not None:
            self.menu_exporter.update_state(state)
        if self.sni_exporter is not None:
            self.sni_exporter.update_state(state)

    def _handle_set_anc(self, mode: str, level: int | None) -> None:
        if self.controller is not None:
            self.controller.set_anc(mode, level)

    def _handle_toggle_game(self) -> None:
        if self.controller is not None:
            self.controller.toggle_game_mode()

    def _handle_reconnect(self) -> None:
        if self.controller is not None:
            if self.controller.state.ble_connected:
                self.controller._read_char_async(CHAR_BATTERY, self.controller._on_battery_read)
                self.controller.enqueue_write(encode_request(CMD_ANC_LEGACY))
                self.controller.enqueue_write(encode_request(CMD_GAME_MODE))
            else:
                self.controller.attach_ble()

    def _handle_wake_ble(self) -> None:
        if self.controller is not None:
            self.controller.wake_ble_via_reconnect()

    def _handle_set_lang(self, lang: str) -> None:
        if self.controller is not None:
            self.controller.set_language(lang)

    def _handle_open_url(self, url: str) -> None:
        open_external_url(url)

    def quit(self) -> None:
        if self.loop.is_running():
            self.loop.quit()

    def shutdown(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        if self.controller is not None:
            self.controller.stop()
            self.controller = None
        if self.sni_exporter is not None:
            self.sni_exporter.unregister()
            self.sni_exporter = None
        if self.menu_exporter is not None:
            self.menu_exporter.unregister()
            self.menu_exporter = None
        if self._own_id:
            Gio.bus_unown_name(self._own_id)
            self._own_id = 0


def _desktop_quote(value: str) -> str:
    if not value or any(ch.isspace() or ch in "\"'`\\$><~|&;()*?#" for ch in value):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


def install_autostart(autostart_dir: Path | None = None) -> Path:
    repo_root = Path(__file__).resolve().parent.parent
    target_dir = autostart_dir or (
        Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "autostart"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / "qcy-tray.desktop"
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=QCY Melobuds Tray\n"
        "Comment=Battery, ANC, and Game Mode tray indicator for QCY Melobuds ANC\n"
        f"Path={repo_root}\n"
        f"Exec=env PYTHONPATH={_desktop_quote(str(repo_root))} {_desktop_quote(sys.executable)} -m melobuds.tray --replace\n"
        "Icon=audio-headphones-symbolic\n"
        "Terminal=false\n"
        "Categories=AudioVideo;Utility;\n"
        "X-GNOME-Autostart-enabled=true\n"
        "X-GNOME-Autostart-Delay=5\n"
    )
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, dest)
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="melobuds.tray", description="QCY Melobuds ANC system tray")
    parser.add_argument("--replace", action="store_true", help="Replace an already-running tray instance")
    parser.add_argument(
        "--install-autostart",
        action="store_true",
        help="Install ~/.config/autostart/qcy-tray.desktop for this checkout and exit",
    )
    args = parser.parse_args(argv)
    if args.install_autostart:
        dest = install_autostart()
        print(f"Installed autostart entry: {dest}")
        return 0
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return QcyTrayApp(replace=args.replace).run()


if __name__ == "__main__":
    raise SystemExit(main())
