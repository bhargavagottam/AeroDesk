"""Download the chosen faster-whisper model without PowerShell inline quoting."""
import argparse
from pathlib import Path

from huggingface_hub import snapshot_download


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=("base.en", "small.en", "base", "small"))
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    snapshot_download(
        repo_id=f"Systran/faster-whisper-{args.model}",
        local_dir=str(args.destination),
    )
    for name in ("model.bin", "config.json"):
        if not (args.destination / name).is_file():
            raise RuntimeError(f"Whisper download is incomplete: {name} is missing.")


if __name__ == "__main__":
    main()
