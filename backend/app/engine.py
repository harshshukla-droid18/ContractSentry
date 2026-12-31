"""Deterministic OpenAPI compatibility analysis for ContractSentry.

Supported input: the practical OpenAPI 3.0.x / 3.1.x subset used by this release.
The engine never fetches remote $ref URLs and never lets AI assign classifications.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime, time
from collections import Counter
from typing import Any, Iterable
from urllib.parse import unquote

import yaml
from yaml.events import AliasEvent

HTTP_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
MAX_DEPTH = 80
MAX_NODES = 100_000
MAX_YAML_ALIASES = 1_000
MAX_FILE_BYTES = 2 * 1024 * 1024


class SpecificationError(ValueError):
    """Raised when an uploaded document is invalid or unsupported."""


class UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader with duplicate-key and parser-resource safeguards."""

    def __init__(self, stream):
        self._contractsentry_depth = 0
        self._contractsentry_nodes = 0
        self._contractsentry_aliases = 0
        super().__init__(stream)

    def compose_node(self, parent, index):
        self._contractsentry_depth += 1
        self._contractsentry_nodes += 1
        if self._contractsentry_depth > MAX_DEPTH + 8:
            self._contractsentry_depth -= 1
            raise SpecificationError(f"Document nesting exceeds the {MAX_DEPTH}-level safety limit.")
        if self._contractsentry_nodes > MAX_NODES:
            self._contractsentry_depth -= 1
            raise SpecificationError("Document contains too many YAML nodes for this release.")
        if self.check_event(AliasEvent):
            self._contractsentry_aliases += 1
            if self._contractsentry_aliases > MAX_YAML_ALIASES:
                self._contractsentry_depth -= 1
                raise SpecificationError("Document contains too many YAML aliases for this release.")
        try:
            return super().compose_node(parent, index)
        finally:
            self._contractsentry_depth -= 1


