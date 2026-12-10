"""Unit tests for qcy_tray formatting and DBusMenu export logic."""

import unittest

from qcy_proto import AncState, BatteryState
from qcy_tray import (
    MenuExporter,
    TrayState,
    build_menu_tree,
    format_tooltip,
    format_tray_label,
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


if __name__ == "__main__":
    unittest.main()
