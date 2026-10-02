"""Native Windows command line for archived geospatial change data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .core import inventory, load_config, prepare


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(Path(__file__).with_name("config.example.json")))
    command = parser.add_subparsers(dest="command", required=True)
    command.add_parser("inventory")
    command.add_parser("prepare")
    train_parser = command.add_parser("train")
    train_parser.add_argument("--epochs", type=int, default=50)
    train_parser.add_argument("--batch-size", type=int, default=2)
    train_parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    train_parser.add_argument("--learning-rate", type=float, default=.001)
    train_parser.add_argument("--weight-decay", type=float, default=.0001)
    train_parser.add_argument("--pos-weight", type=float, default=1)
    train_parser.add_argument("--base-channels", type=int, default=16)
    train_parser.add_argument("--seed", type=int, default=42)
    train_parser.add_argument("--threshold-start", type=float, default=.2)
    train_parser.add_argument("--threshold-end", type=float, default=.8)
    train_parser.add_argument("--threshold-step", type=float, default=.05)
    inference_parser = command.add_parser("infer")
    inference_parser.add_argument("--checkpoint")
    inference_parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    inference_parser.add_argument("--threshold-override", type=float)
    post_parser = command.add_parser("postprocess")
    post_parser.add_argument("--minimum-area-m2", type=float, default=900)
    post_parser.add_argument("--opening", action="store_true")
    post_parser.add_argument("--closing", action="store_true")
    args = parser.parse_args()
    config = load_config(args.config)
    output = Path(config["output_dir"])
    manifest = output / "manifest.csv"
    if args.command == "inventory":
        rows = inventory(config)
        print(json.dumps({"candidate_pairs": len(rows), "valid_pairs": sum(row["status"] == "valid" for row in rows),
                          "issues": {status: sum(row["status"] == status for row in rows) for status in sorted({row["status"] for row in rows})}}))
    elif args.command == "prepare":
        rows = prepare(config)
        print(json.dumps({"prepared_tiles": len(rows), "manifest": str(manifest),
                          "registration": {status: sum(row["registration_status"] == status for row in rows) for status in sorted({row["registration_status"] for row in rows})}}))
    elif args.command == "train":
        from .train import train
        if args.threshold_step <= 0 or args.threshold_end < args.threshold_start or args.learning_rate <= 0 or args.pos_weight <= 0:
            parser.error("Invalid threshold range, learning rate, or positive-class weight")
        thresholds = tuple(round(args.threshold_start + index * args.threshold_step, 6)
                           for index in range(int((args.threshold_end - args.threshold_start) / args.threshold_step + 1e-8) + 1))
        print(json.dumps(train(manifest, output / "checkpoints", epochs=args.epochs, batch_size=args.batch_size,
                               lr=args.learning_rate, weight_decay=args.weight_decay, pos_weight=args.pos_weight,
                               base_channels=args.base_channels, seed=args.seed, device=args.device,
                               thresholds=thresholds), indent=2))
    elif args.command == "infer":
        from .infer import infer
        checkpoint = Path(args.checkpoint) if args.checkpoint else output / "checkpoints" / "best.pt"
        print(json.dumps(infer(manifest, checkpoint, output / "inference", tile=config["tile_size"], stride=config["stride"],
                               threshold_override=args.threshold_override, device=args.device), indent=2))
    elif args.command == "postprocess":
        from .postprocess import candidates
        print(json.dumps(candidates(manifest, output / "inference", output / "outputs", minimum_area_m2=args.minimum_area_m2,
                                    opening=args.opening, closing=args.closing), indent=2))


if __name__ == "__main__":
    main()
