#!/usr/bin/env python3
"""Validate and generate the SAGE Quad X configuration and startup defaults.

The manifest owns maintained settings; raw aircraft exports are not automatically
merged. Per-aircraft sensor calibration and identity remain in PX4 storage. The
existing SAGE receiver endpoints are an explicit product configuration exception.
"""

import argparse
import base64
import itertools
import json
import math
from pathlib import Path
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "boards/apt/sage/config/vehicle.json"
PARAM_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,15}\Z")
BOARD_DEFAULT_KEYS = {"BAT1_V_DIV", "BAT1_A_PER_V", "CBRK_SUPPLY_CHK", "SER_EXT2_BAUD"}
MAV_TYPES = {"INT32": 6, "FLOAT": 9}


class ConfigError(ValueError):
    """Configuration, parameter file, or target metadata is inconsistent."""


def unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ConfigError(f"duplicate JSON key: {name}")
        result[name] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object)


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ConfigError(f"not a numeric parameter value: {value!r}")
    try:
        value = float(value)
    except (ValueError, OverflowError) as error:
        raise ConfigError("invalid numeric parameter value") from error
    if not math.isfinite(value):
        raise ConfigError("non-finite parameter value")
    return value


def normalized(value, kind):
    """Normalize to the actual PX4 INT32/FLOAT storage representation."""
    value = number(value)
    if kind == "INT32":
        if not value.is_integer() or not -(2 ** 31) <= value < 2 ** 31:
            raise ConfigError(f"value is not INT32: {value}")
        return int(value)
    if kind != "FLOAT":
        raise ConfigError(f"unsupported parameter type: {kind}")
    try:
        value = struct.unpack("<f", struct.pack("<f", value))[0]
    except (OverflowError, struct.error) as error:
        raise ConfigError("value exceeds FLOAT storage") from error
    if not math.isfinite(value):
        raise ConfigError("value exceeds FLOAT storage")
    return value


def equal_value(left, right, kind):
    return normalized(left, kind) == normalized(right, kind)


def value_text(value, kind):
    value = normalized(value, kind)
    return str(value) if kind == "INT32" else format(value, ".9g")


def exclusion_reason(name):
    """Exclude unit-specific measurements, not CAL_ configuration as a whole."""
    if name == "_HASH_CHECK":
        return "transport hash"
    if re.fullmatch(r"CAL_(?:ACC|GYRO|MAG|BARO)\d+_(?:ID|OFF|[XYZ](?:OFF|SCALE|ODIAG|COMP))", name):
        return "per-unit sensor identity or measured calibration"
    if name.startswith("TC_"):
        return "per-unit thermal calibration or its enable state"
    if re.fullmatch(r"SENS_BOARD_[XYZ]_OFF", name) or name in {
            "BAT_V_OFFS_CURR", "SENS_DPRES_OFF", "RC_CALIB_VALID"}:
        return "per-unit calibration"
    # SAGE maintains these endpoint/dead-zone settings as receiver configuration.
    channel = re.fullmatch(r"RC(\d+)_(MIN|MAX|TRIM|DZ|REV)", name)
    if channel and not 1 <= int(channel[1]) <= 18:
        return "radio calibration outside the maintained SAGE channel range"
    if name in {"MAV_SYS_ID", "UXRCE_DDS_KEY", "UAVCAN_NODE_ID", "ADSB_ICAO_ID", "ADSB_CALLSIGN_1", "ADSB_CALLSIGN_2",
                "COM_FLIGHT_UUID", "LND_FLIGHT_T_HI", "LND_FLIGHT_T_LO"}:
        return "per-unit identity or flight record"
    if name in {"SYS_CAL_ACCEL", "SYS_CAL_BARO", "SYS_CAL_GYRO"}:
        return "one-shot thermal calibration request"
    if name in {"SYS_AUTOCONFIG", "SYS_PARAM_VER", "SYS_BL_UPDATE", "SYS_FAC_CAL_MODE"}:
        return "reset or parameter migration state"
    if re.fullmatch(r"COM_MODE[0-7]_HASH", name):
        return "runtime external-mode registration binding"
    if re.fullmatch(r"EKF2_(?:MAGBIAS_[XYZ]|MAGBIAS_ID|ACC_B_[XYZ]|GYR_B_[XYZ])", name):
        return "learned per-unit estimator bias"
    return None


