#!/usr/bin/env python3
"""Generate the compact, deterministic ITAMbox OpenAPI contract fixture."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

BUILT_IN_APPS = (
    "assets",
    "compliance",
    "core",
    "extras",
    "inventory",
    "licenses",
    "organization",
    "procurement",
    "software",
    "subscriptions",
    "users",
)
HTTP_METHODS = ("get", "post", "put", "patch", "delete", "options", "head")
PINNED_COMPONENT_SCHEMAS = (
    # 1.3.0 baseline: defaulted asset_tag, nullable license, custody-receipt reads.
    "AssetResource",
    "AssetResourceRequest",
    "PatchedAssetResourceRequest",
    "CustodyReceipt",
    "LicenseSeatAssignment",
    # 1.4.0 discovery upsert request/response surface and its enums.
    "DiscoveryUpsertInputRequest",
    "DiscoveryItemRequest",
    "DiscoveryInstalledSoftwareRequest",
    "DiscoverySpecificationPatchRequest",
    "DiscoveryUpsertResponse",
    "DiscoverySummaryResponse",
    "DiscoveryResultResponse",
    "DiscoveryConflictResponse",
    "DiscoveryConflictCandidateResponse",
    "DiscoveryErrorResponse",
    "DiscoveryTenantResponse",
    "DiscoverySoftwareSummaryResponse",
    "ActionEnum",
    "ModeEnum",
    "SoftwareSyncModeEnum",
    # 1.4.0 webhook payload profiles and wire formats.
    "WebhookEndpoint",
    "WebhookEndpointRequest",
    "PatchedWebhookEndpointRequest",
    "WebhookDelivery",
    "WebhookPayloadProfileEnum",
    "WebhookPayloadFormatEnum",
    # 1.4.0 nullable component specification payloads.
    "Component",
    "ComponentRequest",
    "PatchedComponentRequest",
)
PINNED_ABSENT_COMPONENT_SCHEMAS = (
    "CustodyReceiptRequest",
    "PatchedCustodyReceiptRequest",
)


def _parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema-path", type=Path, required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument(
        "--output",
        type=Path,
        default=root / "tests" / "fixtures" / "openapi_contract.json",
    )
    return parser.parse_args()


def _resolve_parameter(parameter: Any, document: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(parameter, dict):
        raise ValueError("OpenAPI parameter must be an object")
    reference = parameter.get("$ref")
    if reference is None:
        return parameter
    prefix = "#/components/parameters/"
    if not reference.startswith(prefix):
        raise ValueError(f"Only local parameter references are supported: {reference}")
    name = reference.removeprefix(prefix)
    resolved = document.get("components", {}).get("parameters", {}).get(name)
    if not isinstance(resolved, dict):
        raise ValueError(f"Unknown OpenAPI parameter reference: {reference}")
    return _resolve_parameter(resolved, document)


def _parameter_names(path_item: dict[str, Any], method: str, document: dict[str, Any]) -> list[str]:
    names: list[str] = []
    parameters = [
        *path_item.get("parameters", []),
        *path_item.get(method, {}).get("parameters", []),
    ]
    for parameter in parameters:
        resolved = _resolve_parameter(parameter, document)
        name = resolved.get("name")
        if isinstance(name, str) and name not in names:
            names.append(name)
    return names


def _methods(path_item: dict[str, Any]) -> list[str]:
    return [method.upper() for method in HTTP_METHODS if method in path_item]


def _operation_summary(
    path: str, path_item: dict[str, Any], document: dict[str, Any]
) -> dict[str, Any]:
    get_operation = path_item.get("get")
    method = (
        "get"
        if isinstance(get_operation, dict)
        else next((candidate for candidate in HTTP_METHODS if candidate in path_item), None)
    )
    parameters = _parameter_names(path_item, method, document) if method else []
    return {"path": path, "methods": _methods(path_item), "parameters": parameters}


def build_contract(
    document: dict[str, Any], source_sha: str, *, schema_sha256: str
) -> dict[str, Any]:
    paths = document.get("paths")
    if not isinstance(paths, dict):
        raise ValueError("OpenAPI document has no paths mapping")

    resources: dict[str, dict[str, Any]] = {app: {} for app in BUILT_IN_APPS}
    actions: list[dict[str, str]] = []
    collection_actions: list[dict[str, str]] = []
    for path in sorted(paths):
        parts = path.strip("/").split("/")
        if len(parts) < 3 or parts[0] != "api" or parts[1] not in resources:
            continue
        app, resource = parts[1], parts[2]
        path_item = paths[path]
        if not isinstance(path_item, dict):
            continue
        if len(parts) == 3 and "{" not in resource:
            resources[app].setdefault("__paths", {})[path] = path_item
        elif len(parts) == 4 and parts[3] == "{id}" and "{" not in resource:
            resources[app].setdefault("__details", {})[resource] = (path, path_item)
        elif len(parts) == 4 and "{" not in resource and "{" not in parts[3]:
            for method in HTTP_METHODS:
                if method in path_item:
                    collection_actions.append(
                        {
                            "app": app,
                            "resource": resource,
                            "name": parts[3],
                            "method": method.upper(),
                            "path": path,
                        }
                    )
        elif len(parts) >= 5 and parts[3] == "{id}" and "{" not in resource:
            if any("{" in part for part in parts[4:]):
                continue
            action_name = "/".join(parts[4:])
            for method in HTTP_METHODS:
                if method in path_item:
                    actions.append(
                        {
                            "app": app,
                            "resource": resource,
                            "name": action_name,
                            "method": method.upper(),
                            "path": path,
                        }
                    )

    normalized_resources: dict[str, dict[str, Any]] = {app: {} for app in BUILT_IN_APPS}
    for app, app_paths in resources.items():
        collections = app_paths.get("__paths", {})
        details = app_paths.get("__details", {})
        for path in sorted(collections):
            resource = path.strip("/").split("/")[2]
            entry: dict[str, Any] = {
                "collection": _operation_summary(path, collections[path], document)
            }
            detail = details.get(resource)
            if detail is not None:
                detail_path, detail_item = detail
                entry["detail"] = _operation_summary(detail_path, detail_item, document)
            normalized_resources[app][resource] = entry
        for resource, (detail_path, detail_item) in sorted(details.items()):
            if resource not in normalized_resources[app]:
                normalized_resources[app][resource] = {
                    "detail": _operation_summary(detail_path, detail_item, document)
                }

    components = document.get("components", {}).get("schemas", {})
    missing = [name for name in PINNED_COMPONENT_SCHEMAS if name not in components]
    if missing:
        raise ValueError("Pinned component schemas are missing: " + ", ".join(missing))
    return {
        "source": {
            "repository": "itambox-community/itambox-webapp",
            "sha": source_sha,
            "schema_sha256": schema_sha256,
            "openapi": document.get("openapi"),
            "version": document.get("info", {}).get("version"),
        },
        "component_schemas": {
            name: components[name] for name in PINNED_COMPONENT_SCHEMAS if name in components
        },
        "absent_component_schemas": [
            name for name in PINNED_ABSENT_COMPONENT_SCHEMAS if name not in components
        ],
        "apps": list(BUILT_IN_APPS),
        "resources": normalized_resources,
        "actions": sorted(actions, key=lambda item: (item["path"], item["method"])),
        "collection_actions": sorted(
            collection_actions, key=lambda item: (item["path"], item["method"])
        ),
    }


def main() -> None:
    args = _parse_args()
    schema_bytes = args.schema_path.read_bytes()
    document = yaml.safe_load(schema_bytes)
    contract = build_contract(
        document,
        args.source_sha,
        schema_sha256=hashlib.sha256(schema_bytes).hexdigest(),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(contract, indent=2, ensure_ascii=False, sort_keys=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
