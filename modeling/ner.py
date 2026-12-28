"""Russian NER for PERSON. All other categories use the B0 rules."""

from modeling.baseline import Entity, detect


def load_detector(model, *, require_release=False, expected_version=None):
    import spacy

    from pathlib import Path

    release_path = Path(model) / "release.json"
    release = None
    if release_path.is_file():
        from modeling.release import verify

        release = verify(Path(model))
        if expected_version and release["version"] != expected_version:
            raise ValueError("Unexpected release version")
    elif require_release or expected_version:
        raise ValueError("Missing release.json")
    nlp = spacy.load(
        model,
        exclude=[
            "tagger",
            "morphologizer",
            "parser",
            "attribute_ruler",
            "lemmatizer",
            "senter",
        ],
    )
    if "ner" not in nlp.pipe_names or "PER" not in nlp.get_pipe("ner").labels:
        raise ValueError(f"{model} does not provide the PER label")

    def detect_with_ner(text):
        names = [
            Entity(span.start_char, span.end_char, "PERSON")
            for span in nlp(text).ents
            if span.label_ == "PER"
        ]
        return sorted(names + [span for span in detect(text) if span.type != "PERSON"])

    return detect_with_ner, {
        "name": model,
        "version": release["version"] if release else nlp.meta["version"],
        "spacy": spacy.__version__,
    }
