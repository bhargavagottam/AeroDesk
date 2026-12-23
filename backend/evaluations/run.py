"""Run synthetic local routing evaluations; optional LangSmith dataset upload."""
import argparse
import json
from pathlib import Path
from aerodesk.agent_models import TaskRequest
from aerodesk.graph import local_decision


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--upload", action="store_true", help="Upload only synthetic cases to LangSmith")
    args = p.parse_args()
    cases = json.loads(Path(__file__).with_name("cases.json").read_text())
    failures = []
    for case in cases:
        result = local_decision(TaskRequest(prompt=case["prompt"], mode=case["mode"]))
        actual = result.kind if result else None
        if actual != case["expected"]:
            failures.append(case)
    print(f"Routing evaluation: {len(cases)-len(failures)}/{len(cases)} passed")
    if failures:
        raise SystemExit(1)
    if args.upload:
        from langsmith import Client
        client = Client()
        name = "aerodesk-synthetic-routing-v1"
        dataset = client.read_dataset(dataset_name=name) if client.has_dataset(dataset_name=name) else client.create_dataset(name, description="Synthetic AeroDesk routing cases; no user screen data.")
        client.create_examples(
            inputs=[{"prompt":c["prompt"],"mode":c["mode"]} for c in cases],
            outputs=[{"expected":c["expected"]} for c in cases],
            dataset_id=dataset.id
        )
        print("Synthetic cases uploaded; repeated uploads may create duplicates.")


if __name__ == "__main__":
    main()