def load_metadata(path):
    path = Path(path)
    if path.suffix.lower() == ".px4":
        package = read_json(path)
        try:
            data = zlib.decompress(base64.b64decode(package["parameter_xml"], validate=True))
        except (KeyError, ValueError, TypeError, zlib.error) as error:
            raise ConfigError(f"cannot decode parameter_xml from {path}") from error
        if package.get("parameter_xml_size", len(data)) != len(data):
            raise ConfigError("PX4 parameter_xml_size mismatch")
    else:
        data = path.read_bytes()
    result = {}
    try:
        for element in ET.fromstring(data).iter("parameter"):
            name, kind = element.attrib["name"], element.attrib["type"]
            if not PARAM_NAME.fullmatch(name) or kind not in MAV_TYPES:
                raise ConfigError(f"invalid target metadata name/type: {name}/{kind}")
            if name in result:
                raise ConfigError(f"duplicate parameter metadata: {name}")
            bits = [int(item.attrib["index"]) for item in element.findall("bitmask/bit")]
            if any(bit < 0 or bit > 31 for bit in bits) or len(set(bits)) != len(bits):
                raise ConfigError(f"invalid bitmask metadata: {name}")
            if bits and kind != "INT32":
                raise ConfigError(f"bitmask requires INT32: {name}")
            result[name] = {
                "type": kind, "default": element.get("default"),
                "min": element.findtext("min"), "max": element.findtext("max"),
                "values": [item.attrib["code"] for item in element.findall("values/value")],
                "bits": bits,
            }
            for value in (result[name]["min"], result[name]["max"], result[name]["default"],
                          *result[name]["values"]):
                if value is not None:
                    normalized(value, kind)
    except (ET.ParseError, KeyError) as error:
        raise ConfigError(f"invalid target parameter metadata: {path}") from error
    if not result:
        raise ConfigError("metadata contains no parameters")
    return result


def value_errors(name, value, meta):
    kind = meta["type"]
    value = normalized(value, kind)
    errors = []
    for bound in ("min", "max"):
        if meta.get(bound) is not None:
            limit = normalized(meta[bound], kind)
            if (bound == "min" and value < limit) or (bound == "max" and value > limit):
                errors.append(f"outside {bound}={meta[bound]}")
    # Timer metadata enumerates protocol codes and example rates, but the output
    # driver also accepts positive custom PWM rates.
    custom_pwm_rate = re.fullmatch(r"PWM_(?:MAIN|AUX)_TIM\d+", name) and value > 0
    enum_match = any(value == normalized(option, kind) for option in meta.get("values", []))
    if meta.get("values") and not custom_pwm_rate and not enum_match:
        errors.append("not one of the target metadata enum values")
    if meta.get("bits") and not enum_match:
        allowed = sum(1 << bit for bit in meta["bits"])
        if (int(value) & 0xffffffff) & ~allowed:
            errors.append("contains bits absent from target metadata")
    return errors


def profile(manifest, hardware=None, ros=None):
    result = dict(manifest["common"])
    layers = []
    for family, choice in (("hardware", hardware), ("ros", ros)):
        choice = choice or manifest[f"default_{family}"]
        if choice not in manifest[f"{family}_profiles"]:
            raise ConfigError(f"unknown {family} profile: {choice}")
        layers.append(manifest[f"{family}_profiles"][choice])
    layers.append(manifest["receiver"])
    for layer in layers:
        overlap = result.keys() & layer.keys()
        if overlap:
            raise ConfigError(f"duplicate parameters between layers: {sorted(overlap)}")
        result.update(layer)
    return result


