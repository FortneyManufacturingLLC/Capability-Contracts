import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import capability_contracts as cc


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8-sig"))


def schema_accepts(value, schema, root):
    """Exercise the JSON Schema vocabulary used in this distribution, dependency-free."""
    if "$ref" in schema:
        target = root
        for key in schema["$ref"].removeprefix("#/").split("/"):
            target = target[key]
        return schema_accepts(value, target, root)
    if "oneOf" in schema and sum(schema_accepts(value, s, root) for s in schema["oneOf"]) != 1:
        return False
    if not all(schema_accepts(value, s, root) for s in schema.get("allOf", [])):
        return False
    if "if" in schema and schema_accepts(value, schema["if"], root):
        if not schema_accepts(value, schema.get("then", {}), root):
            return False
    types = {"object": isinstance(value, dict), "array": isinstance(value, list),
             "string": isinstance(value, str), "number": cc._number(value),
             "integer": type(value) is int, "null": value is None, "boolean": type(value) is bool}
    expected = schema.get("type", list(types))
    if isinstance(expected, str):
        expected = [expected]
    if not any(types[t] for t in expected):
        return False
    if "const" in schema and value != schema["const"] or "enum" in schema and value not in schema["enum"]:
        return False
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        return False
    if cc._number(value) and value < schema.get("minimum", -float("inf")):
        return False
    if isinstance(value, dict):
        if any(k not in value for k in schema.get("required", [])):
            return False
        props = schema.get("properties", {})
        for key, item in value.items():
            rule = props.get(key, schema.get("additionalProperties", {}))
            if rule is False or not schema_accepts(item, rule, root):
                return False
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", float("inf")):
            return False
        if schema.get("uniqueItems") and len({json.dumps(v, sort_keys=True) for v in value}) != len(value):
            return False
        prefix = schema.get("prefixItems", [])
        for index, item in enumerate(value):
            rule = prefix[index] if index < len(prefix) else schema.get("items", {})
            if rule is False or not schema_accepts(item, rule, root):
                return False
    return True


