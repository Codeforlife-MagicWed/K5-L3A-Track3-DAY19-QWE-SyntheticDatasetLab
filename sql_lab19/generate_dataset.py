"""
LAB 19 - Generate & Filter Synthetic SQL Dataset using Gemini.

Usage:
  1) Set your Gemini API key:
       $env:GEMINI_API_KEY="YOUR_KEY"
  2) Run a small pilot first (10 tasks x 3 rollouts = 30 runs):
       python generate_dataset.py --num-tasks 10 --rollouts 3
  3) Run full generation (e.g. 24 tasks x 4 rollouts = 96 runs):
       python generate_dataset.py --num-tasks 24 --rollouts 4
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

from google import genai
from google.genai import types

from env_sql import reset, verify


def load_dotenv(env_path: Path) -> None:
    """Load key=value pairs from .env into os.environ if not already set."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val


def call_gemini(client: genai.Client, model: str, prompt: str, temperature: float) -> str:
    """Call Gemini with rate-limit-aware retry."""
    for attempt in range(5):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=temperature,
                    max_output_tokens=512,
                ),
            )
            return resp.text or ""
        except Exception as exc:
            err_str = str(exc)
            is_retryable = any(
                k in err_str
                for k in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "500", "INTERNAL")
            )
            if not is_retryable:
                print(f"    [API error - not retrying] {err_str[:300]}", file=sys.stderr)
                sys.exit(1)
            m = re.search(r"retry in (\d+(?:\.\d+)?)s", err_str, flags=re.IGNORECASE)
            if m:
                wait_s = int(float(m.group(1))) + 2
            else:
                wait_s = min(65, 2 ** (attempt + 2))
            print(f"    [API rate limit {attempt + 1}/5] sleeping {wait_s}s | {err_str[:160]}", file=sys.stderr)
            time.sleep(wait_s)
    return ""


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate and verify synthetic SQL dataset with Gemini")
    parser.add_argument("--model", default="gemini-3.5-flash-lite", help="Gemini model name")
    parser.add_argument("--list-models", action="store_true", help="List available Gemini models for your API key and exit")
    parser.add_argument("--num-tasks", type=int, default=10, help="Number of task seeds (0..num-tasks-1)")
    parser.add_argument("--rollouts", type=int, default=3, help="Number of rollouts k per task")
    parser.add_argument("--temperature", type=float, default=0.7, help="Sampling temperature")
    parser.add_argument("--out-dir", default="data", help="Output directory for dataset files")
    parser.add_argument("--delay", type=float, default=4.2, help="Delay (seconds) between API calls (default 4.2s to stay under 15 RPM free tier)")
    args = parser.parse_args()

    load_dotenv(Path(__file__).resolve().parent / ".env")

    if not os.environ.get("GEMINI_API_KEY"):
        print("ERROR: GEMINI_API_KEY is not set in environment or .env file.", file=sys.stderr)
        print("Open .env and set: GEMINI_API_KEY=your-api-key", file=sys.stderr)
        sys.exit(1)

    client = genai.Client()
    if args.list_models:
        for m in client.models.list():
            print(m.name)
        return
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    accepted: list[dict] = []
    rejected: list[dict] = []
    fail_reasons: Counter[str] = Counter()

    tasks_all_pass = 0
    tasks_all_fail = 0
    tasks_mixed = 0

    total_runs = args.num_tasks * args.rollouts
    print(f"Running model={args.model} | tasks={args.num_tasks} | rollouts={args.rollouts} | total={total_runs}")

    for seed in range(args.num_tasks):
        env = reset(seed)
        prompt = env["prompt"]
        task = env["task"]
        env["conn"].close()

        pass_count = 0
        for r in range(args.rollouts):
            raw_output = call_gemini(client, args.model, prompt, args.temperature)
            res = verify(seed, raw_output)

            record = {
                "seed": seed,
                "rollout": r,
                "task_id": task.task_id,
                "difficulty": task.difficulty,
                "model": args.model,
                "temperature": args.temperature,
                "question": task.question,
                "prompt": prompt,
                "raw_output": raw_output,
                "passed": res["passed"],
                "reason": res["reason"],
            }

            if res["passed"]:
                pass_count += 1
                record["sql"] = res["extracted_sql"]
                record["num_rows"] = res["num_rows"]
                accepted.append(record)
            else:
                fail_reasons[res["reason"]] += 1
                rejected.append(record)

            if args.delay > 0:
                time.sleep(args.delay)

        if pass_count == args.rollouts:
            tasks_all_pass += 1
        elif pass_count == 0:
            tasks_all_fail += 1
        else:
            tasks_mixed += 1

        print(f"  seed={seed:02d} ({task.task_id:24s} | {task.difficulty:6s}): {pass_count}/{args.rollouts} PASS")

    with (out_dir / "accepted.jsonl").open("w", encoding="utf-8") as f:
        for row in accepted:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    with (out_dir / "rejected.jsonl").open("w", encoding="utf-8") as f:
        for row in rejected:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    summary = {
        "model": args.model,
        "temperature": args.temperature,
        "num_tasks": args.num_tasks,
        "rollouts_per_task": args.rollouts,
        "total_runs": total_runs,
        "total_pass": len(accepted),
        "total_fail": len(rejected),
        "pass_rate": round(len(accepted) / total_runs, 4) if total_runs else 0.0,
        "tasks_all_pass": tasks_all_pass,
        "tasks_all_fail": tasks_all_fail,
        "tasks_mixed_pass_fail": tasks_mixed,
        "fail_reasons": dict(fail_reasons),
    }

    with (out_dir / "summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"\nSaved to {out_dir.resolve()}")


if __name__ == "__main__":
    main()
