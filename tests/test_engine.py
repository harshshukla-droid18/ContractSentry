from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.engine import SpecificationError, compare_specs, parse_spec  # noqa: E402

SAMPLES = ROOT / "backend" / "app" / "samples"


def load(name):
    path = SAMPLES / name
    return parse_spec(path.read_bytes(), path.name)


def test_sample_detects_expected_changes():
    report = compare_specs(load("users-v1.yaml"), load("users-v2.yaml"), "users-v1.yaml", "users-v2.yaml")
    rules = {finding["rule_id"] for finding in report["findings"]}
    assert "RESPONSE_PROPERTY_REMOVED" in rules
    assert "REQUEST_PROPERTY_NEWLY_REQUIRED" in rules
    assert "SCHEMA_TYPE_CHANGED" in rules
    assert "OPERATION_ADDED" in rules
    assert report["release_gate"]["status"] == "BLOCK"
    assert report["summary"]["breaking"] >= 2


def test_identical_specifications_have_no_findings():
    doc = load("users-v1.yaml")
    report = compare_specs(doc, doc, "v1.yaml", "v1-copy.yaml")
    assert report["summary"]["total"] == 0
    assert report["release_gate"]["status"] == "NO_DETECTED_BREAKING_CHANGES"


def test_invalid_yaml_is_rejected():
    try:
        parse_spec(b"openapi: [not-valid", "broken.yaml")
        assert False, "Expected SpecificationError"
    except SpecificationError as exc:
        assert "could not parse" in str(exc).lower()


def test_external_ref_is_rejected():
    data = b'''openapi: 3.0.3\ninfo:\n  title: T\n  version: "1"\npaths: {}\ncomponents:\n  schemas:\n    User:\n      $ref: https://example.com/schema.yaml\n'''
    try:
        parse_spec(data, "remote-ref.yaml")
        assert False, "Expected SpecificationError"
    except SpecificationError as exc:
        assert "external $ref" in str(exc).lower()


def test_duplicate_yaml_keys_are_rejected():
    data = b'''openapi: 3.0.3\ninfo:\n  title: T\n  title: Duplicate\n  version: "1"\npaths: {}\n'''
    try:
        parse_spec(data, "duplicate.yaml")
        assert False, "Expected SpecificationError"
    except SpecificationError as exc:
        assert "duplicate yaml key" in str(exc).lower()


def test_rule_output_is_deterministic():
    old_doc, new_doc = load("users-v1.yaml"), load("users-v2.yaml")
    a = compare_specs(old_doc, new_doc, "old.yaml", "new.yaml")
    b = compare_specs(old_doc, new_doc, "old.yaml", "new.yaml")
    assert [x["id"] for x in a["findings"]] == [x["id"] for x in b["findings"]]
    assert [x["rule_id"] for x in a["findings"]] == [x["rule_id"] for x in b["findings"]]


def test_evidence_pointer_points_to_schema_property():
    report = compare_specs(load("users-v1.yaml"), load("users-v2.yaml"), "old.yaml", "new.yaml")
    email = next(f for f in report["findings"] if f["rule_id"] == "RESPONSE_PROPERTY_REMOVED")
    currency = next(f for f in report["findings"] if f["rule_id"] == "REQUEST_PROPERTY_NEWLY_REQUIRED")
    assert email["source_pointer"].endswith("/responses/200/content/application~1json/schema/properties/email")
    assert currency["source_pointer"].endswith("/requestBody/content/application~1json/schema/properties/currency")


def test_json_openapi_document_is_supported():
    raw = b'{"openapi":"3.0.3","info":{"title":"JSON API","version":"1"},"paths":{}}'
    doc = parse_spec(raw, "contract.json")
    assert doc["info"]["title"] == "JSON API"


def test_unresolved_local_ref_is_rejected():
    data = b'''openapi: 3.0.3\ninfo:\n  title: T\n  version: "1"\npaths: {}\ncomponents:\n  schemas:\n    User:\n      $ref: '#/components/schemas/Missing'\n'''
    try:
        parse_spec(data, "dangling-ref.yaml")
        assert False, "Expected SpecificationError"
    except SpecificationError as exc:
        assert "does not exist" in str(exc).lower()