def scope_exclusions(manifest, metadata):
    """Validate host-side scope decisions, independent of firmware availability.

    Exact names keep exclusions reviewable. Requirements bind the reasoning to
    the configuration it was checked against; a new protocol/profile must review
    those decisions instead of silently reusing them.
    """
    rules = manifest["scope_exclusions"]
    if not isinstance(rules, list):
        raise ConfigError("scope_exclusions must be a list")
    ids, excluded = set(), {}
    fields = {"id", "reason", "sources", "parameters", "requires"}
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != fields:
            raise ConfigError("scope exclusion requires exactly id, reason, sources, parameters and requires")
        label = rule["id"]
        if not isinstance(label, str) or not label.strip():
            raise ConfigError("scope exclusion id must be a non-empty string")
        if label in ids:
            raise ConfigError(f"duplicate scope exclusion id: {label}")
        ids.add(label)
        if not isinstance(rule["reason"], str) or not rule["reason"].strip():
            raise ConfigError(f"scope exclusion requires a reason: {label}")
        sources = rule["sources"]
        if not isinstance(sources, list) or not sources or not all(
                isinstance(source, str) and source.strip() for source in sources):
            raise ConfigError(f"scope exclusion requires non-empty sources: {label}")
        names = rule["parameters"]
        if not isinstance(names, list) or not names:
            raise ConfigError(f"scope exclusion requires a non-empty parameters list: {label}")
        for name in names:
            if not isinstance(name, str) or not PARAM_NAME.fullmatch(name):
                raise ConfigError(f"invalid scope exclusion parameter name: {name}")
            if name in excluded:
                raise ConfigError(f"duplicate scope exclusion parameter: {name}")
            excluded[name] = rule
        requirements = rule["requires"]
        if not isinstance(requirements, dict):
            raise ConfigError(f"scope exclusion requires must be an object: {label}")
        for name, value in requirements.items():
            if not isinstance(name, str) or not PARAM_NAME.fullmatch(name):
                raise ConfigError(f"invalid scope requirement parameter name: {name}")
            if type(value) not in (int, float):
                raise ConfigError(f"scope requirement value must be numeric: {name}")
            if name not in metadata:
                raise ConfigError(f"unknown scope requirement target parameter: {name}")
            normalized(value, metadata[name]["type"])
    return rules, excluded