def _construct_mapping(loader: UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise SpecificationError("YAML mapping keys must be scalar values.") from exc
        if duplicate:
            raise SpecificationError(f"Duplicate YAML key: {key!r}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


def _json_compatible(
    value: Any,
    depth: int = 0,
    active: set[int] | None = None,
    memo: dict[int, Any] | None = None,
) -> Any:
    """Normalize YAML scalars while detecting cycles and avoiding alias expansion."""
    if depth > MAX_DEPTH:
        raise SpecificationError(f"Document nesting exceeds the {MAX_DEPTH}-level safety limit.")
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SpecificationError("Non-finite numeric values are not supported in OpenAPI documents.")
        return value
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()

    if active is None:
        active = set()
    if memo is None:
        memo = {}
    if isinstance(value, (dict, list, tuple)):
        identity = id(value)
        if identity in active:
            raise SpecificationError("Circular YAML aliases are not supported in this release.")
        if identity in memo:
            return memo[identity]
        active.add(identity)
        try:
            if isinstance(value, dict):
                result: dict[str, Any] = {}
                memo[identity] = result
                for key, child in value.items():
                    if not isinstance(key, (str, int, float, bool)):
                        raise SpecificationError("OpenAPI object keys must be scalar strings or numbers.")
                    normalized_key = str(key)
                    if normalized_key in result:
                        raise SpecificationError(f"Duplicate key after YAML normalization: {normalized_key!r}")
                    result[normalized_key] = _json_compatible(child, depth + 1, active, memo)
                return result
            result_list: list[Any] = []
            memo[identity] = result_list
            result_list.extend(_json_compatible(child, depth + 1, active, memo) for child in value)
            return result_list
        finally:
            active.remove(identity)
    raise SpecificationError(f"Unsupported YAML value type: {type(value).__name__}.")


def _walk(value: Any, depth: int = 0, seen: set[int] | None = None) -> Iterable[Any]:
    """Walk a normalized document once per container, even when YAML aliases share nodes."""
    if depth > MAX_DEPTH:
        raise SpecificationError(f"Document nesting exceeds the {MAX_DEPTH}-level safety limit.")
    if seen is None:
        seen = set()
    if isinstance(value, (dict, list)):
        identity = id(value)
        if identity in seen:
            return
        seen.add(identity)
    yield value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _walk(key, depth + 1, seen)
            yield from _walk(child, depth + 1, seen)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child, depth + 1, seen)


def _local_pointer_exists(ref: str, document: dict[str, Any]) -> bool:
    if not ref.startswith("#/"):
        return False
    current: Any = document
    try:
        for raw_part in ref[2:].split("/"):
            part = unquote(raw_part).replace("~1", "/").replace("~0", "~")
            if isinstance(current, dict):
                current = current[part]
            elif isinstance(current, list) and re.fullmatch(r"0|[1-9]\d*", part):
                current = current[int(part)]
            else:
                return False
        return True
    except (KeyError, IndexError, ValueError, TypeError):
        return False


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SpecificationError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def parse_spec(raw: bytes, filename: str) -> dict[str, Any]:
    if not raw:
        raise SpecificationError(f"{filename}: file is empty.")
    if len(raw) > MAX_FILE_BYTES:
        raise SpecificationError(f"{filename}: file exceeds the 2 MB upload limit.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SpecificationError(f"{filename}: file must be UTF-8 encoded.") from exc

    try:
        if filename.lower().endswith(".json"):
            doc = json.loads(text, object_pairs_hook=_unique_json_object)
        else:
            doc = yaml.load(text, Loader=UniqueKeyLoader)
    except SpecificationError:
        raise
    except Exception as exc:
        first_line = str(exc).splitlines()[0][:180]
        raise SpecificationError(f"{filename}: could not parse YAML/JSON ({first_line}).") from exc

    doc = _json_compatible(doc)
    if not isinstance(doc, dict):
        raise SpecificationError(f"{filename}: the document root must be an object.")

    openapi_version = str(doc.get("openapi", ""))
    if not re.fullmatch(r"3\.(?:0|1)\.\d+", openapi_version):
        raise SpecificationError(
            f"{filename}: OpenAPI 3.0.x and 3.1.x are supported by this release; found {openapi_version or 'no version'}."
        )

    info = doc.get("info")
    if not isinstance(info, dict) or not isinstance(info.get("title"), str) or not info["title"].strip():
        raise SpecificationError(f"{filename}: required non-empty OpenAPI info.title is missing.")
    if not isinstance(info.get("version"), str) or not info["version"].strip():
        raise SpecificationError(f"{filename}: required non-empty OpenAPI info.version is missing.")
    if not isinstance(doc.get("paths"), dict):
        raise SpecificationError(f"{filename}: paths must be an object.")

    for path, path_item in doc["paths"].items():
        if not isinstance(path, str) or not path.startswith("/"):
            raise SpecificationError(f"{filename}: path keys must start with '/'.")
        if not isinstance(path_item, dict):
            raise SpecificationError(f"{filename}: path item '{path}' must be an object.")
        if "$ref" in path_item:
            raise SpecificationError(
                f"{filename}: Path Item $ref is not supported by this release; inline the path item to avoid an incomplete comparison."
            )
        for owner_name, owner in (("path item", path_item),):
            parameters = owner.get("parameters", [])
            if not isinstance(parameters, list):
                raise SpecificationError(f"{filename}: {owner_name} parameters on '{path}' must be an array.")
            _validate_parameters(parameters, filename, path, None)

        for method, operation in path_item.items():
            if method.lower() not in HTTP_METHODS:
                continue
            if not isinstance(operation, dict):
                raise SpecificationError(f"{filename}: {method.upper()} {path} must be an object.")
            operation_parameters = operation.get("parameters", [])
            if not isinstance(operation_parameters, list):
                raise SpecificationError(f"{filename}: parameters on {method.upper()} {path} must be an array.")
            _validate_parameters(operation_parameters, filename, path, method.upper())
            responses = operation.get("responses")
            if not isinstance(responses, dict) or not responses:
                raise SpecificationError(
                    f"{filename}: {method.upper()} {path} must declare a non-empty responses object."
                )
            for status, response in responses.items():
                status_text = str(status)
                valid_status = (
                    status_text.lower() == "default"
                    or bool(re.fullmatch(r"(?:[1-5][0-9]{2}|[1-5]XX)", status_text, flags=re.IGNORECASE))
                )
                if not valid_status:
                    raise SpecificationError(f"{filename}: invalid response status key '{status}' on {method.upper()} {path}.")
                if not isinstance(response, dict) or not (
                    isinstance(response.get("$ref"), str)
                    or (isinstance(response.get("description"), str) and response["description"].strip())
                ):
                    raise SpecificationError(
                        f"{filename}: response '{status}' on {method.upper()} {path} must be an object with a non-empty description or $ref."
                    )
            request_body = operation.get("requestBody")
            if request_body is not None and not isinstance(request_body, dict):
                raise SpecificationError(f"{filename}: requestBody on {method.upper()} {path} must be an object or local $ref.")

    # Validate every reference without fetching remote resources.
    for item in _walk(doc):
        if isinstance(item, dict) and "$ref" in item:
            ref = item.get("$ref")
            if not isinstance(ref, str) or not ref.startswith("#/"):
                raise SpecificationError(
                    f"{filename}: external $ref references are disabled for security. Use local #/... references."
                )
            if not _local_pointer_exists(ref, doc):
                raise SpecificationError(f"{filename}: local $ref target does not exist: {ref}")

    # Resolve parameter references for validation and ensure every path template variable
    # is declared as a required path parameter on each operation.
    for path, path_item in doc["paths"].items():
        path_params = path_item.get("parameters", [])
        for method, operation in path_item.items():
            if method.lower() not in HTTP_METHODS or not isinstance(operation, dict):
                continue
            effective: dict[tuple[str, str], dict[str, Any]] = {}
            for source, owner_label in ((path_params, "path item"), (operation.get("parameters", []), method.upper())):
                seen_params: set[tuple[str, str]] = set()
                for index, raw_parameter in enumerate(source if isinstance(source, list) else []):
                    resolved_parameter = _resolve(raw_parameter, doc)
                    if not isinstance(resolved_parameter, dict):
                        raise SpecificationError(
                            f"{filename}: {owner_label} parameter {index} on '{path}' does not resolve to a parameter object."
                        )
                    _validate_parameters([resolved_parameter], filename, path, method.upper())
                    if "$ref" not in resolved_parameter:
                        key = (resolved_parameter["in"], resolved_parameter["name"])
                        if key in seen_params:
                            raise SpecificationError(
                                f"{filename}: duplicate {key[0]} parameter '{key[1]}' in {owner_label} on '{path}'."
                            )
                        seen_params.add(key)
                        effective[key] = resolved_parameter
            placeholders = set(re.findall(r"\{([^{}]+)\}", path))
            declared_path_names = {name for location, name in effective if location == "path"}
            missing = sorted(placeholders - declared_path_names)
            if missing:
                raise SpecificationError(
                    f"{filename}: {method.upper()} {path} is missing required path parameter(s): {', '.join(missing)}."
                )
    return doc


def _validate_parameters(parameters: list[Any], filename: str, path: str, method: str | None) -> None:
    for index, parameter in enumerate(parameters):
        if not isinstance(parameter, dict):
            raise SpecificationError(f"{filename}: parameter {index} on '{path}' must be an object or local $ref.")
        if "$ref" in parameter:
            continue
        location = parameter.get("in")
        name = parameter.get("name")
        if location not in {"query", "header", "path", "cookie"} or not isinstance(name, str) or not name.strip():
            raise SpecificationError(f"{filename}: parameter {index} on '{path}' must declare a valid 'in' and non-empty 'name'.")
        if "required" in parameter and not isinstance(parameter["required"], bool):
            raise SpecificationError(f"{filename}: parameter '{name}' on '{path}' must use a boolean required value.")
        if location == "path" and parameter.get("required") is not True:
            raise SpecificationError(f"{filename}: path parameter '{name}' on '{path}' must set required: true.")


def _pointer(parts: Iterable[Any]) -> str:
    escaped = [str(p).replace("~", "~0").replace("/", "~1") for p in parts]
    return "#" + ("/" + "/".join(escaped) if escaped else "")


def _resolve_with_pointer(
    value: Any, document: dict[str, Any], source_pointer: str, seen: set[str] | None = None
) -> tuple[Any, str]:
    """Resolve a local JSON Pointer reference and retain the actual evidence location."""
    if not isinstance(value, dict) or "$ref" not in value:
        return value, source_pointer
    ref = value.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return value, source_pointer
    seen = seen or set()
    if ref in seen or len(seen) > 20:
        return {"x-contractsentry-ref-cycle": ref}, ref
    current: Any = document
    try:
        for raw_part in ref[2:].split("/"):
            part = unquote(raw_part).replace("~1", "/").replace("~0", "~")
            if isinstance(current, dict):
                current = current[part]
            elif isinstance(current, list) and re.fullmatch(r"0|[1-9]\d*", part):
                current = current[int(part)]
            else:
                raise KeyError(part)
    except (KeyError, IndexError, ValueError, TypeError):
        return {"x-contractsentry-unresolved-ref": ref}, ref
    resolved, resolved_pointer = _resolve_with_pointer(current, document, ref, seen | {ref})
    if isinstance(resolved, dict) and len(value) > 1:
        merged = dict(resolved)
        merged.update({k: v for k, v in value.items() if k != "$ref"})
        return merged, resolved_pointer
    return resolved, resolved_pointer


def _resolve(value: Any, document: dict[str, Any], seen: set[str] | None = None) -> Any:
    # Convenience wrapper for comparisons that do not need to render evidence pointers.
    return _resolve_with_pointer(value, document, "#", seen)[0]


def _simple(value: Any, max_chars: int = 320) -> Any:
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
    except TypeError:
        encoded = str(value)
    if len(encoded) > max_chars:
        return encoded[: max_chars - 1] + "…"
    return value


def _schema_type(schema: Any) -> str:
    if not isinstance(schema, dict):
        return "unknown"
    typ = schema.get("type")
    if isinstance(typ, list):
        return " | ".join(str(x) for x in typ)
    if typ:
        return str(typ)
    if "$ref" in schema:
        return str(schema["$ref"]).split("/")[-1]
    if "enum" in schema:
        return "enum"
    if "oneOf" in schema:
        return "oneOf"
    if "anyOf" in schema:
        return "anyOf"
    if "allOf" in schema:
        return "allOf"
    return "unspecified"


def _operation_map(document: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    result = {}
    for path, path_item in document.get("paths", {}).items():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if method.lower() in HTTP_METHODS and isinstance(operation, dict):
                result[(str(path), method.upper())] = operation
    return result


def _param_map(
    path_item: dict[str, Any], operation: dict[str, Any], path: str, method: str,
    document: dict[str, Any]
) -> dict[tuple[str, str], tuple[dict[str, Any], str]]:
    merged: dict[tuple[str, str], tuple[dict[str, Any], str]] = {}
    sources = (
        (path_item.get("parameters", []), ["paths", path, "parameters"]),
        (operation.get("parameters", []), ["paths", path, method.lower(), "parameters"]),
    )
    for source, pointer_parts in sources:
        if isinstance(source, list):
            for index, param in enumerate(source):
                if isinstance(param, dict):
                    resolved = _resolve(param, document)
                    if not isinstance(resolved, dict):
                        continue
                    key = (str(resolved.get("in", "unknown")), str(resolved.get("name", "unknown")))
                    merged[key] = (param, _pointer([*pointer_parts, index]))
    return merged


def _schema_diffs(
    before: Any,
    after: Any,
    *,
    side: str,
    path: str,
    method: str,
    pointer_before: str,
    pointer_after: str,
    old_doc: dict[str, Any],
    new_doc: dict[str, Any],
    emit,
    depth: int = 0,
):
    direction = "request" if side == "request" else "response"
    if depth > 18:
        if depth == 19:
            emit(
                "SCHEMA_COMPARISON_DEPTH_LIMIT", "Schema comparison depth limit reached", path, method,
                direction, "Needs Review", "High", pointer_before, pointer_after, None, None,
                "The nested schema is deeper than the comparison engine's traversal limit.",
                "Some nested schema changes may not have been analysed.",
                "Manually compare the remaining nested schema and add targeted contract tests."
            )
        return

    a, pointer_before = _resolve_with_pointer(before, old_doc, pointer_before)
    b, pointer_after = _resolve_with_pointer(after, new_doc, pointer_after)
    if not isinstance(a, dict) or not isinstance(b, dict):
        if a != b:
            emit(
                "SCHEMA_SHAPE_CHANGED", "Schema shape changed", path, method, direction,
                "Needs Review", "High", pointer_before, pointer_after, a, b,
                "The schema definition changed shape in a way the current ruleset cannot fully interpret.",
                "A schema reference or declaration may have been replaced, removed or made structurally different.",
                "Review the old and new schema definitions and validate representative payloads."
            )
        return

    # Composition semantics are intentionally not flattened. Surface changes for human review.
    composition_keys = ("oneOf", "anyOf", "allOf", "not", "discriminator")
    for key in composition_keys:
        left, right = a.get(key), b.get(key)
        if left != right and (key in a or key in b):
            emit(
                "SCHEMA_COMPOSITION_CHANGED", "Composed schema changed", path, method,
                direction, "Needs Review", "High",
                pointer_before + "/" + key if key in a else pointer_before,
                pointer_after + "/" + key if key in b else pointer_after,
                left, right,
                f"The schema's {key} composition changed.",
                "The compatibility impact of composed schemas depends on branch matching, constraints and consumer validation behavior; the current ruleset does not fully resolve those semantics.",
                "Manually review the old and new composed schemas and add representative positive and negative payload tests."
            )

    type_a, type_b = _schema_type(a), _schema_type(b)
    if type_a != type_b and (type_a != "unspecified" or type_b != "unspecified"):
        emit(
            "SCHEMA_TYPE_CHANGED", "Schema property type changed", path, method, direction,
            "Breaking" if side == "request" and type_a != "unspecified" and type_b != "unspecified" else "Needs Review",
            "High" if side == "request" else "Medium", pointer_before, pointer_after, type_a, type_b,
            f"The {side} schema changed from {type_a} to {type_b}.",
            "Consumers or providers may no longer agree on the allowed data shape.",
            "Review all consumers/providers using this property and test representative payloads."
        )

    enum_a, enum_b = a.get("enum"), b.get("enum")
    if enum_a != enum_b and ("enum" in a or "enum" in b):
        if isinstance(enum_a, list) and isinstance(enum_b, list):
            removed = [value for value in enum_a if value not in enum_b]
            added = [value for value in enum_b if value not in enum_a]
        else:
            removed = enum_a if isinstance(enum_a, list) else []
            added = enum_b if isinstance(enum_b, list) else []
            if not removed and "enum" in a:
                removed = ["<enum constraint removed or replaced>"]
            if not added and "enum" in b:
                added = ["<enum constraint added or replaced>"]
        if removed:
            emit(
                "ENUM_VALUES_REMOVED", "Enum values removed or replaced", path, method, direction,
                "Breaking" if side == "request" else "Needs Review",
                "High" if side == "request" else "Medium",
                pointer_before + "/enum", pointer_after + "/enum", removed, added,
                f"Previously documented enum values were removed or changed: {', '.join(map(str, removed[:6]))}.",
                ("Existing clients may still send removed values and fail request validation." if side == "request"
                 else "The server may stop returning values that consumers previously handled; impact depends on actual response behavior and client assumptions."),
                ("Search request producers for removed enum values and test each previously accepted value." if side == "request"
                 else "Review response producers and consumer handling for the removed values before release.")
            )
        if added:
            emit(
                "ENUM_VALUES_ADDED", "Enum values added or replaced", path, method, direction,
                "Non-breaking" if side == "request" else "Needs Review",
                "Low" if side == "request" else "Medium",
                pointer_before + "/enum", pointer_after + "/enum", removed, added,
                "The enum constraint now includes additional or different values.",
                ("The API accepts additional values, which is generally additive for request producers." if side == "request"
                 else "The server may now return values that existing strict clients do not recognise."),
                "Check generated clients, strict enum deserializers and fallback handling."
            )

    # The current ruleset compares common shape keywords directly. Other standard constraints are not
    # flattened into a compatibility verdict; any change is elevated to Needs Review.
    semantic_constraints = (
        "format", "nullable", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
        "multipleOf", "minLength", "maxLength", "pattern", "items", "prefixItems", "contains",
        "minItems", "maxItems", "uniqueItems", "minProperties", "maxProperties",
        "additionalProperties", "propertyNames", "dependentRequired", "dependentSchemas",
        "if", "then", "else", "const", "contentEncoding", "contentMediaType",
        "readOnly", "writeOnly", "unevaluatedProperties", "unevaluatedItems",
    )
    for key in semantic_constraints:
        if a.get(key) != b.get(key) and (key in a or key in b):
            emit(
                "SCHEMA_CONSTRAINT_CHANGED", f"Schema constraint changed: {key}", path, method,
                direction, "Needs Review", "High", pointer_before + ("/" + key if key in a else ""),
                pointer_after + ("/" + key if key in b else ""), a.get(key), b.get(key),
                f"The schema constraint '{key}' changed.",
                "The current ruleset does not fully evaluate the compatibility direction of this JSON Schema/OpenAPI constraint.",
                "Review the constraint change against real payloads and the relevant OpenAPI/JSON Schema dialect."
            )

    props_a = a.get("properties", {}) if isinstance(a.get("properties", {}), dict) else {}
    props_b = b.get("properties", {}) if isinstance(b.get("properties", {}), dict) else {}
    req_a = set(a.get("required", [])) if isinstance(a.get("required", []), list) else set()
    req_b = set(b.get("required", [])) if isinstance(b.get("required", []), list) else set()

    # Invalid required entries should not quietly disappear from the comparison model.
    unknown_required = (req_a - set(props_a)) | (req_b - set(props_b))
    if unknown_required:
        emit(
            "SCHEMA_REQUIRED_SET_UNRESOLVED", "Required schema entries need review", path, method,
            direction, "Needs Review", "Medium", pointer_before + "/required", pointer_after + "/required",
            sorted(req_a), sorted(req_b),
            "The required list contains entries that are not represented in the compared properties map.",
            "The schema may be invalid or use semantics beyond the supported object-property model.",
            "Validate the schema definition and confirm the intended required-property behavior."
        )

    for name in sorted(set(props_a) | set(props_b)):
        pa, pb = props_a.get(name), props_b.get(name)
        escaped_name = str(name).replace("~", "~0").replace("/", "~1")
        pba, pbb = pointer_before + "/properties/" + escaped_name, pointer_after + "/properties/" + escaped_name
        if name in props_a and name not in props_b:
            if side == "request":
                compatibility, severity = "Needs Review", "Medium"
                summary = f"Request property '{name}' is no longer described by the candidate API."
                impact = "Existing clients may continue sending this field; server behavior for unknown fields depends on implementation and validation settings."
                action = "Check request validation and unknown-field handling before release."
                rule = "REQUEST_PROPERTY_REMOVED"
            else:
                compatibility, severity = "Breaking", "High"
                summary = f"Response property '{name}' was removed from the candidate API."
                impact = "Existing consumers may read this field and could fail or lose functionality when it is absent."
                action = "Review consumers that read this field; preserve it, version the API, or coordinate client migration."
                rule = "RESPONSE_PROPERTY_REMOVED"
            emit(rule, "Schema property removed", path, method, direction, compatibility, severity,
                 pba, pbb, _schema_type(pa), None, summary, impact, action)
        elif name not in props_a and name in props_b:
            newly_required = name in req_b and name not in req_a
            if side == "request" and newly_required:
                compatibility, severity = "Breaking", "High"
                summary = f"Request property '{name}' is newly required."
                impact = "Older clients may omit this property and receive a validation error."
                action = "Update request producers and test old payloads against the candidate API."
                rule = "REQUEST_PROPERTY_NEWLY_REQUIRED"
            else:
                compatibility, severity = "Non-breaking", "Low"
                summary = f"New {'request' if side == 'request' else 'response'} property '{name}' was added."
                impact = "This is additive under the documented compatibility direction; strict schema consumers may still need review."
                action = "Check strict schema validation and generated client behavior for additional fields."
                rule = "REQUEST_PROPERTY_ADDED" if side == "request" else "RESPONSE_PROPERTY_ADDED"
            emit(rule, "Schema property added", path, method, direction, compatibility, severity,
                 pba, pbb, None, _schema_type(pb), summary, impact, action)
        else:
            required_old, required_new = name in req_a, name in req_b
            if required_old != required_new:
                if side == "request" and required_new:
                    emit(
                        "REQUEST_PROPERTY_NEWLY_REQUIRED", "Request property became required", path, method, direction,
                        "Breaking", "High", pba, pbb, {"type": _schema_type(pa), "required": False},
                        {"type": _schema_type(pb), "required": True},
                        f"Optional request property '{name}' is now required.",
                        "Existing clients may omit the property and fail server-side validation.",
                        "Update all request producers and test payloads that omit this property."
                    )
                elif side == "request":
                    emit(
                        "REQUEST_PROPERTY_NO_LONGER_REQUIRED", "Request property is no longer required", path, method, direction,
                        "Non-breaking", "Low", pba, pbb, {"type": _schema_type(pa), "required": True},
                        {"type": _schema_type(pb), "required": False},
                        f"Request property '{name}' is no longer mandatory.",
                        "The candidate API accepts requests that omit this property; existing requests remain valid under this rule.",
                        "Keep regression coverage for requests with and without this property."
                    )
                elif required_old and not required_new:
                    emit(
                        "RESPONSE_PROPERTY_NO_LONGER_GUARANTEED", "Response property is no longer guaranteed", path, method, direction,
                        "Needs Review", "High", pba, pbb, {"type": _schema_type(pa), "required": True},
                        {"type": _schema_type(pb), "required": False},
                        f"Response property '{name}' is no longer guaranteed to be present.",
                        "Existing consumers may assume the field is always present and fail when the server omits it.",
                        "Review consumers for null/missing-field handling and test responses where the property is absent."
                    )
            _schema_diffs(pa, pb, side=side, path=path, method=method, pointer_before=pba,
                          pointer_after=pbb, old_doc=old_doc, new_doc=new_doc, emit=emit, depth=depth + 1)


def _compare_media_content(
    before: Any,
    after: Any,
    *,
    side: str,
    path: str,
    method: str,
    pointer_before: str,
    pointer_after: str,
    old_doc: dict[str, Any],
    new_doc: dict[str, Any],
    emit,
):
    direction = "request" if side == "request" else "response"
    left, left_pointer = _resolve_with_pointer(before, old_doc, pointer_before)
    right, right_pointer = _resolve_with_pointer(after, new_doc, pointer_after)
    left_content = left.get("content", {}) if isinstance(left, dict) else {}
    right_content = right.get("content", {}) if isinstance(right, dict) else {}
    if not isinstance(left_content, dict) or not isinstance(right_content, dict):
        if left_content != right_content:
            emit(
                "MEDIA_CONTENT_CHANGED", "Media content declaration changed", path, method, direction,
                "Needs Review", "High", left_pointer + "/content", right_pointer + "/content",
                left_content, right_content,
                "The request/response media content declaration changed shape.",
                "Media types or their payload declarations may no longer match existing clients.",
                "Manually inspect the content declarations and test each supported representation."
            )
        return

    for media_type in sorted(set(left_content) | set(right_content)):
        old_media, new_media = left_content.get(media_type), right_content.get(media_type)
        escaped = str(media_type).replace("~", "~0").replace("/", "~1")
        old_media_ptr = left_pointer + "/content/" + escaped
        new_media_ptr = right_pointer + "/content/" + escaped
        if old_media is not None and new_media is None:
            compatibility, severity = ("Breaking", "High") if side == "request" else ("Needs Review", "Medium")
            emit(
                "MEDIA_TYPE_REMOVED", "Media type removed", path, method, direction, compatibility, severity,
                old_media_ptr, new_media_ptr, media_type, None,
                f"The {media_type} media type is no longer documented.",
                "Existing clients may send or expect this representation.",
                "Verify all callers and response consumers that use this media type."
            )
        elif old_media is None and new_media is not None:
            compatibility, severity = ("Non-breaking", "Low") if side == "request" else ("Needs Review", "Medium")
            emit(
                "MEDIA_TYPE_ADDED", "Media type added", path, method, direction, compatibility, severity,
                old_media_ptr, new_media_ptr, None, media_type,
                f"The {media_type} media type was added.",
                "An additional representation is documented; strict clients or negotiation behavior may need review.",
                "Test content negotiation and confirm consumers handle the additional representation."
            )
        elif isinstance(old_media, dict) and isinstance(new_media, dict):
            old_schema, new_schema = old_media.get("schema"), new_media.get("schema")
            if old_schema is not None or new_schema is not None:
                _schema_diffs(
                    old_schema, new_schema, side=side, path=path, method=method,
                    pointer_before=old_media_ptr + "/schema", pointer_after=new_media_ptr + "/schema",
                    old_doc=old_doc, new_doc=new_doc, emit=emit
                )
            if old_media.get("encoding") != new_media.get("encoding") and ("encoding" in old_media or "encoding" in new_media):
                emit(
                    "MEDIA_ENCODING_CHANGED", "Media encoding changed", path, method, direction,
                    "Needs Review", "High", old_media_ptr + "/encoding", new_media_ptr + "/encoding",
                    old_media.get("encoding"), new_media.get("encoding"),
                    f"The encoding configuration for {media_type} changed.",
                    "Multipart or form payload serialization may differ for existing clients.",
                    "Review encoding, headers and serialization for representative payloads."
                )


def compare_specs(old_doc: dict[str, Any], new_doc: dict[str, Any], baseline_name: str, candidate_name: str) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    def emit(rule, title, path, method, direction, compatibility, severity, ptr_old, ptr_new,
             old_value, new_value, summary, impact, action):
        core = {"rule": rule, "path": path, "method": method, "direction": direction,
                "old": old_value, "new": new_value, "old_pointer": ptr_old, "new_pointer": ptr_new}
        fid = hashlib.sha1(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()[:12]
        checklist = _test_scenarios(rule, path, method, direction)
        findings.append({
            "id": fid, "rule_id": rule, "title": title, "path": path, "method": method,
            "direction": direction, "compatibility": compatibility, "severity": severity,
            "source_pointer": ptr_old if old_value is not None else ptr_new,
            "baseline_pointer": ptr_old, "candidate_pointer": ptr_new,
            "old_value": _simple(old_value), "new_value": _simple(new_value),
            "summary": summary, "possible_impact": impact, "recommended_action": action,
            "test_scenarios": checklist,
        })

    # Changes outside an individual operation can still affect every consumer.
    if old_doc.get("openapi") != new_doc.get("openapi"):
        emit("OPENAPI_VERSION_CHANGED", "OpenAPI dialect version changed", "*", "*", "document",
             "Needs Review", "High", "#/openapi", "#/openapi", old_doc.get("openapi"), new_doc.get("openapi"),
             "The OpenAPI document version changed.",
             "Parser and schema dialect semantics can differ between OpenAPI versions.",
             "Validate both documents against their respective OpenAPI versions and review every affected schema feature.")
    for document_key in ("servers", "webhooks"):
        if old_doc.get(document_key) != new_doc.get(document_key) and (document_key in old_doc or document_key in new_doc):
            emit("DOCUMENT_METADATA_CHANGED", f"Document {document_key} changed", "*", "*", "document",
                 "Needs Review", "High" if document_key == "servers" else "Medium",
                 "#/" + document_key, "#/" + document_key, old_doc.get(document_key), new_doc.get(document_key),
                 f"The document-level {document_key} declaration changed.",
                 "Global server targets or webhook contracts may affect integrations outside the matched operation list.",
                 "Review all clients, deployment targets and webhook consumers affected by this document-level change.")
    old_schemes = old_doc.get("components", {}).get("securitySchemes", {}) if isinstance(old_doc.get("components"), dict) else {}
    new_schemes = new_doc.get("components", {}).get("securitySchemes", {}) if isinstance(new_doc.get("components"), dict) else {}
    if old_schemes != new_schemes:
        emit("SECURITY_SCHEMES_CHANGED", "Security scheme definitions changed", "*", "*", "security",
             "Needs Review", "High", "#/components/securitySchemes", "#/components/securitySchemes",
             old_schemes, new_schemes,
             "One or more security scheme definitions changed.",
             "Authentication type, token URL, scopes or API-key placement may affect existing clients.",
             "Review the security scheme changes with API owners and update client credential configuration as required.")

    old_info = old_doc.get("info", {}) if isinstance(old_doc.get("info"), dict) else {}
    new_info = new_doc.get("info", {}) if isinstance(new_doc.get("info"), dict) else {}
    for info_key in ("title", "description"):
        if old_info.get(info_key) != new_info.get(info_key) and (info_key in old_info or info_key in new_info):
            emit("DOCUMENT_DESCRIPTION_CHANGED", f"Document {info_key} changed", "*", "*", "document",
                 "Non-breaking", "Low", "#/info/" + info_key, "#/info/" + info_key,
                 old_info.get(info_key), new_info.get(info_key),
                 f"The document's {info_key} metadata changed.",
                 "This is descriptive metadata and does not alter the analysed operation or schema structure.",
                 "Review documentation and generated API catalogues if the wording is user-facing.")
    if old_doc.get("security") != new_doc.get("security") and ("security" in old_doc or "security" in new_doc):
        emit("SECURITY_REQUIREMENT_CHANGED", "Document security requirements changed", "*", "*", "security",
             "Needs Review", "High", "#/security", "#/security", old_doc.get("security"), new_doc.get("security"),
             "The document-level security requirements changed.",
             "Default authentication requirements can affect every operation that does not override security locally.",
             "Review every operation that inherits document-level security and verify current client credentials and scopes.")

    old_ops = _operation_map(old_doc)
    new_ops = _operation_map(new_doc)
    all_ops = sorted(set(old_ops) | set(new_ops), key=lambda x: (x[0], x[1]))
    for path, method in all_ops:
        opkey = (path, method)
        old_op, new_op = old_ops.get(opkey), new_ops.get(opkey)
        op_old_ptr = _pointer(["paths", path, method.lower()])
        op_new_ptr = op_old_ptr
        if old_op is None:
            emit("OPERATION_ADDED", "API operation added", path, method, "operation", "Non-breaking", "Low",
                 None, op_new_ptr, None, method + " " + path,
                 "A new API operation was added.", "Existing consumers are not required to use the new operation.",
                 "Add consumer tests only where the new operation is adopted.")
            continue
        if new_op is None:
            emit("OPERATION_REMOVED", "API operation removed", path, method, "operation", "Breaking", "High",
                 op_old_ptr, None, method + " " + path, None,
                 "An operation present in the baseline is missing from the candidate API.",
                 "Existing consumers calling this operation may receive a not-found or method error.",
                 "Restore the operation, version the API, or migrate all consumers before release.")
            continue

        old_path_item = old_doc.get("paths", {}).get(path, {})
        new_path_item = new_doc.get("paths", {}).get(path, {})
        for path_key in ("servers",):
            old_path_value = old_path_item.get(path_key) if isinstance(old_path_item, dict) else None
            new_path_value = new_path_item.get(path_key) if isinstance(new_path_item, dict) else None
            if old_path_value != new_path_value and (path_key in old_path_item or path_key in new_path_item):
                emit("PATH_ITEM_METADATA_CHANGED", "Path item metadata changed", path, method, "operation",
                     "Needs Review", "Medium", _pointer(["paths", path, path_key]),
                     _pointer(["paths", path, path_key]), old_path_value, new_path_value,
                     f"The path item's {path_key} declaration changed.",
                     "A path-level server override can change the effective request target.",
                     "Review routing and server selection for this path.")
        params_old = _param_map(old_path_item if isinstance(old_path_item, dict) else {}, old_op, path, method, old_doc)
        params_new = _param_map(new_path_item if isinstance(new_path_item, dict) else {}, new_op, path, method, new_doc)
        for key in sorted(set(params_old) | set(params_new)):
            location, name = key
            old_entry, new_entry = params_old.get(key), params_new.get(key)
            pa = _resolve(old_entry[0], old_doc) if old_entry else None
            pb = _resolve(new_entry[0], new_doc) if new_entry else None
            ptr_old = old_entry[1] if old_entry else op_old_ptr + "/parameters"
            ptr_new = new_entry[1] if new_entry else op_new_ptr + "/parameters"
            if pa is not None and pb is None:
                emit("REQUEST_PARAMETER_REMOVED", "Request parameter removed", path, method, "request", "Needs Review", "Medium",
                     ptr_old, ptr_new, {"name": name, "in": location}, None,
                     f"The {location} parameter '{name}' is no longer described.",
                     "Existing clients may continue sending the parameter; strict generated clients or gateways may behave differently.",
                     "Review callers and server handling of this parameter before release.")
            elif pa is None and pb is not None:
                required = bool(pb.get("required")) or location == "path"
                comp, sev = ("Breaking", "High") if required else ("Non-breaking", "Low")
                emit("REQUEST_PARAMETER_ADDED", "Request parameter added", path, method, "request", comp, sev,
                     ptr_old, ptr_new, None, {"name": name, "in": location, "required": required},
                     f"A {'required' if required else 'optional'} {location} parameter '{name}' was added.",
                     "Older clients may fail if the new parameter is required and they do not send it.",
                     "Test existing requests without the parameter; update clients if it is required.")
            else:
                required_old = bool(pa.get("required")) or location == "path"
                required_new = bool(pb.get("required")) or location == "path"
                if not required_old and required_new:
                    emit("REQUEST_PARAMETER_NEWLY_REQUIRED", "Request parameter became required", path, method, "request", "Breaking", "High",
                         ptr_old, ptr_new, {"name": name, "required": False}, {"name": name, "required": True},
                         f"The {location} parameter '{name}' is now required.",
                         "Older clients may omit it and receive a validation error.",
                         "Update callers and test requests that omit the parameter.")
                elif required_old and not required_new:
                    emit("REQUEST_PARAMETER_NO_LONGER_REQUIRED", "Request parameter is no longer required", path, method, "request", "Non-breaking", "Low",
                         ptr_old, ptr_new, {"name": name, "required": True}, {"name": name, "required": False},
                         f"The {location} parameter '{name}' is no longer mandatory.",
                         "The candidate API accepts requests that omit this parameter; existing requests remain valid under this rule.",
                         "Keep tests for both requests with and without this parameter.")
                schema_a, schema_b = pa.get("schema", {}), pb.get("schema", {})
                if schema_a is not None or schema_b is not None:
                    _schema_diffs(
                        schema_a, schema_b, side="request", path=path, method=method,
                        pointer_before=ptr_old + "/schema", pointer_after=ptr_new + "/schema",
                        old_doc=old_doc, new_doc=new_doc, emit=emit
                    )
                for option in ("style", "explode", "allowReserved", "allowEmptyValue", "content"):
                    if pa.get(option) != pb.get(option) and (option in pa or option in pb):
                        emit(
                            "PARAMETER_SERIALIZATION_CHANGED", "Parameter serialization changed", path, method,
                            "request", "Needs Review", "Medium", ptr_old + "/" + option, ptr_new + "/" + option,
                            pa.get(option), pb.get(option),
                            f"The parameter's {option} setting changed.",
                            "Clients may serialize the same parameter value differently on the wire.",
                            "Review generated client serialization and test actual request URLs or headers."
                        )

        # Request body compatibility
        rb_old = _resolve(old_op.get("requestBody"), old_doc)
        rb_new = _resolve(new_op.get("requestBody"), new_doc)
        if isinstance(rb_old, dict) and isinstance(rb_new, dict):
            if not rb_old.get("required", False) and rb_new.get("required", False):
                emit("REQUEST_BODY_NEWLY_REQUIRED", "Request body became required", path, method, "request", "Breaking", "High",
                     op_old_ptr + "/requestBody", op_new_ptr + "/requestBody", False, True,
                     "The operation now requires a request body.",
                     "Existing callers that send no body may fail validation.",
                     "Update callers and test requests that omit the body.")
            elif rb_old.get("required", False) and not rb_new.get("required", False):
                emit("REQUEST_BODY_NO_LONGER_REQUIRED", "Request body is no longer required", path, method, "request", "Non-breaking", "Low",
                     op_old_ptr + "/requestBody", op_new_ptr + "/requestBody", True, False,
                     "The operation no longer requires a request body.",
                     "The candidate contract accepts requests that omit a body; existing requests remain acceptable under this rule.",
                     "Retain tests for body and no-body request variants.")
            _compare_media_content(
                old_op.get("requestBody"), new_op.get("requestBody"), side="request",
                path=path, method=method, pointer_before=op_old_ptr + "/requestBody",
                pointer_after=op_new_ptr + "/requestBody", old_doc=old_doc, new_doc=new_doc, emit=emit
            )
        elif isinstance(rb_old, dict) and rb_new is None:
            emit("REQUEST_BODY_REMOVED", "Request body removed", path, method, "request", "Breaking", "High",
                 op_old_ptr + "/requestBody", None, "request body", None,
                 "The operation no longer declares a request body.",
                 "Existing clients that send request data may no longer match the contract.",
                 "Review all callers and the new server behavior before release.")
        elif rb_old is None and isinstance(rb_new, dict):
            required = bool(rb_new.get("required", False))
            emit("REQUEST_BODY_ADDED_REQUIRED" if required else "REQUEST_BODY_ADDED_OPTIONAL",
                 "Required request body added" if required else "Optional request body added", path, method, "request",
                 "Breaking" if required else "Non-breaking", "High" if required else "Low",
                 None, op_new_ptr + "/requestBody", None, "required request body" if required else "optional request body",
                 "A request body declaration was added.",
                 "A required body can reject older callers that send no body; an optional body is additive under this rule.",
                 "Update callers if a body is required and test both body and no-body requests.")

        # Response status codes and payload schemas
        res_old = _resolve(old_op.get("responses", {}), old_doc)
        res_new = _resolve(new_op.get("responses", {}), new_doc)
        if isinstance(res_old, dict) and isinstance(res_new, dict):
            for status in sorted(set(res_old) | set(res_new), key=str):
                ra, rb = _resolve(res_old.get(status), old_doc), _resolve(res_new.get(status), new_doc)
                p_old = op_old_ptr + "/responses/" + str(status)
                p_new = op_new_ptr + "/responses/" + str(status)
                if ra is not None and rb is None:
                    emit("RESPONSE_STATUS_REMOVED", "Response status code removed", path, method, "response", "Needs Review", "Medium",
                         p_old, p_new, status, None,
                         f"Response status '{status}' is no longer documented.",
                         "Consumers may depend on this response path; actual impact depends on server behavior and alternatives.",
                         "Review client handling and documented response alternatives.")
                elif ra is None and rb is not None:
                    emit("RESPONSE_STATUS_ADDED", "Response status code added", path, method, "response", "Non-breaking", "Low",
                         p_old, p_new, None, status,
                         f"Response status '{status}' was added.",
                         "An additional response is documented; existing clients may need to handle it if returned.",
                         "Ensure clients handle the new status appropriately.")
                elif isinstance(ra, dict) and isinstance(rb, dict):
                    if ra.get("description") != rb.get("description") and ("description" in ra or "description" in rb):
                        emit("RESPONSE_DESCRIPTION_CHANGED", "Response description changed", path, method, "response",
                             "Non-breaking", "Low", p_old + "/description", p_new + "/description",
                             ra.get("description"), rb.get("description"),
                             "The response description changed.",
                             "This is documentation metadata and does not itself change the declared response payload.",
                             "Review the updated response documentation for clarity.")
                    _compare_media_content(
                        res_old.get(status), res_new.get(status), side="response", path=path, method=method,
                        pointer_before=p_old, pointer_after=p_new, old_doc=old_doc, new_doc=new_doc, emit=emit
                    )
                    for metadata_key in ("headers", "links"):
                        if ra.get(metadata_key) != rb.get(metadata_key) and (metadata_key in ra or metadata_key in rb):
                            emit(
                                "RESPONSE_METADATA_CHANGED", "Response metadata changed", path, method, "response",
                                "Needs Review", "Medium", p_old + "/" + metadata_key, p_new + "/" + metadata_key,
                                ra.get(metadata_key), rb.get(metadata_key),
                                f"The response {metadata_key} definition changed.",
                                "Response headers or links can be part of the contract consumed by clients.",
                                "Review affected headers, link expressions and downstream consumers."
                            )

        # Security is flagged for review instead of claiming to understand all security semantics.
        if ("security" in old_op or "security" in new_op) and old_op.get("security", old_doc.get("security")) != new_op.get("security", new_doc.get("security")):
            emit("SECURITY_REQUIREMENT_CHANGED", "Security requirement changed", path, method, "security", "Needs Review", "High",
                 op_old_ptr + "/security", op_new_ptr + "/security",
                 old_op.get("security", old_doc.get("security")), new_op.get("security", new_doc.get("security")),
                 "The operation's security requirements changed.",
                 "Existing clients may need different credentials or scopes; compatibility depends on the exact scheme and policy.",
                 "Review authentication flows, scopes and client credential configuration before release.")

        if old_op.get("operationId") != new_op.get("operationId") and ("operationId" in old_op or "operationId" in new_op):
            emit("OPERATION_ID_CHANGED", "Operation ID changed", path, method, "operation", "Needs Review", "Low",
                 op_old_ptr + "/operationId", op_new_ptr + "/operationId", old_op.get("operationId"), new_op.get("operationId"),
                 "The operationId was added, removed or changed.",
                 "Generated SDK method names or references may change even if the HTTP route remains the same.",
                 "Review generated clients, SDK names and code references.")

        for descriptive_key in ("summary", "description"):
            if old_op.get(descriptive_key) != new_op.get(descriptive_key) and (descriptive_key in old_op or descriptive_key in new_op):
                emit("OPERATION_DESCRIPTION_CHANGED", f"Operation {descriptive_key} changed", path, method, "operation",
                     "Non-breaking", "Low", op_old_ptr + "/" + descriptive_key, op_new_ptr + "/" + descriptive_key,
                     old_op.get(descriptive_key), new_op.get(descriptive_key),
                     f"The operation {descriptive_key} changed.",
                     "This is descriptive metadata and does not itself alter the request or response contract.",
                     "Review generated documentation and user-facing API descriptions.")

        for metadata_key in ("callbacks", "servers", "deprecated"):
            if old_op.get(metadata_key) != new_op.get(metadata_key) and (metadata_key in old_op or metadata_key in new_op):
                emit(
                    "OPERATION_METADATA_CHANGED", "Operation metadata changed", path, method, "operation",
                    "Needs Review", "Medium", op_old_ptr + "/" + metadata_key, op_new_ptr + "/" + metadata_key,
                    old_op.get(metadata_key), new_op.get(metadata_key),
                    f"The operation's {metadata_key} declaration changed.",
                    "This metadata can affect SDK generation, routing, callbacks or the set of operations clients should use.",
                    "Review generated clients and runtime behavior for this operation."
                )

    # Stable ordering and aggregate values
    order = {"Breaking": 0, "Needs Review": 1, "Non-breaking": 2}
    findings.sort(key=lambda f: (order.get(f["compatibility"], 9), {"High": 0, "Medium": 1, "Low": 2}.get(f["severity"], 9), f["path"], f["method"], f["rule_id"], f["id"]))
    counts = Counter(f["compatibility"] for f in findings)
    severity_counts = Counter(f["severity"] for f in findings)
    if counts["Breaking"]:
        gate = "BLOCK"
        gate_reason = "At least one definite breaking change was detected by the supported rule set."
    elif counts["Needs Review"]:
        gate = "REVIEW_REQUIRED"
        gate_reason = "No definite breaking change was detected, but one or more findings require manual review."
    else:
        gate = "NO_DETECTED_BREAKING_CHANGES"
        gate_reason = "No definite breaking changes were detected by the supported rules. This is not a guarantee of runtime compatibility."

    return {
        "baseline": {"file_name": baseline_name, "title": old_doc.get("info", {}).get("title", "Baseline API"), "version": old_doc.get("info", {}).get("version", "unknown"), "openapi": old_doc.get("openapi")},
        "candidate": {"file_name": candidate_name, "title": new_doc.get("info", {}).get("title", "Candidate API"), "version": new_doc.get("info", {}).get("version", "unknown"), "openapi": new_doc.get("openapi")},
        "summary": {"total": len(findings), "breaking": counts["Breaking"], "non_breaking": counts["Non-breaking"], "needs_review": counts["Needs Review"], "high": severity_counts["High"], "medium": severity_counts["Medium"], "low": severity_counts["Low"]},
        "release_gate": {"status": gate, "reason": gate_reason},
        "findings": findings,
        "engine": {"name": "ContractSentry Deterministic Engine", "rule_set_version": "ruleset-1.2", "supported_openapi": ["3.0.x", "3.1.x"]},
        "limitations": [
            "Specification analysis cannot prove runtime behavior or identify actual consumers without dependency or traffic data.",
            "This release supports a practical OpenAPI 3.0.x/3.1.x subset; advanced schema semantics may require manual review.",
            "Remote $ref resolution is disabled. Local references are resolved where supported.",
            "A clear result means no breaking change was detected by supported rules, not a guarantee that release is safe."
        ]
    }


def _test_scenarios(rule: str, path: str, method: str, direction: str) -> list[str]:
    if rule == "OPERATION_REMOVED":
        return [f"Call the old route {method} {path} from each known consumer.", "Verify client behavior for the new response and migration path."]
    if "NEWLY_REQUIRED" in rule or "REQUIRED" in rule:
        return ["Replay a baseline request that omits the newly required value.", "Verify validation behavior and update request-producing clients."]
    if "PROPERTY_REMOVED" in rule:
        return ["Replay a representative baseline response/request payload.", "Check every consumer or validator that reads or sends the removed property."]
    if "TYPE_CHANGED" in rule:
        return ["Test representative values of the old and new types.", "Check serialization, deserialization and generated-client behavior."]
    if "ENUM" in rule:
        return ["Test every removed or newly added enum value.", "Check strict enum deserializers and fallback handling."]
    if "SECURITY" in rule:
        return ["Test authentication with existing credentials and scopes.", "Verify token refresh, authorization failures and updated permissions."]
    return [f"Run a contract test for {method} {path} ({direction}).", "Review consumers and compare actual behavior with the documented contract."]


def build_explanations(report: dict[str, Any]) -> dict[str, Any]:
    """Deterministic fallback guidance; no external AI provider is called by default."""
    explanations = []
    for item in report.get("findings", []):
        explanations.append({
            "finding_id": item["id"],
            "plain_language": item["summary"],
            "possible_impact": item["possible_impact"],
            "migration_steps": [item["recommended_action"], *item["test_scenarios"]],
            "assumptions": ["Impact is inferred from the OpenAPI contract, not observed production traffic."],
            "limitations": ["Actual consumer behavior and runtime validation are not known from the specification alone."],
            "source": "deterministic-fallback"
        })
    return {"provider_status": "not_configured", "mode": "deterministic-fallback", "explanations": explanations}
