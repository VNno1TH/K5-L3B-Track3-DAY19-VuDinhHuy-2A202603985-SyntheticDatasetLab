"""Generate, verify, and filter synthetic SQL dataset for LAB 19."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from src.agent import LLMClientAdapter, StochasticSQLAgent
from src.sql_env import SQLSynthesisEnv, TASKS
from src.verifier import verify_submission


def run_generation(
    episodes: int,
    base_seed: int,
    provider: str,
    model: str,
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    accepted_path = out_dir / "dataset_accepted.jsonl"
    rejected_path = out_dir / "dataset_rejected.jsonl"
    summary_path = out_dir / "summary.json"

    if provider == "baseline":
        agent: Any = StochasticSQLAgent(rng_seed=base_seed)
    else:
        agent = LLMClientAdapter(provider=provider, model=model)

    accepted_records: list[dict[str, Any]] = []
    rejected_records: list[dict[str, Any]] = []
    per_task: dict[str, dict[str, int]] = {
        t.task_id: {"generated": 0, "accepted": 0, "rejected": 0} for t in TASKS
    }
    rejection_reasons: Counter[str] = Counter()

    env = SQLSynthesisEnv()
    try:
        for ep in range(episodes):
            seed = base_seed + ep
            task_idx = ep % len(TASKS)
            init_obs = env.reset(seed=seed, task_index=task_idx)
            agent_meta = agent.run_episode(env, ep)
            v_res = verify_submission(env, env.submitted_sql, check_perturbed_seeds=True)

            record = {
                "episode_id": ep,
                "seed": seed,
                "task_id": init_obs["task_id"],
                "question": init_obs["question"],
                "submitted_sql": env.submitted_sql,
                "reference_sql": env.task.reference_sql,
                "steps_taken": env.steps_taken,
                "trajectory": env.trajectory,
                "agent": agent_meta,
                "verified": v_res.passed,
                "verify_reason": v_res.reason,
            }

            per_task[init_obs["task_id"]]["generated"] += 1
            if v_res.passed:
                accepted_records.append(record)
                per_task[init_obs["task_id"]]["accepted"] += 1
            else:
                rejected_records.append(record)
                per_task[init_obs["task_id"]]["rejected"] += 1
                short_reason = v_res.reason.split(":")[0].split(" (seed=")[0]
                rejection_reasons[short_reason] += 1
    finally:
        env.close()

    with accepted_path.open("w", encoding="utf-8") as f:
        for rec in accepted_records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    with rejected_path.open("w", encoding="utf-8") as f:
        for rec in rejected_records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    summary = {
        "provider": provider,
        "model": model if provider != "baseline" else "stochastic_baseline_v1",
        "base_seed": base_seed,
        "total_generated": episodes,
        "accepted_count": len(accepted_records),
        "rejected_count": len(rejected_records),
        "pass_rate": round(len(accepted_records) / episodes, 4) if episodes else 0.0,
        "per_task": per_task,
        "rejection_reason_counts": dict(rejection_reasons),
        "reproduce_command": (
            f"python3 -m src.generate_dataset --episodes {episodes} "
            f"--seed {base_seed} --provider {provider}"
        ),
    }
    summary_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate and filter LAB 19 SQL dataset.")
    parser.add_argument("--episodes", type=int, default=120)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--provider",
        choices=["baseline", "ollama", "openai"],
        default="baseline",
    )
    parser.add_argument("--model", type=str, default="qwen2.5-coder:3b")
    parser.add_argument("--out-dir", type=Path, default=Path("data"))
    args = parser.parse_args()

    summary = run_generation(
        episodes=args.episodes,
        base_seed=args.seed,
        provider=args.provider,
        model=args.model,
        out_dir=args.out_dir,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
