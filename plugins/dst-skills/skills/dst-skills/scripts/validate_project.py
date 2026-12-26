#!/usr/bin/env python3
"""CLI entrypoint for dst-skills v7.0 through v8.5 project validation."""

import argparse
import json
from pathlib import Path

from project_contract import validate_project, validate_readable_plan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("--project-dir", type=Path)
    parser.add_argument(
        "--schema-only",
        action="store_true",
        help="check contracts without images. Add --project-dir to require the readable 8.5 plan",
    )
    args = parser.parse_args()

    project = json.loads(args.project.read_text(encoding="utf-8"))
    project_dir = None if args.schema_only else (args.project_dir or args.project.parent)
    errors = validate_project(project, project_dir)
    if args.schema_only and project.get("skill_version") == "8.5.0":
        root = (args.project_dir or args.project.parent).resolve()
        path = (root / str(project.get("plan_document") or "plan.md")).resolve()
        if not path.is_relative_to(root):
            errors.append("invalid-plan-document-path")
        elif args.project_dir or path.exists():
            errors.extend(validate_readable_plan(path))
    if errors:
        print("PROJECT VALIDATION FAIL")
        for error in errors:
            print(f"- {error}")
        if any(":output-size-mismatch:" in error for error in errors):
            print("保留原件并记录尺寸偏差。若同渠道反复返回相同像素，停止原样重试，核实原生规格。"
                  "不要缩放裁切或倒改方案，调整约定规格须重新确认。")
        raise SystemExit(1)
    print("PROJECT VALIDATION OK")


if __name__ == "__main__":
    main()
