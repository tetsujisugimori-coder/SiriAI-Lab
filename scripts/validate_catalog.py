"""Validate the proposed public catalog, not product performance."""
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
EXECUTION_KINDS = {"OWNER_REPORT", "EXPLORATORY", "CONTROLLED", "INDEPENDENT", "HISTORICAL_SUMMARY"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique_object)


def validate(catalog, schema):
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(catalog)
    cards = {c["id"]: c for c in catalog["cards"]}
    sources = {s["id"]: s for s in catalog["sources"]}
    if len(cards) != len(catalog["cards"]) or len(sources) != len(catalog["sources"]):
        raise ValueError("duplicate card or source ID")
    for source in sources.values():
        url = urlsplit(source["uri"])
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError("sources must be public-reference HTTPS URLs, without userinfo")
        if set(source["assertions"]) - cards.keys():
            raise ValueError("assertion scope refers to a missing card")
    feature_names = {}
    actual = {b: [] for b in catalog["benchmarkIndex"]}
    for card in cards.values():
        def require_sources(refs, purpose=None):
            if not set(refs) <= sources.keys():
                raise ValueError(f"{card['id']}: unresolved evidence")
            for ref in refs:
                if card["id"] not in sources[ref]["assertions"]:
                    raise ValueError(f"{card['id']}: out-of-scope evidence")
            return {sources[r]["kind"] for r in refs if purpose is None
                    or purpose in sources[r]["assertions"][card["id"]]}

        if feature_names.setdefault(card["featureId"], card["commonName"]) != card["commonName"]:
            raise ValueError("one shared feature ID must have one common name")
        if set(card["related"]) - (cards.keys() - {card["id"]}):
            raise ValueError("missing related card or self-reference")
        for bid in card["benchmarkIds"]:
            actual[bid].append(card["id"])
        kinds = require_sources(card["sourceRefs"])
        if card["availability"] == "NOT_OFFERED" and "OFFICIAL" not in require_sources(card["sourceRefs"], "NON_OFFERING"):
            raise ValueError("non-offering needs affirmative official evidence")
        if card["existence"] == "DOCUMENTED" and "OFFICIAL" not in kinds:
            raise ValueError("documented existence needs official evidence")
        if card["existence"] == "OBSERVED" and not require_sources(card["sourceRefs"], "EXECUTION") & EXECUTION_KINDS:
            raise ValueError("observed existence needs historical observation evidence")
        for item in card["observations"]:
            kinds = require_sources(item["evidenceRefs"], "EXECUTION")
            if (not item["executed"] and item["sourceVerdict"].strip().upper() in
                {"PASS", "PARTIAL", "FAIL", "FAILED", "PASSED"}):
                raise ValueError("bare historical outcome cannot relabel an unstarted observation")
            if item["executed"] and not kinds & EXECUTION_KINDS:
                raise ValueError("official documentation/self-description cannot prove a run")
        route = card["route"]
        kinds = require_sources(route["evidenceRefs"], "ROUTING")
        if route["attribution"] == "DOCUMENTED" and "OFFICIAL" not in kinds:
            raise ValueError("documented routing needs official source")
        if route["attribution"] == "OBSERVED" and not kinds & {"CONTROLLED", "INDEPENDENT"}:
            raise ValueError("routing requires direct controlled or independently matched evidence")
        if card["availability"] == "CONFIRMED_IN_SCOPE" and (
            not require_sources(card["sourceRefs"], "AVAILABILITY") & EXECUTION_KINDS
            or not any(o["executed"] and o["verdict"] == "PASS" for o in card["observations"])
        ):
            raise ValueError("availability cannot be confirmed by an unexecuted trial")
    if {k: sorted(v) for k, v in actual.items()} != {k: sorted(v) for k, v in catalog["benchmarkIndex"].items()}:
        raise ValueError("benchmark index diverges from card references")
    return len(cards), len(sources)


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "catalog/cards.json"
    print("PASS: %d cards, %d sources" % validate(load(path), load(ROOT / "catalog/catalog.schema.json")))
