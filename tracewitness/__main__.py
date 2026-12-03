"""Command line entry point for evaluation and credential-free demonstration."""
import argparse
import json
from pathlib import Path
import sys

from . import VERSION
from .diagnostics import token_counter
from .pipeline import evaluate, export
from .protocol import need, validate_case
from .runtime import Client, digest, read, run_lock, save, settings


def load_cases(path):
    cases = []
    for line, text in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not text.strip():
            continue
        try:
            case = json.loads(text)
            validate_case(case)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid case on line {line}: {exc}") from None
        cases.append(case)
    need(cases and len({c["id"] for c in cases}) == len(cases), "Supply nonempty cases with unique IDs")
    return cases


def execute(cases, config, out, count, basis, offline=False, transport=None, demo=False, rubrics=None):
    with run_lock(out):
        plan = {"version": VERSION, "demo": demo, "input_sha256": digest(cases), "tokenizer": basis,
                "supplied_rubric_sha256": digest(rubrics) if rubrics is not None else None,
                "settings": {k: config[k] for k in ("decision_mode", "max_tokens", "timeout_seconds", "validation_retries")},
                "models": {r: {"id": v["id"], "options": v.get("options", {}),
                               "endpoint_sha256": digest(v["base_url"].rstrip("/"))}
                           for r, v in config["models"].items()}}
        path = out / "plan.json"
        if path.exists():
            need(read(path) == plan, "Run settings or input changed; choose a new output directory")
        else:
            need(not offline, "Offline replay needs an existing run")
            save(path, plan)
        args = {} if transport is None else {"transport": transport}
        client = Client(config, out, offline=offline, **args)
        rows, audits, frozen_rubrics = evaluate(cases, client, count, basis, rubrics)
        # A replay cannot replace original artifacts if the validated cache is incomplete.
        if offline:
            old = read(out / "scores.json")
            need(old == rows, "Replay differs from saved scores; original outputs preserved")
            print(f"Offline replay matched {len(rows)} score rows")
        else:
            export(out, rows, audits, frozen_rubrics, plan)
        n = sum(r["quality_100"] is not None for r in rows)
        print(f"{n}/{len(rows)} quality scores. Results: {out / 'scores.csv'}")
        return 0 if n == len(rows) else 2


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m tracewitness")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("run", "replay", "check"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--input", type=Path, required=True)
        if name != "check":
            cmd.add_argument("--config", type=Path, required=True)
            cmd.add_argument("--out", type=Path, required=True)
            cmd.add_argument("--rubrics", type=Path, help="Reuse a previously exported rubrics.json")
    demo = sub.add_parser("demo")
    demo.add_argument("--out", type=Path, default=Path("runs/demo"))
    args = p.parse_args(argv)
    if args.command == "demo":
        from .demo import run
        return run(args.out)
    cases = load_cases(args.input)
    if args.command == "check":
        print(f"Validated {len(cases)} executions and {sum(len(c['candidates']) for c in cases)} candidates")
        return 0
    offline = args.command == "replay"
    config = settings(read(args.config), offline)
    count, basis = token_counter(config["tokenizer"], args.config.parent)
    return execute(cases, config, args.out, count, basis, offline,
                   rubrics=read(args.rubrics) if args.rubrics else None)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, ValueError, TypeError, ImportError) as exc:
        sys.exit("TraceWitness: " + str(exc))
