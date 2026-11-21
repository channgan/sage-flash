#!/usr/bin/env python3
"""Contract tests for SAGE configuration separation and safe serialization."""

import base64
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
import zlib


SPEC = importlib.util.spec_from_file_location("sage_params", Path(__file__).resolve().parents[1] / "sage_params.py")
sage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sage)


XML = b"""<parameters><group name="Test">
<parameter name="SYS_AUTOSTART" type="INT32" default="0"><min>0</min></parameter>
<parameter name="BAT1_V_DIV" type="FLOAT" default="10"><min>0</min></parameter>
<parameter name="MC_ROLL_P" type="FLOAT" default="6.5"><min>0</min><max>10</max></parameter>
<parameter name="SENS_TEMP_ID" type="INT32" default="0"/>
<parameter name="SER_TEL1_BAUD" type="INT32" default="57600"><values><value code="57600"/><value code="115200"/></values></parameter>
<parameter name="RC_INPUT_PROTO" type="INT32" default="-1"><values><value code="-1"/><value code="2"/><value code="6"/></values></parameter>
<parameter name="SDLOG_PROFILE" type="INT32" default="0"><bitmask><bit index="0"/><bit index="3"/></bitmask></parameter>
<parameter name="NAV_RCL_ACT" type="INT32" default="2"><min>1</min><values><value code="1"/><value code="2"/></values></parameter>
<parameter name="PWM_MAIN_TIM0" type="INT32" default="400"><values><value code="400"/><value code="-4"/></values></parameter>
<parameter name="RO_YAW_P" type="FLOAT" default="1"><min>0</min></parameter>
</group></parameters>"""


def manifest():
    return {
        "schema_version": 1, "board_target": "apt_sage_default", "airframe_id": 23001,
        "airframe_name": "CY SAGE Quad X", "airframe_description": "SAGE product configuration.",
        "common": {"SYS_AUTOSTART": 23001, "BAT1_V_DIV": 11.2, "MC_ROLL_P": 6.5},
        "hardware_profiles": {"current": {"SENS_TEMP_ID": 6946850}},
        "ros_profiles": {"current": {"SER_TEL1_BAUD": 115200}},
        "receiver": {"RC_INPUT_PROTO": 2}, "default_hardware": "current", "default_ros": "current",
        "board_defaults": ["BAT1_V_DIV"], "airframe_defaults": ["MC_ROLL_P"],
        "validation_exceptions": {}, "scope_exclusions": [],
    }


def scope_rule():
    return {"id": "uncompiled_rover", "reason": "The selected build does not include a rover controller.",
            "sources": ["build/apt_sage_default/boardconfig"], "parameters": ["RO_YAW_P"], "requires": {}}


class SageConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.xml = self.root / "parameters.xml"
        self.xml.write_bytes(XML)
        self.meta = sage.load_metadata(self.xml)
        self.config = manifest()

    def add(self, name, value=0, layer="common", kind="INT32"):
        self.config[layer][name] = value
        self.meta[name] = {"type": kind, "min": None, "max": None, "values": [], "bits": []}

    def test_valid_schema_and_selected_profiles(self):
        report = sage.validate(self.config, self.meta)
        self.assertEqual((report["airframe_id"], report["count"]), (23001, 6))
        self.config["ros_profiles"]["alternate"] = {"SER_TEL1_BAUD": 57600}
        sage.validate(self.config, self.meta)
        self.assertEqual(sage.profile(self.config, ros="alternate")["SER_TEL1_BAUD"], 57600)
        with self.assertRaises(sage.ConfigError):
            sage.profile(self.config, hardware="missing")

    def test_scope_policy_required_and_empty_policy_is_explicit(self):
        report = sage.validate(self.config, self.meta)
        self.assertEqual((report["scope_exclusions"], report["scope_excluded_parameters"]), (0, 0))
        del self.config["scope_exclusions"]
        with self.assertRaisesRegex(sage.ConfigError, "missing required fields"):
            sage.validate(self.config, self.meta)

    def test_metadata_presence_cannot_bypass_scope_in_any_layer(self):
        self.assertIn("RO_YAW_P", self.meta)
        for layer in ("common", "hardware", "ros", "receiver"):
            with self.subTest(layer=layer):
                data = manifest()
                data["scope_exclusions"] = [scope_rule()]
                values = data[f"{layer}_profiles"]["current"] if layer in ("hardware", "ros") else data[layer]
                values["RO_YAW_P"] = 1
                with self.assertRaisesRegex(sage.ConfigError, "RO_YAW_P is outside maintained scope"):
                    sage.validate(data, self.meta)
                output = self.root / layer
                with self.assertRaisesRegex(sage.ConfigError, "outside maintained scope"):
                    sage.generate(data, self.meta, output)
                self.assertFalse(output.exists())

    def test_scope_requires_review_when_protocol_changes_or_is_missing(self):
        self.config["scope_exclusions"] = [dict(scope_rule(), requires={"PWM_MAIN_TIM0": -4})]
        hardware = self.config["hardware_profiles"]
        hardware["current"]["PWM_MAIN_TIM0"] = -4
        sage.validate(self.config, self.meta)
        hardware["alternate"] = dict(hardware["current"], PWM_MAIN_TIM0=400)
        with self.assertRaisesRegex(sage.ConfigError, "scope requirement.*alternate/current"):
            sage.validate(self.config, self.meta)
        del hardware["alternate"]
        del hardware["current"]["PWM_MAIN_TIM0"]
        with self.assertRaisesRegex(sage.ConfigError, "requires PWM_MAIN_TIM0"):
            sage.validate(self.config, self.meta)

    def test_scope_requirements_cover_ros_variants_and_use_firmware_types(self):
        rule = dict(scope_rule(), requires={"MC_ROLL_P": 0.13, "SER_TEL1_BAUD": 115200})
        self.config["scope_exclusions"] = [rule]
        self.config["common"]["MC_ROLL_P"] = 0.129999995
        sage.validate(self.config, self.meta)
        self.config["ros_profiles"]["alternate"] = {"SER_TEL1_BAUD": 57600}
        with self.assertRaisesRegex(sage.ConfigError, "scope requirement.*current/alternate"):
            sage.validate(self.config, self.meta)

    def test_scope_exclusions_remain_documented_when_absent_from_metadata(self):
        self.config["scope_exclusions"] = [dict(scope_rule(), parameters=["UNBUILT_PARAM"])]
        report = sage.validate(self.config, self.meta)
        self.assertEqual((report["scope_exclusions"], report["scope_excluded_parameters"]), (1, 1))

    def test_scope_records_reject_ambiguous_or_incomplete_rules(self):
        rule = scope_rule()
        invalid = [
            {}, [None], [dict(rule, unexpected="field")],
            [{key: value for key, value in rule.items() if key != "requires"}],
            [dict(rule, id=" ")], [rule, copy.deepcopy(rule)],
            [dict(rule, reason="")], [dict(rule, sources=[])], [dict(rule, sources="file.c")],
            [dict(rule, sources=[" "])], [dict(rule, parameters=[])],
            [dict(rule, parameters=["RO_*"])], [dict(rule, parameters=["RO_YAW_P", "RO_YAW_P"])],
            [rule, dict(rule, id="another_reason")], [dict(rule, requires=[])],
            [dict(rule, requires={"UNKNOWN_PARAM": 1})], [dict(rule, requires={"RO_*": 1})],
            [dict(rule, requires={"PWM_MAIN_TIM0": -4.5})],
            [dict(rule, requires={"PWM_MAIN_TIM0": "-4"})],
            [dict(rule, requires={"PWM_MAIN_TIM0": True})],
            [dict(rule, requires={"MC_ROLL_P": float("nan")})],
        ]
        for rules in invalid:
            with self.subTest(rules=rules):
                self.config["scope_exclusions"] = rules
                with self.assertRaises(sage.ConfigError):
                    sage.validate(self.config, self.meta)

    def test_layers_cannot_shadow_each_other(self):
        for field in ("common", "receiver"):
            with self.subTest(field=field):
                data = manifest()
                data[field]["SENS_TEMP_ID"] = 123
                with self.assertRaisesRegex(sage.ConfigError, "between layers"):
                    sage.validate(data, self.meta)
        self.config["ros_profiles"]["alternate"] = {"SER_TEL1_BAUD": 57600, "SENS_TEMP_ID": 1}
        with self.assertRaises(sage.ConfigError):
            sage.validate(self.config, self.meta)

    def test_profile_variants_must_have_same_keys(self):
        self.config["hardware_profiles"]["new"] = {}
        with self.assertRaisesRegex(sage.ConfigError, "same parameter names"):
            sage.validate(self.config, self.meta)

    def test_defaults_cannot_select_vehicle_or_capture_external_profile(self):
        for name in ("SYS_AUTOSTART", "SENS_TEMP_ID", "RC_INPUT_PROTO"):
            with self.subTest(name=name):
                data = manifest()
                data["airframe_defaults"].append(name)
                with self.assertRaises(sage.ConfigError):
                    sage.validate(data, self.meta)

    def test_board_defaults_are_narrow_and_disjoint(self):
        self.config["board_defaults"].append("MC_ROLL_P")
        with self.assertRaisesRegex(sage.ConfigError, "allowlist"):
            sage.validate(self.config, self.meta)
        self.config = manifest()
        self.config["airframe_defaults"].append("BAT1_V_DIV")
        with self.assertRaisesRegex(sage.ConfigError, "overlap"):
            sage.validate(self.config, self.meta)

    def test_measured_sensor_calibration_and_level_are_rejected(self):
        for name in ("CAL_ACC0_ID", "CAL_ACC0_XOFF", "CAL_ACC0_XSCALE", "CAL_GYRO1_ZOFF",
                     "CAL_MAG0_XODIAG", "CAL_MAG1_YCOMP", "CAL_BARO0_OFF", "SENS_BOARD_Y_OFF",
                     "EKF2_MAGBIAS_X", "SENS_DPRES_OFF", "BAT_V_OFFS_CURR"):
            with self.subTest(name=name):
                self.config = manifest()
                self.add(name)
                with self.assertRaisesRegex(sage.ConfigError, "shared configuration"):
                    sage.validate(self.config, self.meta)

    def test_thermal_coefficients_and_enable_state_are_rejected(self):
        for name in ("TC_A0_ID", "TC_G0_X0_0", "TC_B0_TREF", "TC_A_ENABLE", "TC_G_ENABLE",
                     "TC_B_ENABLE", "TC_M_ENABLE", "SYS_CAL_ACCEL"):
            self.assertIsNotNone(sage.exclusion_reason(name), name)

    def test_hardware_conversion_coefficients_are_not_measured_zero_offsets(self):
        for name in ("SENS_DPRES_ANSC", "BAT1_A_PER_V", "BAT1_V_DIV"):
            self.assertIsNone(sage.exclusion_reason(name), name)
        self.config["hardware_profiles"]["current"]["SENS_DPRES_ANSC"] = 1000
        self.meta["SENS_DPRES_ANSC"] = {"type": "FLOAT", "min": None, "max": None, "values": [], "bits": []}
        sage.validate(self.config, self.meta)
        self.assertIsNotNone(sage.exclusion_reason("SENS_DPRES_OFF"))
        self.assertIsNotNone(sage.exclusion_reason("BAT_V_OFFS_CURR"))

    def test_identity_flight_records_and_reset_state_are_rejected(self):
        for name in ("MAV_SYS_ID", "UXRCE_DDS_KEY", "UAVCAN_NODE_ID", "ADSB_ICAO_ID", "ADSB_CALLSIGN_1", "ADSB_CALLSIGN_2",
                     "COM_FLIGHT_UUID", "LND_FLIGHT_T_HI", "LND_FLIGHT_T_LO", "SYS_AUTOCONFIG",
                     "SYS_PARAM_VER", "SYS_BL_UPDATE", "SYS_FAC_CAL_MODE", "RC_CALIB_VALID", "_HASH_CHECK",
                     *[f"COM_MODE{slot}_HASH" for slot in range(8)]):
            self.assertIsNotNone(sage.exclusion_reason(name), name)

    def test_external_mode_registration_is_not_portable_configuration(self):
        for slot in range(8):
            self.config = manifest()
            self.add(f"COM_MODE{slot}_HASH", 123)
            with self.assertRaisesRegex(sage.ConfigError, "runtime external-mode registration binding"):
                sage.validate(self.config, self.meta)
        for name in ("COM_RC_IN_MODE", "COM_ARM_WO_GPS", "SYS_HAS_MAG", "MAV_0_CONFIG"):
            self.assertIsNone(sage.exclusion_reason(name), name)

    def test_sage_rc_endpoints_and_mount_configuration_are_preserved(self):
        for channel in (1, 18):
            for suffix in ("MIN", "MAX", "TRIM", "REV", "DZ"):
                self.add(f"RC{channel}_{suffix}", 1, layer="receiver", kind="FLOAT")
        for name in ("CAL_ACC0_PRIO", "CAL_ACC0_ROT", "CAL_MAG1_ROT", "CAL_MAG_SIDES"):
            self.add(name)
        sage.validate(self.config, self.meta)
        self.assertIsNone(sage.exclusion_reason("SENS_TEMP_ID"))
        self.assertIsNotNone(sage.exclusion_reason("RC19_MIN"))

    def test_wrong_target_and_airframe_id_rejected(self):
        for field, value in (("board_target", "micoair_h743-v2_default"), ("airframe_id", 22001),
                             ("schema_version", True), ("airframe_name", "name\nparam reset")):
            data = manifest()
            data[field] = value
            with self.assertRaises(sage.ConfigError):
                sage.validate(data, self.meta)
        self.config["common"]["SYS_AUTOSTART"] = 4001
        with self.assertRaisesRegex(sage.ConfigError, "match airframe_id"):
            sage.validate(self.config, self.meta)

    def test_unknown_or_malicious_parameter_names_are_rejected(self):
        for name in ("UNKNOWN_PARAM", "MC_ROLL_P;reset", "$(id)"):
            self.config = manifest()
            self.config["common"][name] = 0
            with self.assertRaises(sage.ConfigError):
                sage.validate(self.config, self.meta)

    def test_invalid_numbers_are_rejected(self):
        for value in (float("nan"), float("inf"), True, "6.5", 1e100):
            self.config["common"]["MC_ROLL_P"] = value
            with self.assertRaises(sage.ConfigError):
                sage.validate(self.config, self.meta)
        for value in (1.5, 2 ** 31, -(2 ** 31) - 1):
            with self.assertRaises(sage.ConfigError):
                sage.normalized(value, "INT32")

    def test_float32_comparison_and_round_trip(self):
        self.assertTrue(sage.equal_value(0.13, 0.129999995, "FLOAT"))
        for value in (0.13, -0.0, 1e-38, 3.4028234663852886e38):
            self.assertEqual(sage.normalized(value, "FLOAT"), sage.normalized(sage.value_text(value, "FLOAT"), "FLOAT"))
        self.meta["MC_ROLL_P"]["max"] = "0.13"
        self.config["common"]["MC_ROLL_P"] = 0.129999995
        sage.validate(self.config, self.meta)

    def test_range_enum_exception_requires_exact_value_and_reason(self):
        self.config["common"]["NAV_RCL_ACT"] = 0
        with self.assertRaises(sage.ConfigError):
            sage.validate(self.config, self.meta)
        self.config["validation_exceptions"]["NAV_RCL_ACT"] = {"value": 0, "reason": "Maintained runtime None option."}
        sage.validate(self.config, self.meta)
        self.config["common"]["NAV_RCL_ACT"] = 3
        with self.assertRaisesRegex(sage.ConfigError, "exact validation exception"):
            sage.validate(self.config, self.meta)

    def test_obsolete_exception_is_an_error(self):
        self.config["validation_exceptions"]["MC_ROLL_P"] = {"value": 6.5, "reason": "No longer needed"}
        with self.assertRaisesRegex(sage.ConfigError, "no longer necessary"):
            sage.validate(self.config, self.meta)

    def test_bitmask_combinations_and_unknown_bits(self):
        self.config["common"]["SDLOG_PROFILE"] = 9
        sage.validate(self.config, self.meta)
        self.config["common"]["SDLOG_PROFILE"] = 2
        with self.assertRaisesRegex(sage.ConfigError, "bits absent"):
            sage.validate(self.config, self.meta)
        self.config["validation_exceptions"]["SDLOG_PROFILE"] = {"value": 2, "reason": "Explicit custom implementation"}
        sage.validate(self.config, self.meta)

    def test_positive_custom_pwm_rates_and_protocol_codes(self):
        self.config["common"]["PWM_MAIN_TIM0"] = 333
        sage.validate(self.config, self.meta)
        self.config["common"]["PWM_MAIN_TIM0"] = -99
        with self.assertRaises(sage.ConfigError):
            sage.validate(self.config, self.meta)

    def test_json_duplicate_keys_rejected(self):
        path = self.root / "duplicate.json"
        path.write_text('{"common": {"MC_ROLL_P": 1, "MC_ROLL_P": 2}}')
        with self.assertRaisesRegex(sage.ConfigError, "duplicate JSON key"):
            sage.read_json(path)

    def test_metadata_duplicate_invalid_type_and_xml_rejected(self):
        for xml in (b"<broken>", b"<parameters/>", XML.replace(b'type="FLOAT"', b'type="DOUBLE"'),
                    XML.replace(b'name="BAT1_V_DIV"', b'name="MC_ROLL_P"')):
            self.xml.write_bytes(xml)
            with self.assertRaises(sage.ConfigError):
                sage.load_metadata(self.xml)

    def test_px4_embedded_metadata_and_corruption(self):
        path = self.root / "target.px4"
        package = {"parameter_xml": base64.b64encode(zlib.compress(XML)).decode(), "parameter_xml_size": len(XML)}
        path.write_text(json.dumps(package))
        self.assertEqual(sage.load_metadata(path), self.meta)
        for change in ({"parameter_xml_size": 1}, {"parameter_xml": "not-base64"}):
            broken = dict(package, **change)
            path.write_text(json.dumps(broken))
            with self.assertRaises(sage.ConfigError):
                sage.load_metadata(path)

    def test_two_delivered_formats_have_identical_typed_values(self):
        paths = sage.generate(self.config, self.meta, self.root)
        comma, qgc = (sage.read_parameters(path) for path in paths)
        self.assertEqual(set(comma), set(sage.profile(self.config)))
        self.assertEqual(set(comma), set(qgc))
        for name in comma:
            kind = self.meta[name]["type"]
            self.assertEqual(qgc[name]["type"], kind)
            self.assertTrue(sage.equal_value(comma[name]["value"], qgc[name]["value"], kind))

    def test_parameter_files_reject_duplicates_and_invalid_types(self):
        path = self.root / "bad.params"
        for content in ("MC_ROLL_P,1\nMC_ROLL_P,2\n", "1 1 MC_ROLL_P 1 7\n", "MC_ROLL_P,nan\n",
                        "1 1 SYS_AUTOSTART 2.5 6\n"):
            path.write_text(content)
            with self.assertRaises(sage.ConfigError):
                sage.read_parameters(path)

    def test_startup_scripts_never_force_saved_values_or_reset(self):
        board, airframe = sage.firmware_text(self.config, self.meta)
        commands = [[line for line in script.splitlines() if line and not line.startswith("#")]
                    for script in (board, airframe)]
        self.assertEqual(commands[1][0], ". ${R}etc/init.d/rc.mc_defaults")
        self.assertEqual(commands[0][-1], "rgbled_pwm start")
        for line in commands[0][:-1] + commands[1][1:]:
            self.assertTrue(line.startswith("param set-default "), line)
        self.assertNotIn("SYS_AUTOSTART", board + airframe)
        self.assertIn("MC_ROLL_P", airframe)
        self.assertNotIn("MC_ROLL_P", board)

    def test_communication_default_uses_ros_profile_and_no_forced_set(self):
        self.config["communication_defaults"] = ["SER_TEL1_BAUD"]
        script = sage.communication_text(self.config, self.meta)
        self.assertIn("param set-default SER_TEL1_BAUD 115200", script)
        self.assertNotIn("param set ", script)
        self.assertNotIn("param reset", script)
        self.assertNotIn("SER_TEL1_BAUD", "".join(sage.firmware_text(self.config, self.meta)))
        self.config["communication_defaults"] = ["MC_ROLL_P"]
        with self.assertRaises(sage.ConfigError):
            sage.validate(self.config, self.meta)

    def test_cli_requires_explicit_outputs_for_another_manifest(self):
        path = self.root / "vehicle.json"
        path.write_text(json.dumps(self.config))
        arguments = ["--manifest", str(path), "--metadata", str(self.xml), "firmware", "--write"]
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sage.main(arguments), 1)
        arguments += ["--board-output", str(self.root / "board"), "--airframe-output", str(self.root / "airframe")]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sage.main(arguments), 0)
            self.assertEqual(sage.main(["--check" if arg == "--write" else arg for arg in arguments]), 0)
        board = self.root / "board"
        board.write_text("user changes\n")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sage.main(["--check" if arg == "--write" else arg for arg in arguments]), 1)
        self.assertEqual(board.read_text(), "user changes\n")