def test_local_schema_ref_resolves_and_evidence_uses_component_pointer():
    old = b'''openapi: 3.0.3\ninfo: {title: T, version: "1"}\npaths:\n  /users:\n    get:\n      responses:\n        '200':\n          description: ok\n          content:\n            application/json:\n              schema: {$ref: '#/components/schemas/User'}\ncomponents:\n  schemas:\n    User:\n      type: object\n      properties:\n        id: {type: integer}\n        email: {type: string}\n'''
    new = b'''openapi: 3.0.3\ninfo: {title: T, version: "2"}\npaths:\n  /users:\n    get:\n      responses:\n        '200':\n          description: ok\n          content:\n            application/json:\n              schema: {$ref: '#/components/schemas/User'}\ncomponents:\n  schemas:\n    User:\n      type: object\n      properties:\n        id: {type: integer}\n'''
    old_doc = parse_spec(old, "old.yaml")
    new_doc = parse_spec(new, "new.yaml")
    report = compare_specs(old_doc, new_doc, "old.yaml", "new.yaml")
    finding = next(f for f in report["findings"] if f["rule_id"] == "RESPONSE_PROPERTY_REMOVED")
    assert finding["source_pointer"] == "#/components/schemas/User/properties/email"


def test_yaml_date_scalars_are_normalized_for_report_storage():
    data = b'''openapi: 3.0.3\ninfo:\n  title: Date API\n  version: "1"\npaths:\n  /events:\n    get:\n      responses:\n        '200':\n          description: ok\n          content:\n            application/json:\n              schema:\n                type: object\n                properties:\n                  eventDate:\n                    type: string\n                    enum: [2026-12-30]\n'''
    doc = parse_spec(data, "date.yaml")
    assert doc["paths"]["/events"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["properties"]["eventDate"]["enum"] == ["2026-12-30"]


def test_operation_without_responses_is_rejected():
    raw = b'''openapi: 3.1.0
info: {title: Invalid API, version: "1.0"}
paths:
  /users:
    get: {}
'''
    try:
        parse_spec(raw, "missing-responses.yaml")
        assert False, "Expected SpecificationError"
    except SpecificationError as exc:
        assert "responses object" in str(exc).lower()


def test_composed_schema_change_is_needs_review():
    old = b'''openapi: 3.1.0
info: {title: Composition API, version: "1"}
paths:
  /items:
    get:
      responses:
        "200":
          description: ok
          content:
            application/json:
              schema:
                oneOf:
                  - type: string
                  - type: integer
'''
    new = b'''openapi: 3.1.0
info: {title: Composition API, version: "2"}
paths:
  /items:
    get:
      responses:
        "200":
          description: ok
          content:
            application/json:
              schema:
                oneOf:
                  - type: string
                  - type: number
'''
    report = compare_specs(parse_spec(old, "old.yaml"), parse_spec(new, "new.yaml"), "old.yaml", "new.yaml")
    finding = next(f for f in report["findings"] if f["rule_id"] == "SCHEMA_COMPOSITION_CHANGED")
    assert finding["compatibility"] == "Needs Review"


def test_response_enum_removal_is_needs_review():
    old = b'''openapi: 3.1.0
info: {title: Enum API, version: "1"}
paths:
  /state:
    get:
      responses:
        "200":
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  state:
                    type: string
                    enum: [active, pending]
'''
    new = b'''openapi: 3.1.0
info: {title: Enum API, version: "2"}
paths:
  /state:
    get:
      responses:
        "200":
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  state:
                    type: string
                    enum: [active]
'''
    report = compare_specs(parse_spec(old, "old.yaml"), parse_spec(new, "new.yaml"), "old.yaml", "new.yaml")
    finding = next(f for f in report["findings"] if f["rule_id"] == "ENUM_VALUES_REMOVED")
    assert finding["compatibility"] == "Needs Review"


def _spec(paths: str, *, openapi: str = "3.1.0", extras: str = "") -> dict:
    raw = f"openapi: {openapi}\ninfo: {{title: Test API, version: '1'}}\n{extras}paths:\n{paths}".encode()
    return parse_spec(raw, "fixture.yaml")


def _single_operation(response_schema: str, *, parameters: str = "", request_body: str = "", operation_extra: str = "", extras: str = "") -> str:
    return f"""  /items:
    get:
{parameters}{operation_extra}      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
{response_schema}{request_body}"""


def test_openapi_response_range_2xx_is_valid():
    raw = b"""openapi: 3.1.0
info: {title: Range API, version: '1'}
paths:
  /items:
    get:
      responses:
        '2XX': {description: successful response range}
"""
    assert parse_spec(raw, "range.yaml")["paths"]["/items"]["get"]["responses"]["2XX"]


@pytest.mark.parametrize("status", ["099", "600", "6XX", "000"])
def test_out_of_range_response_status_is_rejected(status):
    raw = f"openapi: 3.1.0\ninfo: {{title: Bad Status, version: '1'}}\npaths:\n  /items:\n    get:\n      responses:\n        '{status}': {{description: invalid}}\n".encode()
    with pytest.raises(SpecificationError, match="invalid response status"):
        parse_spec(raw, "bad-status.yaml")


def test_openapi_version_suffix_is_rejected():
    raw = b"openapi: 3.1.0evil\ninfo: {title: T, version: '1'}\npaths: {}\n"
    with pytest.raises(SpecificationError, match="OpenAPI 3.0.x and 3.1.x"):
        parse_spec(raw, "bad-version.yaml")


def test_info_version_is_required():
    raw = b"openapi: 3.1.0\ninfo: {title: T}\npaths: {}\n"
    with pytest.raises(SpecificationError, match="info.version"):
        parse_spec(raw, "missing-version.yaml")


def test_path_item_reference_is_rejected_instead_of_silently_ignored():
    raw = b"""openapi: 3.1.0
info: {title: T, version: '1'}
paths:
  /items:
    $ref: '#/components/pathItems/Items'
components:
  pathItems:
    Items:
      get:
        responses: {'200': {description: ok}}
"""
    with pytest.raises(SpecificationError, match=r"Path Item \$ref is not supported"):
        parse_spec(raw, "path-ref.yaml")


def test_nested_schema_constraint_change_requires_review():
    old = _spec(_single_operation("                type: object\n                properties:\n                  name: {type: string, minLength: 1}\n"))
    new = _spec(_single_operation("                type: object\n                properties:\n                  name: {type: string, minLength: 2}\n"))
    report = compare_specs(old, new, "old.yaml", "new.yaml")
    finding = next(f for f in report["findings"] if f["rule_id"] == "SCHEMA_CONSTRAINT_CHANGED")
    assert finding["compatibility"] == "Needs Review"
    assert report["release_gate"]["status"] == "REVIEW_REQUIRED"


def test_response_property_no_longer_required_is_surfaced():
    old = _spec(_single_operation("                type: object\n                required: [id]\n                properties:\n                  id: {type: integer}\n"))
    new = _spec(_single_operation("                type: object\n                properties:\n                  id: {type: integer}\n"))
    report = compare_specs(old, new, "old.yaml", "new.yaml")
    assert any(f["rule_id"] == "RESPONSE_PROPERTY_NO_LONGER_GUARANTEED" for f in report["findings"])


def test_global_server_change_is_surfaced():
    old = _spec(_single_operation("                type: string\n"), extras="servers:\n  - url: https://old.example\n")
    new = _spec(_single_operation("                type: string\n"), extras="servers:\n  - url: https://new.example\n")
    report = compare_specs(old, new, "old.yaml", "new.yaml")
    assert any(f["rule_id"] == "DOCUMENT_METADATA_CHANGED" for f in report["findings"])
    assert report["release_gate"]["status"] == "REVIEW_REQUIRED"


def test_operation_id_removal_is_surfaced():
    old = _spec(_single_operation("                type: string\n", operation_extra="      operationId: getItems\n"))
    new = _spec(_single_operation("                type: string\n"))
    report = compare_specs(old, new, "old.yaml", "new.yaml")
    assert any(f["rule_id"] == "OPERATION_ID_CHANGED" for f in report["findings"])


def test_second_media_type_removal_is_compared():
    old_raw = b"""openapi: 3.1.0
info: {title: T, version: '1'}
paths:
  /items:
    get:
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema: {type: string}
            text/csv:
              schema: {type: string}
"""
    new_raw = b"""openapi: 3.1.0
info: {title: T, version: '1'}
paths:
  /items:
    get:
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema: {type: string}
"""
    report = compare_specs(parse_spec(old_raw, "old.yaml"), parse_spec(new_raw, "new.yaml"), "old.yaml", "new.yaml")
    assert any(f["rule_id"] == "MEDIA_TYPE_REMOVED" and f["old_value"] == "text/csv" for f in report["findings"])


def test_request_parameter_schema_constraint_change_is_surfaced():
    def make(minimum):
        raw = f"""openapi: 3.1.0
info: {{title: T, version: '1'}}
paths:
  /items:
    get:
      parameters:
        - name: limit
          in: query
          schema: {{type: integer, minimum: {minimum}}}
      responses:
        '200': {{description: ok}}
""".encode()
        return parse_spec(raw, "params.yaml")
    report = compare_specs(make(0), make(1), "old.yaml", "new.yaml")
    assert any(f["rule_id"] == "SCHEMA_CONSTRAINT_CHANGED" for f in report["findings"])



def test_path_template_requires_matching_path_parameter():
    raw = b"""openapi: 3.1.0
info: {title: T, version: '1'}
paths:
  /items/{itemId}:
    get:
      responses:
        '200': {description: ok}
"""
    with pytest.raises(SpecificationError, match="missing required path parameter"):
        parse_spec(raw, "missing-path-param.yaml")


def test_path_template_accepts_matching_required_path_parameter():
    raw = b"""openapi: 3.1.0
info: {title: T, version: '1'}
paths:
  /items/{itemId}:
    get:
      parameters:
        - name: itemId
          in: path
          required: true
          schema: {type: string}
      responses:
        '200': {description: ok}
"""
    assert parse_spec(raw, "path-param.yaml")["paths"]["/items/{itemId}"]
