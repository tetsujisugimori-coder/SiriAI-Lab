import copy
import hashlib
import unittest
from pathlib import Path

from jsonschema import ValidationError
from validate_catalog import ROOT, load, validate, unique_object

SCHEMA = load(ROOT / "catalog/catalog.schema.json")
CATALOG = load(ROOT / "catalog/cards.json")


class Contract(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(validate(CATALOG, SCHEMA), (16, 13))

    def mutate(self, f):
        data = copy.deepcopy(CATALOG)
        f(data, data["cards"][1])
        with self.assertRaises((ValueError, ValidationError)):
            validate(data, SCHEMA)

    def test_missing_required(self):
        self.mutate(lambda d, c: c.pop("conditions"))

    def test_duplicate_card(self):
        self.mutate(lambda d, c: d["cards"].append(c))

    def test_duplicate_source(self):
        self.mutate(lambda d, c: d["sources"].append(d["sources"][0]))

    def test_duplicate_raw_json_key(self):
        with self.assertRaises(ValueError):
            unique_object([("id", "1"), ("id", "2")])

    def test_unresolved_related(self):
        self.mutate(lambda d, c: c["related"].append("CARD-MISSING"))

    def test_unresolved_source(self):
        self.mutate(lambda d, c: c["sourceRefs"].append("MISSING"))

    def test_benchmark_index_drift(self):
        self.mutate(lambda d, c: d["benchmarkIndex"]["BM-02"].append("CARD-SIRI-03"))

    def test_not_run_falsely_passes(self):
        self.mutate(lambda d, c: c["observations"][0].update(verdict="PASS"))

    def test_not_run_falsely_has_trial_count(self):
        self.mutate(lambda d, c: c["observations"][0].update(trials=3))

    def test_not_run_is_not_nonoffered(self):
        self.mutate(lambda d, c: c.update(availability="NOT_OFFERED"))
        # Orthogonal fields: an unexecuted test must not confirm local availability.
        self.mutate(lambda d, c: c.update(availability="CONFIRMED_IN_SCOPE"))

    def test_official_cannot_turn_into_execution(self):
        self.mutate(lambda d, c: c["observations"][0].update(
            trials=1, executed=True, verdict="PASS", evidenceRefs=["APPLE-AI"]))

    def test_initiator_not_executor(self):
        self.mutate(lambda d, c: c["route"].update(executor=c["route"]["initiator"]))

    def test_owner_report_cannot_certify_routing(self):
        self.mutate(lambda d, c: c["route"].update(
            attribution="OBSERVED", executor="external", evidenceRefs=["CHAT-BROWSER"]))

    def test_unrelated_historical_result_cannot_prove_pass(self):
        self.mutate(lambda d, c: c["observations"][0].update(
            trials=1, executed=True, verdict="PASS", evidenceRefs=["BACKLOG"]))

    def test_readiness_source_cannot_prove_run_for_different_bm(self):
        self.mutate(lambda d, c: c["observations"][0].update(
            trials=1, executed=True, verdict="PASS", evidenceRefs=["AB"]))

    def test_raw_bare_pass_for_not_run(self):
        self.mutate(lambda d, c: c["observations"][0].update(sourceVerdict="PASS"))

    def test_unrelated_official_cannot_certify_routing(self):
        self.mutate(lambda d, c: c["route"].update(
            attribution="DOCUMENTED", executor="external", evidenceRefs=["APPLE-NOTES"]))

    def test_doc_presence_does_not_prove_nonoffering(self):
        data = copy.deepcopy(CATALOG)
        data["cards"][-1]["availability"] = "NOT_OFFERED"
        with self.assertRaises(ValueError):
            validate(data, SCHEMA)

    def test_invalid_source_url(self):
        self.mutate(lambda d, c: d["sources"][0].update(uri="file:///private"))

    def test_protected_benchmark_spec(self):
        path = ROOT / "benchmarks/phase-01.md"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), "f7770018f2c0f0f07890dc1c8f676f2015158bac9b74adfcc35f5376f278189c")
        rows = [row for row in path.read_text().splitlines() if row.startswith("| NC-")]
        self.assertEqual([r.split("|")[1].strip() for r in rows],
                         [f"NC-{i:02}" for i in range(1, 14)])
        # Exact baseline digest covers each oracle and both denominator rules.

    def test_blank_sheets(self):
        for n, axes in {"02":1,"06":2,"07":3,"08":1,"09":1,"10":2}.items():
            sheet = (ROOT / "benchmarks/stage-2c-forms" / f"BM-{n}.md").read_text()
            for i in range(1,4):
                self.assertEqual(sheet.count(f"## BM{n}-T{i:02}"),1)
            self.assertEqual(sheet.count("それぞれ NOT_RUN"),3)
            self.assertNotIn("それぞれ PASS",sheet)
