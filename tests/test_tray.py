"""Unit tests for qcy_tray formatting and DBusMenu export logic."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gi.repository import GLib

from melobuds.i18n import load_language, normalize_language, save_language
from melobuds.proto import AncState, BatteryState
from melobuds.tray import (
    ADAPTER_IFACE,
    BATTERY_IFACE,
    DBUSMENU_IFACE,
    DEVICE_IFACE,
    ID_ABOUT,
    ID_BATTERY,
    ID_BLE_STATUS,
    ID_REPORT_BUG,
    ID_WAKE_BLE,
    ISSUES_URL,
    MENU_PATH,
    PROPS_IFACE,
    REPO_URL,
    SNI_IFACE,
    SNI_PATH,
    SNI_XML,
    BluezTrayController,
    MenuExporter,
    StatusNotifierExporter,
    TrayState,
    build_menu_tree,
    format_tooltip,
    format_tray_label,
    install_autostart,
)


class TestQcyTray(unittest.TestCase):
    def test_format_tray_label(self) -> None:
        self.assertEqual(format_tray_label(TrayState()), "")

        st_hfp = TrayState(classic_connected=True, hfp_battery=90)
        self.assertEqual(format_tray_label(st_hfp), "90%")

        st_ble = TrayState(
            classic_connected=True,
            ble_connected=True,
            battery=BatteryState(left=93, right=88),
            anc=AncState(mode="anc", scene="noisy", level=3),
            game_mode=False,
        )
        self.assertEqual(format_tray_label(st_ble), "88% · ANC")

        st_game = TrayState(
            classic_connected=True,
            ble_connected=True,
            battery=BatteryState(left=70, right=75),
            anc=AncState(mode="transparency", level=4),
            game_mode=True,
        )
        self.assertEqual(format_tray_label(st_game), "70% · Trans · G")

        st_off = TrayState(
            classic_connected=True,
            ble_connected=True,
            battery=BatteryState(left=50),
            anc=AncState(mode="off"),
            game_mode=True,
        )
        self.assertEqual(format_tray_label(st_off), "50% · Normal · G")

    def test_format_tooltip(self) -> None:
        title, body = format_tooltip(TrayState())
        self.assertEqual(title, "QCY Melobuds ANC")
        self.assertEqual(body, "Disconnected")

        st = TrayState(
            classic_connected=True,
            classic_name="QCY Melobuds ANC",
            ble_connected=True,
            firmware="3.0.1",
            battery=BatteryState(left=93, left_charging=True, right=92),
            anc=AncState(mode="anc", scene="noisy", level=3),
            game_mode=True,
        )
        title, body = format_tooltip(st)
        self.assertEqual(title, "QCY Melobuds ANC")
        self.assertIn("L 93%⚡ · R 92%", body)
        self.assertIn("ANC: ANC (Noisy 3)", body)
        self.assertIn("Game Mode: On", body)
        self.assertIn("FW: 3.0.1", body)

    def test_menu_tree_layout_and_events(self) -> None:
        calls: list[tuple] = []
        handlers = {
            "set_anc": lambda mode, lvl: calls.append(("anc", mode, lvl)),
            "toggle_game": lambda: calls.append(("game",)),
            "reconnect": lambda: calls.append(("reconnect",)),
            "quit": lambda: calls.append(("quit",)),
        }
        st = TrayState(
            classic_connected=True,
            ble_connected=True,
            battery=BatteryState(left=93, right=92),
            anc=AncState(mode="anc", scene="noisy", level=3),
            game_mode=True,
        )
        exp = MenuExporter(handlers)
        exp.update_state(st)

        rev, layout_var = exp.get_layout(0, -1, [])
        self.assertGreaterEqual(rev, 2)
        node_id, props, children = layout_var.unpack()
        self.assertEqual(node_id, 0)
        self.assertIn("children-display", props)
        self.assertGreater(len(children), 8)

        # Verify GetGroupProperties works and find items by label to click
        labels = {}
        def walk(node):
            lbl = node.props.get("label")
            if lbl is not None:
                labels[lbl.unpack()] = node.id
            for ch in node.children:
                walk(ch)

        root = build_menu_tree(st, handlers)
        walk(root)

        group = exp.get_group_properties([labels["Game Mode"]], ["label", "toggle-state"])
        self.assertEqual(len(group), 1)
        self.assertEqual(group[0][1]["toggle-state"].unpack(), 1)

        exp.handle_event(labels["Transparency"], "clicked")
        exp.handle_event(labels["Commuting · Level 2"], "clicked")
        exp.handle_event(labels["Game Mode"], "clicked")
        exp.handle_event(labels["Refresh BLE"], "clicked")
        exp.handle_event(labels["Quit"], "clicked")
        exp.handle_event(labels["Quit"], "hovered")  # ignored

        self.assertEqual(
            calls,
            [
                ("anc", "transparency", None),
                ("anc", "commuting", 2),
                ("game",),
                ("reconnect",),
                ("quit",),
            ],
        )

    def test_menu_ble_asleep_shows_wake_action(self) -> None:
        calls: list[str] = []
        handlers = {
            "set_anc": lambda mode, lvl: None,
            "toggle_game": lambda: None,
            "reconnect": lambda: None,
            "wake_ble": lambda: calls.append("wake_ble"),
            "quit": lambda: None,
        }
        st = TrayState(classic_connected=True, hfp_battery=90, ble_connected=False)
        exp = MenuExporter(handlers)
        exp.update_state(st)

        labels = {}
        def walk(node):
            lbl = node.props.get("label")
            if lbl is not None:
                labels[lbl.unpack()] = node.id
            for ch in node.children:
                walk(ch)

        walk(build_menu_tree(st, handlers))
        self.assertIn("BLE asleep — click Wake BLE or cycle case", labels)
        self.assertIn("Wake BLE (brief audio pause)", labels)

        exp.handle_event(labels["Wake BLE (brief audio pause)"], "clicked")
        self.assertEqual(calls, ["wake_ble"])

    def test_sni_emits_properties_changed(self) -> None:
        emitted: list[tuple] = []

        class FakeConn:
            def emit_signal(self, dest, path, iface, name, params):
                emitted.append((dest, path, iface, name, params.unpack() if params else None))

        sni = StatusNotifierExporter(TrayState())
        sni._conn = FakeConn()  # type: ignore[assignment]
        sni.update_state(
            TrayState(
                classic_connected=True,
                ble_connected=True,
                battery=BatteryState(left=93, right=92),
                anc=AncState(mode="anc", scene="noisy", level=3),
                game_mode=True,
            )
        )

        prop_signals = [e for e in emitted if e[2] == PROPS_IFACE and e[3] == "PropertiesChanged"]
        self.assertEqual(len(prop_signals), 1)
        _dest, path, _iface, _name, args = prop_signals[0]
        self.assertEqual(path, SNI_PATH)
        iface_name, changed, invalidated = args
        self.assertEqual(iface_name, SNI_IFACE)
        self.assertEqual(changed["XAyatanaLabel"], "92% · ANC · G")
        self.assertEqual(invalidated, [])

    def test_menu_ids_stable_across_ble_transitions(self) -> None:
        handlers = {
            "set_anc": lambda mode, lvl: None,
            "toggle_game": lambda: None,
            "reconnect": lambda: None,
            "wake_ble": lambda: None,
            "quit": lambda: None,
        }

        def collect_ids(state: TrayState) -> tuple[dict[str, int], dict[int, str], dict[int, bool]]:
            by_label: dict[str, int] = {}
            kinds: dict[int, str] = {}
            vis: dict[int, bool] = {}

            def walk(node):
                if "type" in node.props and node.props["type"].unpack() == "separator":
                    kinds[node.id] = "separator"
                else:
                    kinds[node.id] = "item"
                vis[node.id] = node.props["visible"].unpack() if "visible" in node.props else True
                if "label" in node.props:
                    by_label[node.props["label"].unpack()] = node.id
                for ch in node.children:
                    walk(ch)

            walk(build_menu_tree(state, handlers))
            return by_label, kinds, vis

        l_busy, k_busy, v_busy = collect_ids(TrayState(classic_connected=True, ble_busy=True))
        l_sleep, k_sleep, v_sleep = collect_ids(TrayState(classic_connected=True, ble_connected=False))
        l_ready, k_ready, v_ready = collect_ids(
            TrayState(
                classic_connected=True,
                ble_connected=True,
                battery=BatteryState(left=88, right=77),
                anc=AncState(mode="anc", scene="noisy", level=3),
            )
        )

        for label in ("ANC", "Transparency", "Off (Normal)", "ANC Scene & Level", "Game Mode", "Quit"):
            self.assertEqual(l_busy[label], l_sleep[label])
            self.assertEqual(l_busy[label], l_ready[label])

        # Tree structure never mutates across BLE state transitions; optional rows toggle `visible`.
        self.assertEqual(k_busy, k_sleep)
        self.assertEqual(k_sleep, k_ready)
        self.assertTrue(v_busy[ID_BLE_STATUS])
        self.assertFalse(v_busy[ID_WAKE_BLE])
        self.assertTrue(v_sleep[ID_BLE_STATUS])
        self.assertTrue(v_sleep[ID_WAKE_BLE])
        self.assertFalse(v_ready[ID_BLE_STATUS])
        self.assertFalse(v_ready[ID_WAKE_BLE])

    def test_menu_emits_items_properties_updated_without_layout_updated(self) -> None:
        emitted: list[tuple] = []

        class FakeConn:
            def emit_signal(self, dest, path, iface, name, params):
                emitted.append((path, iface, name, params.unpack() if params else None))

        handlers = {
            "set_anc": lambda mode, lvl: None,
            "toggle_game": lambda: None,
            "reconnect": lambda: None,
            "wake_ble": lambda: None,
            "quit": lambda: None,
        }
        exp = MenuExporter(handlers)
        exp.get_layout(0, -1, [])
        self.assertFalse(exp._dirty)
        exp._conn = FakeConn()  # type: ignore[assignment]

        exp.update_state(TrayState(classic_connected=True, hfp_battery=80))
        self.assertFalse(exp._dirty)

        layout_sigs = [e for e in emitted if e[1] == DBUSMENU_IFACE and e[2] == "LayoutUpdated"]
        prop_sigs = [e for e in emitted if e[1] == DBUSMENU_IFACE and e[2] == "ItemsPropertiesUpdated"]
        self.assertEqual(layout_sigs, [])
        self.assertEqual(len(prop_sigs), 1)
        path, _iface, _name, (updated, removed) = prop_sigs[0]
        self.assertEqual(path, MENU_PATH)
        self.assertEqual(removed, [])

        by_id = dict(updated)
        self.assertEqual(by_id[ID_BATTERY]["label"], "Battery: 80% (HFP)")
        self.assertTrue(by_id[ID_BLE_STATUS]["visible"])
        self.assertTrue(by_id[ID_WAKE_BLE]["visible"])

    def test_sni_omits_activate_for_instant_left_click_menu(self) -> None:
        self.assertNotIn('<method name="Activate">', SNI_XML)

    def test_wake_reconnect_delayed_attach_runs_ble_attach(self) -> None:
        ctrl = object.__new__(BluezTrayController)
        ctrl._closing = False
        ctrl._waking_ble = True
        ctrl._attach_timer_id = None
        ctrl.state = TrayState(classic_connected=True, ble_connected=False, ble_busy=True)
        called: list[str] = []
        ctrl._begin_ble_attach = lambda: called.append("attach")  # type: ignore[method-assign]
        ctrl._emit_state = lambda: called.append("emit")  # type: ignore[method-assign]

        class FakeConn:
            def call_finish(self, res):
                return None

        ctrl._on_wake_connect_done(FakeConn(), object())  # type: ignore[arg-type]
        self.assertFalse(ctrl._waking_ble)
        self.assertIsNotNone(ctrl._attach_timer_id)
        GLib.source_remove(ctrl._attach_timer_id)
        ctrl._attach_timer_id = None

        ret = ctrl._delayed_attach()
        self.assertFalse(ret)
        self.assertEqual(called, ["attach"])

    def test_interfaces_added_updates_hfp_battery_when_not_scanning(self) -> None:
        ctrl = object.__new__(BluezTrayController)
        ctrl._closing = False
        ctrl._scanning = False
        ctrl.classic_path = "/org/bluez/hci0/dev_AA_BB_CC_11_22_33"
        ctrl.state = TrayState(classic_connected=True)
        emitted: list[int | None] = []
        ctrl._emit_state = lambda: emitted.append(ctrl.state.hfp_battery)  # type: ignore[method-assign]

        params = GLib.Variant(
            "(oa{sa{sv}})",
            (
                "/org/bluez/hci0/dev_AA_BB_CC_11_22_33",
                {BATTERY_IFACE: {"Percentage": GLib.Variant("y", 80)}},
            ),
        )
        ctrl._on_interfaces_added(None, "", "/", "", "InterfacesAdded", params)
        self.assertEqual(ctrl.state.hfp_battery, 80)
        self.assertEqual(emitted, [80])

    def test_exporters_skip_duplicate_updates(self) -> None:
        emitted: list[str] = []

        class FakeConn:
            def emit_signal(self, dest, path, iface, name, params):
                emitted.append(name)

        st = TrayState(
            classic_connected=True,
            ble_connected=True,
            battery=BatteryState(left=90, right=90),
            anc=AncState(mode="off"),
            game_mode=False,
        )
        sni = StatusNotifierExporter(TrayState())
        sni._conn = FakeConn()  # type: ignore[assignment]
        sni.update_state(st)
        first_sni = len(emitted)
        self.assertGreater(first_sni, 0)
        sni.update_state(st)
        self.assertEqual(len(emitted), first_sni)

        emitted.clear()
        handlers = {k: (lambda *a: None) for k in ("set_anc", "toggle_game", "reconnect", "wake_ble", "quit")}
        exp = MenuExporter(handlers)
        exp._conn = FakeConn()  # type: ignore[assignment]
        exp.update_state(st)
        rev_after_first = exp.revision
        first_menu = len(emitted)
        self.assertGreater(first_menu, 0)
        exp.update_state(st)
        self.assertEqual(exp.revision, rev_after_first)
        self.assertEqual(len(emitted), first_menu)

    def test_props_changed_skips_unrelated_path_before_unpack(self) -> None:
        ctrl = object.__new__(BluezTrayController)
        ctrl._closing = False
        ctrl._scanning = False
        ctrl.classic_path = "/org/bluez/hci0/dev_AA_BB_CC_11_22_33"
        ctrl.ble_path = "/org/bluez/hci0/dev_AA_BB_CC_11_22_34"
        ctrl._char_paths = set()

        class ExplodingParams:
            def unpack(self):
                raise AssertionError("unpack() should not be called for unrelated BlueZ paths")

        ctrl._on_props_changed(None, "", "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF", "", "PropertiesChanged", ExplodingParams())

    def test_qcy_tray_does_not_import_dbus_python(self) -> None:
        repo_root = str(Path(__file__).resolve().parent.parent)
        proc = subprocess.run(
            [sys.executable, "-c", "import melobuds.tray, sys; assert 'dbus' not in sys.modules"],
            cwd=repo_root,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_install_autostart_writes_generic_desktop_entry(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp:
            dest = install_autostart(Path(tmp))
            self.assertEqual(dest, Path(tmp) / "qcy-tray.desktop")
            text = dest.read_text(encoding="utf-8")
            self.assertIn(f"Path={repo_root}\n", text)
            self.assertIn(f"PYTHONPATH={repo_root}", text)
            self.assertIn(f"{sys.executable} -m melobuds.tray --replace", text)

    def test_update_classic_derives_adapter_path(self) -> None:
        ctrl = object.__new__(BluezTrayController)
        ctrl.state = TrayState()
        ctrl.classic_path = None
        objs = {
            "/org/bluez/hci1": {ADAPTER_IFACE: {"Powered": True}},
            "/org/bluez/hci1/dev_AA_BB_CC_11_22_33": {
                DEVICE_IFACE: {
                    "Address": "AA:BB:CC:11:22:33",
                    "Name": "QCY Melobuds ANC",
                    "Paired": True,
                    "Connected": True,
                }
            },
        }
        ctrl._update_classic_from_objects(objs)
        self.assertEqual(ctrl.adapter_path, "/org/bluez/hci1")
        self.assertEqual(ctrl.classic_path, "/org/bluez/hci1/dev_AA_BB_CC_11_22_33")

    def test_i18n_persistence_and_detection(self) -> None:
        self.assertEqual(normalize_language("pt_BR.UTF-8"), "pt-BR")
        self.assertEqual(normalize_language("en_US.UTF-8"), "en")
        self.assertIsNone(normalize_language("fr_FR"))

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "qcy-ctl" / "config.json"
            self.assertEqual(save_language("pt_BR", cfg), "pt-BR")
            self.assertEqual(load_language(cfg), "pt-BR")
            with self.assertRaises(ValueError):
                save_language("de", cfg)

    def test_pt_br_tooltip_and_menu_labels(self) -> None:
        st = TrayState(
            classic_connected=True,
            classic_name="QCY Melobuds ANC",
            ble_connected=True,
            firmware="3.0.1",
            battery=BatteryState(left=93, left_charging=True, right=92),
            anc=AncState(mode="anc", scene="noisy", level=3),
            game_mode=True,
            lang="pt-BR",
        )
        title, body = format_tooltip(st)
        self.assertEqual(title, "QCY Melobuds ANC")
        self.assertIn("Bateria: E 93%⚡ · D 92%", body)
        self.assertIn("ANC: ANC (Ruidoso 3)", body)
        self.assertIn("Modo Jogo: Ativado", body)

        handlers = {k: (lambda *a: None) for k in ("set_anc", "toggle_game", "reconnect", "wake_ble", "quit")}
        labels: set[str] = set()

        def walk(node):
            lbl = node.props.get("label")
            if lbl is not None:
                labels.add(lbl.unpack())
            for ch in node.children:
                walk(ch)

        walk(build_menu_tree(st, handlers))
        for expected in ("Transparência", "Modo e Nível de ANC", "Modo Jogo", "Idioma", "Sobre", "Reportar um Bug", "Sair"):
            self.assertIn(expected, labels)

    def test_language_switch_emits_items_properties_updated_without_layout_updated(self) -> None:
        emitted: list[tuple] = []

        class FakeConn:
            def emit_signal(self, dest, path, iface, name, params):
                emitted.append((path, iface, name, params.unpack() if params else None))

        handlers = {k: (lambda *a: None) for k in ("set_anc", "toggle_game", "reconnect", "wake_ble", "quit")}
        exp = MenuExporter(handlers)
        exp.get_layout(0, -1, [])
        exp._conn = FakeConn()  # type: ignore[assignment]

        exp.update_state(TrayState(lang="pt-BR"))
        layout_sigs = [e for e in emitted if e[1] == DBUSMENU_IFACE and e[2] == "LayoutUpdated"]
        prop_sigs = [e for e in emitted if e[1] == DBUSMENU_IFACE and e[2] == "ItemsPropertiesUpdated"]
        self.assertEqual(layout_sigs, [])
        self.assertEqual(len(prop_sigs), 1)
        by_id = dict(prop_sigs[0][3][0])
        self.assertEqual(by_id[ID_ABOUT]["label"], "Sobre")
        self.assertEqual(by_id[ID_REPORT_BUG]["label"], "Reportar um Bug")

    def test_about_and_report_bug_open_expected_urls(self) -> None:
        calls: list[tuple[str, str]] = []
        handlers = {
            "set_anc": lambda mode, lvl: None,
            "toggle_game": lambda: None,
            "reconnect": lambda: None,
            "wake_ble": lambda: None,
            "set_lang": lambda code: calls.append(("lang", code)),
            "open_url": lambda url: calls.append(("url", url)),
            "quit": lambda: None,
        }
        exp = MenuExporter(handlers)
        exp.handle_event(ID_ABOUT, "clicked")
        exp.handle_event(ID_REPORT_BUG, "clicked")
        exp.handle_event(201, "clicked")
        self.assertEqual(
            calls,
            [
                ("url", REPO_URL),
                ("url", ISSUES_URL),
                ("lang", "pt-BR"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