def validate(manifest, metadata):
    required = {"schema_version", "board_target", "airframe_id", "airframe_name", "airframe_description",
                "common", "hardware_profiles", "ros_profiles", "receiver", "default_hardware", "default_ros",
                "board_defaults", "airframe_defaults", "validation_exceptions", "scope_exclusions"}
    if not isinstance(manifest, dict) or required - manifest.keys():
        raise ConfigError("manifest is not an object or has missing required fields")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise ConfigError("unsupported schema_version")
    scope_rules, excluded = scope_exclusions(manifest, metadata)
    if manifest["board_target"] != "apt_sage_default":
        raise ConfigError("this generator requires board_target apt_sage_default")
    if type(manifest["airframe_id"]) is not int or not 23000 <= manifest["airframe_id"] <= 23999:
        raise ConfigError("airframe_id must be in the project SAGE range 23000..23999")
    for field in ("airframe_name", "airframe_description"):
        value = manifest[field]
        if not isinstance(value, str) or not value.strip() or value.splitlines() != [value] or "\x00" in value:
            raise ConfigError(f"{field} must be a non-empty single line")
    for field in ("common", "receiver"):
        if not isinstance(manifest[field], dict):
            raise ConfigError(f"{field} must be an object")
    common = manifest["common"]
    if common.get("SYS_AUTOSTART") != manifest["airframe_id"]:
        raise ConfigError("SYS_AUTOSTART must match airframe_id")
    for family in ("hardware", "ros"):
        variants = manifest[f"{family}_profiles"]
        if not isinstance(variants, dict) or not variants or manifest[f"default_{family}"] not in variants:
            raise ConfigError(f"invalid {family} profiles or missing default")
        names = []
        for label, values in variants.items():
            if not isinstance(label, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", label) or not isinstance(values, dict):
                raise ConfigError(f"invalid {family} profile: {label}")
            names.append(set(values))
        if any(keys != names[0] for keys in names):
            raise ConfigError(f"all {family} profiles must configure the same parameter names")
    defaults = []
    for field in ("board_defaults", "airframe_defaults"):
        names = manifest[field]
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            raise ConfigError(f"{field} must be a list of names")
        if len(set(names)) != len(names):
            raise ConfigError(f"duplicate name in {field}")
        if "SYS_AUTOSTART" in names:
            raise ConfigError("firmware defaults must not select an airframe")
        if set(names) - common.keys():
            raise ConfigError(f"{field} may reference only common settings")
        if field == "board_defaults" and set(names) - BOARD_DEFAULT_KEYS:
            raise ConfigError("board_defaults contains settings outside the shared board allowlist")
        defaults.append(set(names))
    if defaults[0] & defaults[1]:
        raise ConfigError("board and airframe defaults overlap")
    communication = manifest.get("communication_defaults", [])
    if (not isinstance(communication, list) or any(not isinstance(n, str) for n in communication)
            or len(set(communication)) != len(communication)
            or set(communication) - (manifest["ros_profiles"][manifest["default_ros"]].keys()
                                    | {"MAV_0_CONFIG", "MAV_1_CONFIG", "MAV_2_CONFIG", "UXRCE_DDS_CFG"})):
        raise ConfigError("communication_defaults must contain unique communication profile/port names")
    if set(communication) - profile(manifest).keys():
        raise ConfigError("communication defaults must belong to the selected build profile")
    exceptions = manifest["validation_exceptions"]
    all_names = profile(manifest)
    if not isinstance(exceptions, dict):
        raise ConfigError("validation_exceptions must be an object")
    for name, exception in exceptions.items():
        if name not in all_names or not isinstance(exception, dict) or set(exception) != {"value", "reason"}:
            raise ConfigError(f"invalid validation exception: {name}")
        if not isinstance(exception["reason"], str) or not exception["reason"].strip():
            raise ConfigError(f"validation exception requires a reason: {name}")
    used = {}
    for hardware, ros in itertools.product(manifest["hardware_profiles"], manifest["ros_profiles"]):
        selected = profile(manifest, hardware, ros)
        for rule in scope_rules:
            for name, value in rule["requires"].items():
                if name not in selected or not equal_value(selected[name], value, metadata[name]["type"]):
                    raise ConfigError(f"scope requirement {rule['id']} no longer holds for {hardware}/{ros}: "
                                      f"requires {name}={value}; review maintained scope")
        for name, value in selected.items():
            if not isinstance(name, str) or not PARAM_NAME.fullmatch(name):
                raise ConfigError(f"invalid parameter name: {name}")
            if type(value) not in (int, float):
                raise ConfigError(f"manifest parameter value must be numeric: {name}")
            if name in excluded:
                rule = excluded[name]
                raise ConfigError(f"{name} is outside maintained scope ({rule['id']}): {rule['reason']}")
            reason = exclusion_reason(name)
            if reason:
                raise ConfigError(f"{name} must not enter shared configuration: {reason}")
            if name not in metadata:
                raise ConfigError(f"unknown target parameter: {name}")
            errors = value_errors(name, value, metadata[name])
            exception = exceptions.get(name)
            if exception and not equal_value(value, exception["value"], metadata[name]["type"]):
                raise ConfigError(f"{name} no longer matches its exact validation exception value")
            if errors:
                if not exception:
                    raise ConfigError(f"{name}={value}: {'; '.join(errors)}")
                used[name] = {"value": normalized(value, metadata[name]["type"]),
                              "reason": exception["reason"], "metadata_errors": errors}
    if exceptions.keys() - used.keys():
        raise ConfigError(f"validation exceptions are no longer necessary: {sorted(exceptions.keys() - used.keys())}")
    return {"board_target": manifest["board_target"], "airframe_id": manifest["airframe_id"],
            "count": len(all_names), "board_defaults": len(defaults[0]),
            "airframe_defaults": len(defaults[1]), "validation_exceptions": used,
            "scope_exclusions": len(scope_rules), "scope_excluded_parameters": len(excluded)}


def read_parameters(path):
    """Read either maintained file format without importing it into the manifest."""
    parameters = {}
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        kind = None
        if "," in line:
            fields = line.split(",")
            if len(fields) != 2:
                raise ConfigError(f"{path}:{line_number}: expected name,value")
            name, value = (part.strip() for part in fields)
        else:
            fields = line.split()
            if len(fields) != 5:
                raise ConfigError(f"{path}:{line_number}: expected five QGC columns")
            vehicle, component, name, value, type_code = fields
            if not vehicle.isdigit() or not component.isdigit() or type_code not in {"6", "9"}:
                raise ConfigError(f"{path}:{line_number}: invalid QGC identifiers/type")
            kind = {"6": "INT32", "9": "FLOAT"}[type_code]
        if not PARAM_NAME.fullmatch(name) or name in parameters:
            raise ConfigError(f"{path}:{line_number}: invalid or duplicate parameter: {name}")
        number(value) if kind is None else normalized(value, kind)
        parameters[name] = {"value": value, "type": kind}
    if not parameters:
        raise ConfigError(f"no parameters in {path}")
    return parameters


def manifest_label(path):
    path = Path(path)
    try:
        path = path.resolve().relative_to(ROOT)
    except ValueError:
        pass
    return str(path).replace("\n", " ").replace("\r", " ")


def audit_readback(manifest, metadata, path, hardware=None, ros=None):
    """Compare against reported parameters, without inferring scope from absence.

    A snapshot must be from the intended aircraft after a complete parameter
    download. Missing parameters require consumer/startup review, not automatic
    deletion. QGC exports from external components cannot establish availability
    on the autopilot.
    """
    vehicle_ids = set()
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "," not in line:
            fields = line.split()
            if len(fields) == 5:
                vehicle_ids.add(fields[0])
                if fields[1] != "1":
                    raise ConfigError("readback must contain only autopilot component 1")
    if len(vehicle_ids) > 1:
        raise ConfigError("readback must contain only one vehicle")
    reported = read_parameters(path)
    selected = profile(manifest, hardware, ros)
    missing, changed, type_mismatches, matched = [], {}, {}, 0
    for name, value in sorted(selected.items()):
        if name not in reported:
            missing.append(name)
            continue
        kind = metadata[name]["type"]
        actual = reported[name]
        if actual["type"] is not None and actual["type"] != kind:
            type_mismatches[name] = {"expected": kind, "reported": actual["type"]}
        elif not equal_value(value, actual["value"], kind):
            changed[name] = {"maintained": normalized(value, kind),
                             "reported": normalized(actual["value"], kind)}
        else:
            matched += 1
    return {"reported_count": len(reported), "maintained_count": len(selected),
            "matched": matched, "missing": missing, "changed": changed,
            "type_mismatches": type_mismatches}


def generate(manifest, metadata, output, hardware=None, ros=None, manifest_path=DEFAULT_MANIFEST):
    validate(manifest, metadata)
    params = profile(manifest, hardware, ros)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    header = (f"# CY SAGE / airframe {manifest['airframe_id']}\n"
              f"# Hardware: {hardware or manifest['default_hardware']} / ROS: {ros or manifest['default_ros']}\n"
              f"# Generated from {manifest_label(manifest_path)}.\n"
              "# Per-unit sensor calibration and identity excluded; maintained SAGE RC endpoints included.\n")
    comma, qgc = [], [header, "# Vehicle-Id\tComponent-Id\tName\tValue\tType\n"]
    for name in sorted(params):
        kind = metadata[name]["type"]
        value = value_text(params[name], kind)
        comma.append(f"{name},{value}\n")
        qgc.append(f"1\t1\t{name}\t{value}\t{MAV_TYPES[kind]}\n")
    files = []
    for suffix, lines in ((".param", comma), (".params", qgc)):
        path = output / f"SAGE_defaults{suffix}"
        path.write_text("".join(lines), encoding="utf-8")
        files.append(str(path))
    return files


def firmware_text(manifest, metadata, manifest_path=DEFAULT_MANIFEST):
    validate(manifest, metadata)
    generated = (f"# Generated by Tools/sage_params.py from {manifest_label(manifest_path)}.\n"
                 "# Edit the manifest, then regenerate. Saved parameters take precedence.\n")
    board = ("#!/bin/sh\n" + generated
             + "# Shared SAGE board defaults; select a vehicle using the delivered parameters.\n\n")
    airframe = (f"#!/bin/sh\n#\n# @name {manifest['airframe_name'].strip()}\n#\n"
                "# @type Quadrotor x\n# @class Copter\n#\n# @maintainer cy\n"
                f"#\n# {manifest['airframe_description'].strip()}\n#\n" + generated
                + "\n. ${R}etc/init.d/rc.mc_defaults\n\n")
    scripts = [board, airframe]
    for index, field in enumerate(("board_defaults", "airframe_defaults")):
        for name in sorted(manifest[field]):
            value = value_text(manifest["common"][name], metadata[name]["type"])
            scripts[index] += f"param set-default {name} {value}\n"
    scripts[0] += "\nrgbled_pwm start\n"
    return tuple(scripts)


def communication_text(manifest, metadata, manifest_path=DEFAULT_MANIFEST):
    """SAGE communication policy, loaded by rcS before rc.serial starts MAVLink."""
    validate(manifest, metadata)
    text = ("#!/bin/sh\n"
            f"# Generated by Tools/sage_params.py from {manifest_label(manifest_path)}.\n"
            "# Communication defaults for the selected build profile, not hardware calibration.\n"
            "# Saved parameters take precedence; bootloader baud rates are independent.\n\n")
    values = profile(manifest)
    for name in sorted(manifest.get("communication_defaults", [])):
        text += f"param set-default {name} {value_text(values[name], metadata[name]['type'])}\n"
    text += ("\n# Dedicated telemetry wiring; keep other airframes on the shared policy.\n"
             "if param compare SYS_AUTOSTART 23003\nthen\n"
             "\t. ${R}etc/init.d/rc.sage_tel8\nfi\n"
             "if param compare SYS_AUTOSTART 23002\nthen\n"
             "\t. ${R}etc/init.d/rc.sage_tel8_23002\nfi\n")
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--metadata", type=Path, required=True, help="target parameters.xml or .px4")
    parser.add_argument("--hardware", help="hardware profile (default: manifest default)")
    parser.add_argument("--ros", help="ROS/communication profile (default: manifest default)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    output = commands.add_parser("generate")
    output.add_argument("--output", type=Path, required=True)
    output.add_argument("--readback", type=Path, help="reject names/types absent from a complete target readback")
    audit = commands.add_parser("audit-readback")
    audit.add_argument("--readback", type=Path, required=True)
    firmware = commands.add_parser("firmware")
    mode = firmware.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    firmware.add_argument("--board-output", type=Path, help="required with a non-default manifest")
    firmware.add_argument("--airframe-output", type=Path, help="required with a non-default manifest")
    args = parser.parse_args(argv)
    try:
        manifest, metadata = read_json(args.manifest), load_metadata(args.metadata)
        result = validate(manifest, metadata)
        profile(manifest, args.hardware, args.ros)
        result.update(hardware=args.hardware or manifest["default_hardware"], ros=args.ros or manifest["default_ros"])
        if args.command == "audit-readback" or (args.command == "generate" and args.readback):
            report = audit_readback(manifest, metadata, args.readback, args.hardware, args.ros)
            result["readback"] = report
            if args.command == "audit-readback":
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return int(bool(report["missing"] or report["type_mismatches"] or report["changed"]))
            if report["missing"] or report["type_mismatches"]:
                raise ConfigError(f"target readback availability/type mismatch: {json.dumps(report, ensure_ascii=False)}")
        if args.command == "generate":
            result["files"] = generate(manifest, metadata, args.output, args.hardware, args.ros, args.manifest)
        elif args.command == "firmware":
            if args.manifest.resolve() != DEFAULT_MANIFEST.resolve() and (args.board_output is None or args.airframe_output is None):
                raise ConfigError("a non-default manifest requires explicit --board-output and --airframe-output")
            paths = (args.board_output or ROOT / "boards/apt/sage/init/rc.board_defaults",
                     args.airframe_output or ROOT / "ROMFS/px4fmu_common/init.d/airframes" / f"{manifest['airframe_id']}_cy_sage_quad_x")
            scripts = firmware_text(manifest, metadata, args.manifest)
            # The communication hook is adjacent to the explicitly chosen board output,
            # so custom-manifest tests never overwrite a repository file.
            paths += (paths[0].with_name("rc.board_mavlink"),)
            scripts += (communication_text(manifest, metadata, args.manifest),)
            # Check all outputs before any write, so --check never mutates files.
            for path, data in zip(paths, scripts):
                if args.check and (not path.exists() or path.read_text(encoding="utf-8") != data):
                    raise ConfigError(f"generated firmware defaults differ: {path}")
            if args.write:
                for path, data in zip(paths, scripts):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(data, encoding="utf-8")
            result["firmware"] = "matches" if args.check else "written"
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ConfigError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
