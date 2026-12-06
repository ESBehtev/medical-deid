"""Fine-tune the Russian PERSON detector on Meddies training documents."""

import argparse
import hashlib
import json
import random
from pathlib import Path

import spacy
from spacy.training import Example
from spacy.util import fix_random_seed, minibatch

from modeling.meddies import records


def train(args):
    fix_random_seed(args.seed)
    rng = random.Random(args.seed)
    nlp = spacy.load(args.base_model)
    examples = []
    skipped = 0
    pool = list(records(args.input))
    rng.shuffle(pool)
    for _, text, entities in pool:
        doc = nlp.make_doc(text)
        spans = [
            doc.char_span(entity.start, entity.end, label="PER")
            for entity in sorted(entities)
            if entity.type == "PERSON"
        ]
        if any(
            span is None or span[0].is_space or span[-1].is_space for span in spans
        ) or any(left.end > right.start for left, right in zip(spans, spans[1:])):
            skipped += 1
            continue
        examples.append(
            Example.from_dict(
                doc,
                {
                    "entities": [
                        (span.start_char, span.end_char, span.label_) for span in spans
                    ]
                },
            )
        )
        if len(examples) >= args.limit:
            break
    if not examples:
        raise ValueError("No usable training examples")
    losses = []
    with nlp.select_pipes(enable=["tok2vec", "ner"]):
        optimizer = nlp.resume_training()
        for _ in range(args.epochs):
            rng.shuffle(examples)
            epoch_loss = {}
            for batch in minibatch(examples, size=8):
                nlp.update(batch, sgd=optimizer, drop=0.1, losses=epoch_loss)
            losses.append({name: float(value) for name, value in epoch_loss.items()})
        nlp.meta["version"] = "0.1.0"
        nlp.to_disk(args.output)
    metadata = {
        "base_model": args.base_model,
        "seed": args.seed,
        "epochs": args.epochs,
        "limit": args.limit,
        "documents": len(examples),
        "invalid_training_spans": skipped,
        "input_sha256": hashlib.sha256(args.input.read_bytes()).hexdigest(),
        "losses": losses,
        "spacy": spacy.__version__,
    }
    (args.output / "experiment.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(json.dumps(metadata, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-model", default="ru_core_news_sm")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--limit", type=int, default=800)
    args = parser.parse_args()
    if args.epochs < 1 or args.limit < 1:
        parser.error("--epochs and --limit must be positive")
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("--output must be an empty or new directory")
    manifest_path = args.input.with_name("manifest.json")
    if args.input.name != "train.jsonl" or not manifest_path.is_file():
        parser.error("--input must point to prepared train.jsonl next to manifest.json")
    train(args)


if __name__ == "__main__":
    main()