class ContractsTests(unittest.TestCase):
    def setUp(self):
        self.registry = cc.load_registry(ROOT / "data/capabilities.json")
        self.provider = read("examples/illustrative-gps-provider.json")
        self.consumer = read("examples/illustrative-guidance-consumer.json")

    def match(self, profile="uart-mode"):
        return cc.match_profiles(self.provider, profile, self.consumer, "guidance", self.registry)

    def test_examples_and_schemas(self):
        for name, value in (("capability-registry", self.registry), ("capability-contract", self.provider), ("capability-contract", self.consumer)):
            schema = read("schemas/" + name + ".schema.json")
            self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
            self.assertTrue(schema_accepts(value, schema, schema))
            self.assertFalse(schema_accepts({}, schema, schema))
        for contract in (self.provider, self.consumer):
            self.assertTrue(cc.validate_contract(contract, self.registry)["valid"])

    def test_profile_scoping_and_units(self):
        result = self.match()
        self.assertEqual(result["status"], "requires-configuration")
        self.assertEqual(result["evidence_status"], "illustrative")
        self.assertEqual(self.match("i2c-mode")["status"], "incompatible")
        # Removing the explicit transport requirement cannot import UART message fields or rates.
        self.consumer["requests"][0]["attributes"] = {"data_fields": ["position"]}
        self.assertEqual(self.match("i2c-mode")["status"], "incompatible")

    def test_guarantee_and_configurable_ranges(self):
        rate = self.provider["offers"][0]["metrics"][0]
        rate["mode"] = "guaranteed"
        self.assertEqual(self.match()["status"], "incompatible")
        rate["minimum"] = 5
        self.assertEqual(self.match()["status"], "satisfied")

    def test_unknown_and_missing_evidence(self):
        self.provider["operating_profiles"][0]["evidence_status"] = "unknown"
        self.assertEqual(self.match()["status"], "unknown")
        self.provider["operating_profiles"][0]["evidence_status"] = "illustrative"
        self.provider["offers"][0]["metrics"][0]["minimum"] = None
        self.assertEqual(self.match()["status"], "unknown")
        self.assertEqual(self.match("absent")["status"], "unknown")

    def test_source_reviewed_metric_requires_its_evidence(self):
        for contract in (self.provider, self.consumer):
            for record in contract["offers"] + contract["requests"] + contract["operating_profiles"]:
                record.update(evidence_status="source-reviewed", source_ids=["fixture"])
        self.assertEqual(self.match()["status"], "unknown")
        for claim in self.provider["offers"] + self.consumer["requests"]:
            for metric in claim["metrics"]:
                metric["source_ids"] = ["fixture"]
        self.assertEqual(self.match()["status"], "requires-configuration")

    def test_claims_cannot_supply_each_others_metrics(self):
        second = copy.deepcopy(self.provider["offers"][0])
        second["id"] = "separate-navigation"
        self.provider["offers"].append(second)
        self.provider["operating_profiles"][0]["offer_ids"].append(second["id"])
        self.provider["offers"][0]["metrics"] = [self.provider["offers"][0]["metrics"][0]]
        second["metrics"] = [second["metrics"][1]]
        self.assertEqual(self.match()["status"], "unknown")

    def test_duplicate_ids_and_invalid_budgets(self):
        duplicate = copy.deepcopy(self.provider["offers"][0])
        self.provider["offers"].append(duplicate)
        self.assertFalse(cc.validate_contract(self.provider, self.registry)["valid"])
        self.provider["offers"].pop()
        self.provider["constraints"]["shared_resources"][0]["usage"]["uart-mode"] = -1
        self.assertFalse(cc.validate_contract(self.provider, self.registry)["valid"])

    def test_joint_configurable_offer_use_is_unknown(self):
        first = self.consumer["requests"][0]
        first["metrics"] = [dict(first["metrics"][0], minimum=1, maximum=2)]
        second = copy.deepcopy(first)
        second["id"] = "second-navigation"
        second["metrics"][0].update(minimum=9, maximum=10)
        self.consumer["requests"].append(second)
        self.consumer["operating_profiles"][0]["request_ids"].append(second["id"])
        self.assertEqual(self.match()["status"], "unknown")
        self.assertTrue(all("joint allocation" in " ".join(m["reasons"]) for m in self.match()["matches"]))

    def test_unused_offer_evidence_is_excluded(self):
        self.provider["offers"][2]["evidence_status"] = "unknown"
        result = self.match()
        self.assertEqual(result["status"], "requires-configuration")
        self.assertEqual(result["evidence_status"], "illustrative")

    def test_canonical_metric_dimensions_and_signed_quantities(self):
        metric = self.provider["offers"][0]["metrics"][0]
        metric.update(unit="A", minimum=1, maximum=10)
        self.assertFalse(cc.validate_contract(self.provider, self.registry)["valid"])
        metric.update(name="voltage_range", unit="V", minimum=-10, maximum=10)
        self.assertTrue(cc.validate_contract(self.provider, self.registry)["valid"])
        metric.update(name="angle", unit="deg", minimum=-180, maximum=180)
        self.assertTrue(cc.validate_contract(self.provider, self.registry)["valid"])
        metric.update(name="custom_rate", unit="Hz", minimum=-1, maximum=10)
        self.assertFalse(cc.validate_contract(self.provider, self.registry)["valid"])
        metric.update(name="update_rate", unit="Hz", minimum=1)
        self.registry["metric_definitions"][0]["dimension"] = "current"
        self.assertFalse(cc.validate_registry(self.registry)["valid"])

    def test_legacy_parameters_pending(self):
        self.provider["offers"][0]["parameters"] = [dict(name="supply_voltage", value=5, unit="V", kind="nominal", conditions="", source_ids=["fixture"])]
        self.assertEqual(self.match()["status"], "unknown")

    def test_selection(self):
        self.assertEqual(cc.validate_selection(self.provider, ["uart-mode", "i2c-mode"])["status"], "invalid")
        self.assertEqual(cc.validate_selection(self.provider, ["uart-mode", "diagnostics"])["status"], "invalid")
        self.assertEqual(cc.validate_selection(self.provider, ["i2c-mode", "diagnostics"])["status"], "valid")
        self.assertEqual(cc.validate_selection(self.provider, ["absent"])["status"], "invalid")
        self.assertEqual(cc.validate_selection(self.provider, ["uart-mode", "uart-mode"])["status"], "invalid")

    def test_conversion(self):
        def metric(lo, hi, unit):
            return dict(minimum=lo, maximum=hi, unit=unit, mode="guaranteed")
        self.assertEqual(cc._metric_match(metric(0, 100, "mA"), metric(None, .1, "A"))[0], "satisfied")
        self.assertEqual(cc._metric_match(metric(0, 80, "ms"), metric(None, .1, "s"))[0], "satisfied")
        self.assertEqual(cc._metric_match(metric(0, 80, "Hz"), metric(None, .1, "s"))[0], "incompatible")

    def test_decimal_metric_boundaries(self):
        def metric(unit, lo, hi, mode="guaranteed"):
            return dict(unit=unit, minimum=lo, maximum=hi, mode=mode)

        for unit, value, base, converted in [
            ("ms", 9, "s", .009),
            ("mV", -9, "V", -.009),
            ("us", 9, "ms", .009),
            ("kHz", 1.001, "Hz", 1001),
            ("deg", 180, "rad", 3.141592653589793),
        ]:
            a = metric(unit, value, value)
            b = metric(base, converted, converted)
            with self.subTest(unit=unit, base=base):
                self.assertEqual(cc._metric_match(a, b)[0], "satisfied")
                self.assertEqual(cc._metric_match(b, a)[0], "satisfied")

        point = metric("ms", 9, 9)
        for upper, expected in [(.009, "satisfied"), (.008999999999999998, "incompatible")]:
            self.assertEqual(cc._metric_match(point, metric("s", None, upper))[0], expected)
        adjustable = metric("ms", 9, 10, "configurable")
        self.assertEqual(cc._metric_match(adjustable, metric("s", 0, .009))[0], "requires-configuration")

    def test_invalid_metrics_references_and_evidence(self):
        for bound in (-1, float("nan"), float("inf"), True):
            invalid = copy.deepcopy(self.provider)
            invalid["offers"][0]["metrics"][0]["minimum"] = bound
            self.assertFalse(cc.validate_contract(invalid, self.registry)["valid"])
        invalid = copy.deepcopy(self.provider)
        invalid["offers"][0]["metrics"][0]["minimum"] = 20
        self.assertFalse(cc.validate_contract(invalid, self.registry)["valid"])
        self.provider["operating_profiles"][0]["offer_ids"].append("absent")
        self.assertFalse(cc.validate_contract(self.provider, self.registry)["valid"])
        self.consumer["requests"][0]["source_ids"] = ["unregistered"]
        self.assertFalse(cc.validate_contract(self.consumer, self.registry, ["known"])["valid"])

    def test_parameter_legacy_semantics(self):
        param = dict(name="current_measurement_voltage", value=5, unit="V", kind="nominal", conditions="", source_ids=["fixture"])
        self.assertTrue(cc.validate_parameters([param], ["fixture"])["valid"])
        param["unit"] = "A"
        self.assertFalse(cc.validate_parameters([param], ["fixture"])["valid"])
        param.update(unit="V", value=None, kind="unknown")
        self.assertTrue(cc.validate_parameters([param], ["fixture"])["valid"])
        param["value"] = 5
        self.assertFalse(cc.validate_parameters([param], ["fixture"])["valid"])

    def test_malformed_inputs_and_no_mutation(self):
        before = copy.deepcopy((self.provider, self.consumer, self.registry))
        self.match()
        self.assertEqual(before, (self.provider, self.consumer, self.registry))
        for field in ("capability", "evidence_status", "attributes"):
            invalid = copy.deepcopy(self.provider)
            invalid["offers"][0][field] = []
            self.assertFalse(cc.validate_contract(invalid, self.registry)["valid"])
        self.assertFalse(cc.validate_contract({}, {})["valid"])
        self.assertFalse(cc.validate_registry({"schema_version": 1, "capabilities": [{"id": "x"}]})["valid"])

    def test_distribution(self):
        distribution = read("distribution.json")
        self.assertEqual(distribution["version"], cc.__version__)
        self.assertEqual((ROOT / distribution["version_file"]).read_text().strip(), cc.__version__)
        for path in [distribution["registry"], distribution["runtime"], *distribution["schemas"]]:
            self.assertTrue((ROOT / path).is_file())


if __name__ == "__main__":
    unittest.main()
