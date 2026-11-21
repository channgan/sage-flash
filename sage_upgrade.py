#!/usr/bin/env python3
"""Prepare a SAGE upgrade and compare QGC parameter exports offline."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import uuid


sys.path.insert(0, str(Path(__file__).resolve().parent / "SAGE参数与固件管理" / "Tools"))
import sage_params


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_qgc_export(path):
    vehicle_ids = set()
    parameters = {}
    kinds = {str(code): kind for kind, code in sage_params.MAV_TYPES.items()}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split()
        if len(fields) != 5 or not fields[0].isdigit() or not fields[1].isdigit():
            raise ValueError(f"{path}:{number}: 需要 QGC 五列参数文件")
        vehicle, component, name, value, type_code = fields
        vehicle_ids.add(int(vehicle))
        if int(component) != 1:
            continue
        kind = kinds.get(type_code)
        if kind is None or not sage_params.PARAM_NAME.fullmatch(name) or name in parameters:
            raise ValueError(f"{path}:{number}: 飞控组件 1 的参数名称或类型无效，或名称重复")
        sage_params.normalized(value, kind)
        parameters[name] = {"value": value, "type": kind}
    if len(vehicle_ids) != 1 or not parameters:
        raise ValueError(f"{path}: 需要同一架飞控的 QGC 文件，并包含飞控组件 1 的参数")
    return vehicle_ids.pop(), parameters


def compare(left, right, expected_names=None):
    names = set(left) | set(right) if expected_names is None else expected_names
    differences = []
    for name in sorted(names):
        old, new = left.get(name), right.get(name)
        if old is None:
            state = "新增"
        elif new is None:
            state = "缺项"
        elif old["type"] != new["type"]:
            state = "类型不同"
        elif not sage_params.equal_value(old["value"], new["value"], old["type"]):
            state = "数值不同"
        else:
            continue
        differences.append((name, state, old, new))
    return differences


def cell(parameter):
    if parameter is None:
        return "—"
    return '`' + parameter["value"] + '` (' + parameter["type"] + ")"


def table(title, changes, left_title, right_title):
    lines = [
        f"## {title}",
        "",
        f"差异共 {len(changes)} 项。",
        "",
    ]
    if changes:
        lines += [
            f"| 参数 | 结果 | {left_title} | {right_title} |",
            "| --- | --- | --- | --- |",
        ]
        lines += [f"| `{name}` | {state} | {cell(old)} | {cell(new)} |"
                  for name, state, old, new in changes]
        lines.append("")
    return lines


def write_report(path, lines):
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def prepare(args):
    if args.firmware.suffix.lower() != ".px4":
        raise ValueError("请提供本次要烧录的 SAGE 应用 .px4")
    if sage_params.read_json(args.firmware).get("board_id") != 1010:
        raise ValueError("目标固件的板 ID 必须是 SAGE 的 1010")
    metadata = sage_params.load_metadata(args.firmware)
    manifest = sage_params.read_json(args.manifest)
    session = args.session
    if session.exists():
        raise FileExistsError(f"请使用新会话目录：{session}")
    session.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".sage-prepare-", dir=session.parent) as temporary:
        staging = Path(temporary)
        before_path = staging / "before.params"
        shutil.copyfile(args.before, before_path)
        vehicle_id, before = read_qgc_export(before_path)
        sage_params.generate(manifest, metadata, staging / "to-write", manifest_path=args.manifest)
        write_path = staging / "to-write" / "SAGE_defaults.params"
        if vehicle_id != 1:
            lines = write_path.read_text(encoding="utf-8").splitlines()
            lines = [line.replace("1\t", f"{vehicle_id}\t", 1) if line.startswith("1\t") else line
                     for line in lines]
            write_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        _, expected = read_qgc_export(write_path)
        changes = compare(before, expected, expected.keys())
        write_report(staging / "计划写入差异.md", [
            "# 烧录前参数审阅",
            "",
            f"飞控组件 1 烧前导出 {len(before)} 项，计划写入 {len(expected)} 项。",
            "请核对计划值，尤其是遥控端点、供电测量和 IMU 优先级。",
            "“新增”表示该项在烧前导出中未出现，请结合目标固件确认。",
            "",
            *table("烧前与计划写入对比", changes, "烧前", "计划写入"),
        ])
        record = {
            "board_id": 1010,
            "firmware_name": args.firmware.name,
            "firmware_sha256": sha256(args.firmware),
            "manifest_sha256": sha256(args.manifest),
            "vehicle_id": vehicle_id,
            "before_sha256": sha256(before_path),
            "write_sha256": sha256(write_path),
        }
        (staging / "session.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staging.rename(session)

    print(f"烧前备份：{session / 'before.params'}")
    print(f"烧后写入：{session / 'to-write' / 'SAGE_defaults.params'}")
    print(f"烧前审阅：{session / '计划写入差异.md'}（{len(changes)} 项差异）")
    print(f"目标固件 SHA-256：{record['firmware_sha256']}")
    return 0


def verify(args):
    session = args.session
    record = sage_params.read_json(session / "session.json")
    before_path = session / "before.params"
    write_path = session / "to-write" / "SAGE_defaults.params"
    if sha256(before_path) != record["before_sha256"] or sha256(write_path) != record["write_sha256"]:
        raise ValueError("烧前备份或写入文件已变动，请使用原会话文件核对")
    before_vehicle, before = read_qgc_export(before_path)
    _, expected = read_qgc_export(write_path)
    if args.after.resolve() in {before_path.resolve(), write_path.resolve()}:
        raise ValueError("请提供重启后重新连接 QGC 导出的烧后回读文件")

    with tempfile.TemporaryDirectory(prefix=".sage-verify-", dir=session) as temporary:
        staging = Path(temporary)
        after_path = staging / "after.params"
        shutil.copyfile(args.after, after_path)
        after_vehicle, after = read_qgc_export(after_path)
        if sha256(after_path) == record["write_sha256"]:
            raise ValueError("烧后文件和生成的写入文件完全相同，请使用实机回读")
        changes = compare(before, after)
        mismatches = compare(expected, after, expected.keys())
        outside = [entry for entry in changes if entry[0] not in expected]
        same_vehicle_id = before_vehicle == record["vehicle_id"] == after_vehicle
        lines = [
            "# SAGE 烧录及参数回读报告",
            "",
            f"目标固件 `{record['firmware_name']}`，SHA-256 `{record['firmware_sha256']}`。",
            f"飞控组件 1 烧前 {len(before)} 项，写入文件 {len(expected)} 项，烧后回读 {len(after)} 项。",
            f"QGC Vehicle ID 烧前为 `{before_vehicle}`，烧后为 `{after_vehicle}`。",
        ]
        if not same_vehicle_id:
            lines.append("Vehicle ID 有变化，请核对是否连接了同一架飞控。")
        lines += [
            "",
            *table("写入文件与烧后回读", mismatches, "写入值", "烧后"),
            *table("烧前与烧后完整对比", changes, "烧前", "烧后"),
            *table("写入范围外的变化", outside, "烧前", "烧后"),
        ]
        write_report(staging / "回读对比.md", lines)
        result = session / f"verify-{uuid.uuid4().hex[:12]}"
        staging.rename(result)

    print(f"回读报告：{result / '回读对比.md'}")
    print(f"写入值与回读差 {len(mismatches)} 项，烧前后变化 {len(changes)} 项，写入范围外 {len(outside)} 项")
    return int(bool(mismatches or outside) or not same_vehicle_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    prep = commands.add_parser("prepare", help="保存烧前导出并生成烧后写入文件")
    prep.add_argument("--before", required=True, type=Path, help="烧前完整 QGC .params")
    prep.add_argument("--firmware", required=True, type=Path, help="本次烧录的 .px4")
    prep.add_argument("--session", required=True, type=Path, help="新的本地会话目录")
    prep.add_argument("--manifest", type=Path, default=sage_params.DEFAULT_MANIFEST,
                      help="对应目标固件的 SAGE vehicle.json")
    prep.set_defaults(run=prepare)
    check = commands.add_parser("verify", help="归档烧后回读并对比")
    check.add_argument("--session", required=True, type=Path, help="prepare 创建的会话目录")
    check.add_argument("--after", required=True, type=Path, help="写入保存重启后的完整 QGC .params")
    check.set_defaults(run=verify)
    args = parser.parse_args()
    try:
        return args.run(args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"失败：{error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