class SageReadbackTests(unittest.TestCase):
    setUp = SageConfigTests.setUp

    def snapshot(self, changes=None, omit=(), component=1):
        values = sage.profile(self.config)
        values.update(changes or {})
        path = self.root / "readback.params"
        path.write_text("".join(
            f"1\t{component}\t{name}\t{value}\t{sage.MAV_TYPES[self.meta[name]['type']]}\n"
            for name, value in values.items() if name not in omit))
        return path

    def test_readback_missing_and_changed_are_distinct(self):
        path = self.snapshot({"MC_ROLL_P": 7}, omit={"SENS_TEMP_ID"})
        before = copy.deepcopy(self.config)
        report = sage.audit_readback(self.config, self.meta, path)
        self.assertEqual(report["missing"], ["SENS_TEMP_ID"])
        self.assertEqual(report["changed"], {"MC_ROLL_P": {"maintained": 6.5, "reported": 7.0}})
        self.assertEqual(report["matched"], 4)
        self.assertEqual(self.config, before)

    def test_readback_normalizes_float_precision_and_allows_extra_parameters(self):
        path = self.snapshot()
        with path.open("a") as stream:
            stream.write("1\t1\tCAL_ACC0_ID\t123\t6\n")
        report = sage.audit_readback(self.config, self.meta, path)
        self.assertEqual(report["matched"], 6)
        self.assertFalse(report["changed"] or report["missing"] or report["type_mismatches"])

    def test_readback_rejects_external_component_and_reports_wrong_type(self):
        with self.assertRaisesRegex(sage.ConfigError, "component 1"):
            sage.audit_readback(self.config, self.meta, self.snapshot(component=125))
        path = self.snapshot()
        path.write_text(path.read_text().replace("MC_ROLL_P\t6.5\t9", "MC_ROLL_P\t6\t6"))
        report = sage.audit_readback(self.config, self.meta, path)
        self.assertIn("MC_ROLL_P", report["type_mismatches"])

    def test_generation_gate_rejects_missing_but_allows_intended_value_migration(self):
        manifest_path = self.root / "vehicle.json"
        manifest_path.write_text(json.dumps(self.config))
        output = self.root / "delivery"
        args = ["--manifest", str(manifest_path), "--metadata", str(self.xml),
                "generate", "--output", str(output), "--readback", str(self.snapshot(omit={"MC_ROLL_P"}))]
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sage.main(args), 1)
        self.assertFalse(output.exists())
        self.snapshot({"MC_ROLL_P": 7})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sage.main(args), 0)
        self.assertTrue(output.exists())


if __name__ == "__main__":
    unittest.main()
