"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys

from .manifest import load_manifest, validate_manifest
from .orchestrator import plan_job


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="argo-brownie-studio")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="validate a job manifest")
    validate.add_argument("manifest")
    plan = sub.add_parser("plan", help="validate, probe, and plan a job directory")
    plan.add_argument("job_dir")
    args = parser.parse_args(argv)

    if args.command == "plan":
        result = plan_job(args.job_dir)
        print(json.dumps(result, indent=2))
        return 1 if result["errors"] else 0

    if args.command == "validate":
        errors = validate_manifest(load_manifest(args.manifest))
        if errors:
            for error in errors:
                print(f"ERROR: {error}", file=sys.stderr)
            return 1
        print("manifest valid")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
