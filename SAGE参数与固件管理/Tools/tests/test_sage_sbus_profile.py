#!/usr/bin/env python3
"""Regression checks for independent SBUS wiring, saved values and readback review."""
import copy
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sage_sbus_profile as sb


class SbusProfileTests(unittest.TestCase):
    def setUp(self):
        self.m = sb.sage.read_json(sb.MANIFEST)
        self.values = sb.sage.profile(self.m)
        self.meta = {n: {'type': 'INT32' if isinstance(v, int) else 'FLOAT',
                         'min': None, 'max': None, 'values': [], 'bits': []}
                     for n, v in self.values.items()}

    def test_wrong_receiver_port_or_airframe_rejected(self):
        for name, value in [('RC_CRSF_PRT_CFG', 300), ('RC_PORT_CONFIG', 300), ('RC_SBUS_PRT_CFG', 103)]:
            m = copy.deepcopy(self.m)
            m['receiver'][name] = value
            with self.assertRaises(sb.sage.ConfigError):
                sb.validate(m, self.meta)
        self.m['airframe_id'] = self.m['common']['SYS_AUTOSTART'] = 23001
        with self.assertRaises(sb.sage.ConfigError):
            sb.validate(self.m, self.meta)

    def test_profile_hook_is_packaged_and_uart8_is_exposed(self):
        cmake = (sb.ROOT / 'ROMFS/CMakeLists.txt').read_text()
        self.assertIn('list(APPEND OPTIONAL_BOARD_RC rc.sage_sbus)', cmake)
        board = (sb.ROOT / 'boards/apt/sage/default.px4board').read_text()
        self.assertIn('CONFIG_BOARD_SERIAL_TEL3="/dev/ttyS6"', board)
        self.assertIn('CONFIG_BOARD_SERIAL_RC="/dev/ttyS5"', board)

    def test_missing_target_port_enum_rejected(self):
        self.meta['RC_SBUS_PRT_CFG']['values'] = ['0', '103']
        with self.assertRaises(sb.sage.ConfigError):
            sb.validate(self.m, self.meta)

    def test_uart7_profile_uses_independent_frame_and_receiver(self):
        m = sb.sage.read_json(sb.ROOT / 'boards/apt/sage/config/sbus_uart7/vehicle.json')
        values = sb.sage.profile(m)
        changes = {n for n in values.keys() & self.values.keys() if values[n] != self.values[n]}
        self.assertEqual(changes, {'SYS_AUTOSTART', 'SER_TEL3_BAUD'})
        meta = {**self.meta, **{n: {'type': 'INT32', 'min': None, 'max': None,
                                  'values': [], 'bits': []} for n in sb.TELEMETRY_VALUES}}
        scripts = sb.scripts(m, meta)
        frame = sb.Path('ROMFS/px4fmu_common/init.d/airframes/23003_cy_sage_quad_x')
        receiver = sb.Path('boards/apt/sage/init/rc.sage_sbus7')
        self.assertEqual(set(scripts), {frame, receiver, sb.TELEMETRY})
        self.assertIn('. ${R}etc/init.d/rc.sage_sbus7', scripts[frame])
        self.assertIn('param set-default RC_SBUS_PRT_CFG 300', scripts[receiver])
        self.assertIn('param set-default RC_CRSF_PRT_CFG 0', scripts[receiver])
        self.assertIn('param set-default RC_PORT_CONFIG 0', scripts[receiver])
        self.assertIn('list(APPEND OPTIONAL_BOARD_RC rc.sage_sbus7)',
                      (sb.ROOT / 'ROMFS/CMakeLists.txt').read_text())
        m['receiver']['RC_SBUS_PRT_CFG'] = 103
        with self.assertRaises(sb.sage.ConfigError):
            sb.validate(m, meta)

    def test_telemetry_override_after_common_defaults_preserves_other_frames_and_saved_values(self):
        m = sb.sage.read_json(sb.ROOT / 'boards/apt/sage/config/sbus_uart7/vehicle.json')
        meta = {**self.meta, **{n: {'type': 'INT32', 'min': None, 'max': None,
                                  'values': [], 'bits': []} for n in sb.TELEMETRY_VALUES}}
        base = sb.sage.read_json(sb.sage.DEFAULT_MANIFEST)
        meta['RC_CRSF_TEL_EN'] = {'type': 'INT32', 'min': None, 'max': None, 'values': [], 'bits': []}
        common = sb.sage.communication_text(base, meta)
        telemetry = sb.scripts(m, meta)[sb.TELEMETRY]
        telemetry_23002 = sb.scripts(self.m, meta)[sb.Path('boards/apt/sage/init/rc.sage_tel8_23002')]
        self.assertLess(common.index('param set-default MAV_1_CONFIG 0'),
                        common.index('if param compare SYS_AUTOSTART 23003'))
        rcs = (sb.ROOT / 'ROMFS/px4fmu_common/init.d/rcS').read_text()
        self.assertLess(rcs.index('. $BOARD_RC_MAVLINK'), rcs.index('. ${R}etc/init.d/rc.serial'))
        for frame in (0, 23001, 23002, 23003):
            for saved in ({}, {'MAV_1_CONFIG': 0, 'SER_TEL3_BAUD': 57600}):
                defaults = {}
                def run(text):
                    active = True
                    for line in text.splitlines():
                        line = line.strip()
                        if line.startswith('if param compare '):
                            active = frame == int(line.split()[-1])
                        elif line == 'fi':
                            active = True
                        elif active and line.startswith('. ${R}etc/init.d/rc.sage_tel8'):
                            run(telemetry_23002 if line.endswith('23002') else telemetry)
                        elif active and line.startswith('param set-default '):
                            _, _, key, value = line.split()
                            defaults[key] = float(value)
                run(common)
                effective = {**defaults, **saved}
                self.assertEqual(effective['MAV_1_CONFIG'], saved.get('MAV_1_CONFIG', 103 if frame in (23002, 23003) else 0))
                if frame in (23002, 23003):
                    self.assertEqual(effective['SER_TEL3_BAUD'], saved.get('SER_TEL3_BAUD', 57600 if frame == 23002 else 115200))

    def test_uart7_export_allows_only_reviewed_telemetry_additions(self):
        m = sb.sage.read_json(sb.ROOT / 'boards/apt/sage/config/sbus_uart7/vehicle.json')
        values = sb.sage.profile(m)
        meta = {**self.meta, **{n: {'type': 'INT32', 'min': None, 'max': None,
                                  'values': [], 'bits': []} for n in sb.TELEMETRY_VALUES}}
        for n, entry in m['source_readback']['migration'].items():
            values[n] = entry['reported']
        for n in m['source_readback']['reviewed_additions']:
            del values[n]
        with tempfile.TemporaryDirectory() as folder:
            raw = Path(folder) / 'raw.param'
            args = ['export', '--profile', 'uart7', '--metadata', 'mock.xml',
                    '--readback', str(raw), '--output', str(Path(folder) / 'out')]
            with patch.object(sb.sage, 'load_metadata', return_value=meta), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                raw.write_text(''.join(f'{n},{v}\n' for n,v in values.items()))
                self.assertEqual(sb.main(args), 0)
                del values['RC_MAP_ROLL']
                raw.write_text(''.join(f'{n},{v}\n' for n,v in values.items()))
                self.assertEqual(sb.main(args), 1)

    def test_shared_communication_policy_not_rewritten(self):
        self.m['ros_profiles']['current']['SER_TEL1_BAUD'] = 57600
        with self.assertRaisesRegex(sb.sage.ConfigError, 'shared SAGE policy'):
            sb.validate(self.m, self.meta)

    def test_only_new_scripts_and_non_destructive_defaults(self):
        scripts = sb.scripts(self.m, self.meta)
        self.assertEqual(set(scripts), {sb.AIRFRAME, sb.RECEIVER, sb.Path('boards/apt/sage/init/rc.sage_tel8_23002')})
        self.assertIn('. ${R}etc/init.d/rc.sage_sbus', scripts[sb.AIRFRAME])
        for saved in ({}, {'RC_SBUS_PRT_CFG': 300, 'RC_CRSF_PRT_CFG': 300}):
            defaults = {}
            for line in scripts[sb.RECEIVER].splitlines():
                if not line or line.startswith('#'):
                    continue
                command, action, name, value = line.split()
                self.assertEqual((command, action), ('param', 'set-default'))
                defaults[name] = int(value)
            effective = {**defaults, **saved}
            self.assertEqual(effective['RC_SBUS_PRT_CFG'], saved.get('RC_SBUS_PRT_CFG', 300))
            effective.update(sb.RECEIVER_VALUES)  # importing the explicit migration profile
            self.assertEqual(effective, sb.RECEIVER_VALUES)

    def test_export_rejects_unreviewed_changes_and_accepts_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            values = dict(self.values)
            for key, change in self.m['source_readback']['migration'].items():
                values[key] = change['reported']
            raw = folder / 'readback.param'
            def save():
                raw.write_text(''.join(f'{k},{v}\n' for k,v in values.items()))
            args = ['export', '--metadata', 'mock.xml', '--readback', str(raw), '--output', str(folder/'out')]
            save()
            with patch.object(sb.sage, 'load_metadata', return_value=self.meta), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(sb.main(args), 0)
                values['MC_ROLL_P'] += 1
                save()
                self.assertEqual(sb.main(args), 1)
                del values['RC_MAP_ROLL']
                save()
                self.assertEqual(sb.main(args), 1)


if __name__ == '__main__':
    unittest.main()
