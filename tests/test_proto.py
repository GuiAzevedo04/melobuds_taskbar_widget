"""Unit tests for qcy_proto HT05 codec and advertisement parser."""

import unittest

from melobuds.proto import (
    CMD_ANC_LEGACY,
    CMD_BATTERY,
    CMD_GAME_MODE,
    CMD_REQUEST,
    adapter_path_from_device,
    decode_anc_legacy,
    decode_anc_setting,
    decode_battery_byte,
    decode_frame,
    decode_game_mode,
    decode_version,
    encode_anc,
    encode_frame,
    encode_game_mode,
    encode_request,
    parse_advert,
    parse_battery_payload,
)


class TestQcyProto(unittest.TestCase):
    def test_decode_battery(self) -> None:
        self.assertEqual(decode_battery_byte(0x5A), (90, False))
        self.assertEqual(decode_battery_byte(0x80 | 65), (65, True))
        self.assertEqual(decode_battery_byte(0x00), (None, False))
        self.assertEqual(decode_battery_byte(0xFF), (None, False))

        bat = parse_battery_payload(bytes([0x50, 0xD2, 0x64]))
        self.assertEqual(bat.left, 80)
        self.assertFalse(bat.left_charging)
        self.assertEqual(bat.right, 82)
        self.assertTrue(bat.right_charging)
        self.assertEqual(bat.case, 100)
        self.assertFalse(bat.case_charging)

    def test_parse_advert_real_capture(self) -> None:
        raw = bytes.fromhex("4177eba02a5000000524a8ac84600524a873000000000000")
        adv = parse_advert(raw)
        self.assertIsNotNone(adv)
        assert adv is not None
        self.assertEqual(adv.vendor_id, 0x4177)
        self.assertEqual(adv.control_mac, "84:AC:60:A8:24:05")
        self.assertIsNone(adv.other_mac)
        self.assertEqual(adv.battery.left, 80)
        self.assertIsNone(adv.battery.right)
        self.assertTrue(adv.has_battery)
        self.assertTrue(adv.matches_mac("84:ac:60:a8:24:05"))

    def test_parse_advert_synthetic_ht05(self) -> None:
        # vendorId 19777 = 0x4D41, control MAC AA:BB:CC:11:22:33 -> [12]=AA [11]=BB [13]=CC [16]=11 [15]=22 [14]=33
        buf = bytearray(24)
        buf[0], buf[1] = 0x4D, 0x41
        buf[5], buf[6], buf[7] = 0x5A, 0x55, 0xE4  # L=90, R=85, Case=100 charging
        buf[11], buf[12], buf[13] = 0xBB, 0xAA, 0xCC
        buf[14], buf[15], buf[16] = 0x33, 0x22, 0x11
        adv = parse_advert(bytes(buf))
        self.assertIsNotNone(adv)
        assert adv is not None
        self.assertEqual(adv.vendor_id, 19777)
        self.assertEqual(adv.control_mac, "AA:BB:CC:11:22:33")
        self.assertTrue(adv.matches_mac("AA:BB:CC:11:22:33"))
        self.assertEqual(adv.battery.left, 90)
        self.assertEqual(adv.battery.right, 85)
        self.assertEqual(adv.battery.case, 100)
        self.assertTrue(adv.battery.case_charging)

    def test_frame_roundtrip_and_requests(self) -> None:
        pkt = encode_frame([(CMD_REQUEST, bytes([CMD_BATTERY]))])
        self.assertEqual(pkt, bytes.fromhex("ff03fe012f"))
        self.assertEqual(encode_request(CMD_BATTERY), pkt)
        self.assertEqual(decode_frame(pkt), [(CMD_REQUEST, b"\x2f")])

        multi = bytes.fromhex("ff0b0901010c01632f035a5564")
        blocks = decode_frame(multi)
        self.assertEqual(
            blocks,
            [
                (CMD_GAME_MODE, b"\x01"),
                (CMD_ANC_LEGACY, b"\x63"),
                (CMD_BATTERY, b"\x5a\x55\x64"),
            ],
        )

    def test_game_mode_codec(self) -> None:
        self.assertEqual(encode_game_mode(True), bytes.fromhex("ff03090101"))
        self.assertEqual(encode_game_mode(False), bytes.fromhex("ff03090102"))
        self.assertTrue(decode_game_mode(b"\x01"))
        self.assertFalse(decode_game_mode(b"\x02"))
        self.assertIsNone(decode_game_mode(b""))

    def test_ht05_anc_codec(self) -> None:
        self.assertEqual(encode_anc("off"), bytes.fromhex("ff030c0102"))
        self.assertEqual(encode_anc("anc"), bytes.fromhex("ff030c0163"))
        self.assertEqual(encode_anc("indoor", 2), bytes.fromhex("ff030c0142"))
        self.assertEqual(encode_anc("commuting", 1), bytes.fromhex("ff030c0151"))
        self.assertEqual(encode_anc("noisy", 3), bytes.fromhex("ff030c0163"))
        self.assertEqual(encode_anc("transparency"), bytes.fromhex("ff030c01a4"))
        self.assertEqual(encode_anc("transparency", 6), bytes.fromhex("ff030c01a6"))

        st = decode_anc_legacy(b"\x52")
        self.assertIsNotNone(st)
        assert st is not None
        self.assertEqual((st.mode, st.scene, st.level), ("anc", "commuting", 2))

        st_tr = decode_anc_legacy(b"\xa4")
        self.assertIsNotNone(st_tr)
        assert st_tr is not None
        self.assertEqual((st_tr.mode, st_tr.level), ("transparency", 4))

        st17 = decode_anc_setting(bytes([0x01, 0x03, 0x02]))
        self.assertIsNotNone(st17)
        assert st17 is not None
        self.assertEqual((st17.mode, st17.scene, st17.level), ("anc", "noisy", 3))

    def test_decode_version(self) -> None:
        self.assertEqual(decode_version(bytes([2, 0, 6, 2, 0, 6])), "2.0.6")
        self.assertEqual(decode_version(bytes([1, 2, 3])), "1.2.3")
        self.assertEqual(decode_version(b"1.0.5\x00"), "1.0.5")

    def test_adapter_path_from_device(self) -> None:
        self.assertEqual(adapter_path_from_device("/org/bluez/hci1/dev_AA_BB_CC_11_22_33"), "/org/bluez/hci1")
        self.assertEqual(adapter_path_from_device(None), "/org/bluez/hci0")


if __name__ == "__main__":
    unittest.main()
