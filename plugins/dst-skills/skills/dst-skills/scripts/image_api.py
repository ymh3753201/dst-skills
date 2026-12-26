#!/usr/bin/env python3
"""Reference-image transport for explicitly configured OpenAI-compatible APIs."""

import argparse
import base64
import hashlib
import io
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image

from project_contract import (
    DEFAULT_IMAGE_API_MODEL,
    _execution_manifest_sha256,
    validate_generation_config,
    validate_project,
    validate_readable_plan,
)


def _local_path(root, relative):
    path = (Path(root) / relative).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError("path-outside-project")
    return path


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def prepare_request(project, page_id, project_dir):
    """Build a reference edit locally; never contact a provider or print bytes."""
    errors = validate_generation_config(project)
    if errors:
        raise ValueError(";".join(errors))
    config = project.get("generation_config", {})
    if config.get("channel") != "openai_images_api":
        raise ValueError("explicit-api-channel-required")
    page = next((p for p in project.get("pages", []) if p.get("id") == page_id), None)
    if not page:
        raise ValueError("unknown-page")
    refs = page.get("references", [])
    if not refs or len(refs) > 16 or len(set(refs)) != len(refs):
        raise ValueError("reference-images-required:1-to-16-unique-assets")
    assets = {asset["id"]: asset for asset in project.get("source_assets", [])}
    files = []
    for asset_id in refs:
        if asset_id not in assets:
            raise ValueError("unknown-reference-asset")
        asset = assets[asset_id]
        data = _local_path(project_dir, asset["file"]).read_bytes()
        if _sha(data) != asset.get("sha256"):
            raise ValueError("source-asset-sha256-mismatch")
        with Image.open(io.BytesIO(data)) as image:
            fmt = image.format
            image.verify()
        mime = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}.get(fmt)
        if not mime or len(data) >= 20 * 1024 * 1024:
            raise ValueError("reference-must-be-png-jpeg-webp-under-20MiB")
        # Numbered neutral names avoid leaking original filenames to providers.
        files.append((f"reference-{len(files) + 1}.{fmt.lower()}", mime, data))
    fields = {"model": config.get("model", DEFAULT_IMAGE_API_MODEL),
              "prompt": page.get("prompt", ""), "size": page.get("size", ""),
              "quality": config.get("quality", "high"), "n": 1, "output_format": "png"}
    if not fields["prompt"]:
        raise ValueError("compiled-page-prompt-required")
    try:
        width, height = map(int, fields["size"].split("x"))
        if (min(width, height) <= 0 or width % 16 or height % 16
                or max(width, height) > 3840 or max(width, height) / min(width, height) > 3
                or not 655360 <= width * height <= 8294400):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValueError("api-size-not-supported-by-gpt-image-2.5") from None
    request_format = config.get("request_format", "multipart")
    if request_format == "json":
        fields["images"] = [{"image_url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}
                            for _, mime, data in files]
        body = json.dumps(fields, ensure_ascii=False).encode()
        content_type = "application/json"
    else:
        boundary = "dst-" + uuid.uuid4().hex
        chunks = []
        for key, value in fields.items():
            chunks.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n').encode())
        for name, mime, data in files:
            chunks.append((f'--{boundary}\r\nContent-Disposition: form-data; name="image[]"; filename="{name}"\r\nContent-Type: {mime}\r\n\r\n').encode() + data + b"\r\n")
        chunks.append(f"--{boundary}--\r\n".encode())
        body = b"".join(chunks)
        content_type = f"multipart/form-data; boundary={boundary}"
    return {"endpoint": "/images/edits", "model": fields["model"], "body": body,
            "content_type": content_type, "request_format": request_format,
            "source_asset_ids": list(refs), "size": fields["size"]}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http(method, url, headers, body=None):
    # One attempt only. Redirects must not forward API credentials elsewhere.
    request = Request(url, data=body, headers=headers, method=method)
    with build_opener(_NoRedirect()).open(request, timeout=300) as response:
        return response.read(), {k.lower(): v for k, v in response.headers.items()}


def _credentials(config):
    base = config.get("base_url", "").rstrip("/")
    if not base:
        raise ValueError("api-base-url-required-before-confirmation")
    if base.endswith(("/images/edits", "/images/generations", "/responses")):
        raise ValueError("base-url-must-be-api-root-usually-ending-v1")
    # The root must include /v1 when the relay documents it. Never append it twice.
    key = os.environ.get(config.get("api_key_env", "DST_IMAGE_API_KEY"), "")
    if not key:
        raise ValueError("missing-api-key-environment-variable")
    return base, {"Authorization": "Bearer " + key}


def _write_json(path, value, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
    else:
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)


def execute(project_path, page_id, *, submit=False, check_model=False, authorization_ref=""):
    """Dry-run by default; submit exactly one approved page with an audit receipt."""
    project_path = Path(project_path).resolve()
    root = project_path.parent
    project = json.loads(project_path.read_text(encoding="utf-8"))
    prepared = prepare_request(project, page_id, root)
    summary = {key: prepared[key] for key in ("endpoint", "model", "source_asset_ids", "size", "request_format")}
    summary["status"] = "dry_run"
    config = project["generation_config"]
    if submit and check_model:
        raise ValueError("choose-check-model-or-submit")
    if not submit and not check_model:
        return summary
    if check_model:
        base, headers = _credentials(config)
        try:
            raw, _ = _http("GET", base + "/models", headers)
            ids = [item.get("id") for item in json.loads(raw).get("data", [])]
        except Exception:
            raise ValueError("model-list-unavailable-consult-provider-docs-no-generation-sent") from None
        if prepared["model"] not in ids:
            raise ValueError("configured-model-not-listed-no-generation-sent")
        summary["status"] = "model_listed_edit_unverified"
        return summary
    if not authorization_ref.strip():
        raise ValueError("paid-authorization-required")
    confirmation = project.get("confirmation", {})
    if confirmation.get("status") != "confirmed":
        raise ValueError("generation-requires-confirmed-plan")
    if confirmation.get("execution_manifest_sha256") != _execution_manifest_sha256(project):
        raise ValueError("execution-manifest-changed-after-confirmation")
    plan = _local_path(root, project.get("plan_document", "plan.md"))
    if not plan.is_file() or _sha(plan.read_bytes()) != confirmation.get("plan_sha256"):
        raise ValueError("confirmed-plan-document-sha256-mismatch")
    errors = validate_project(project)
    if project.get("skill_version") == "8.5.0":
        errors.extend(validate_readable_plan(plan))
    if errors:
        raise ValueError(";".join(errors))
    try:
        confirmed_at = datetime.fromisoformat(confirmation["confirmed_at"].replace("Z", "+00:00"))
        if confirmed_at.tzinfo is None or confirmed_at >= datetime.now(timezone.utc):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError("valid-past-confirmation-time-required") from None
    page = next(p for p in project["pages"] if p["id"] == page_id)
    if not page.get("output"):
        raise ValueError("page-output-path-required")
    output = _local_path(root, page["output"])
    if output.suffix.lower() != ".png":
        raise ValueError("api-output-path-must-use-png")
    if output.exists():
        raise ValueError("output-already-exists-use-reviewed-new-attempt-path")
    base, headers = _credentials(config)
    # A single in-flight project lock also protects concurrent page writes.
    lock = root / ".image-api-submit.lock"
    try:
        with lock.open("x", encoding="utf-8") as handle:
            handle.write("Submission may have been sent; inspect requests before removing this lock.\n")
    except FileExistsError:
        raise ValueError("submission-lock-exists-inspect-prior-receipts") from None
    receipt_path = None
    try:
        attempts = []
        for path in (root / "requests").glob("*.json"):
            previous = json.loads(path.read_text(encoding="utf-8"))
            if previous.get("page_id") == page_id:
                attempts.append(previous)
        # A retry needs a new explicit message reference, even after a timeout.
        if any(r.get("authorization_ref") == authorization_ref for r in attempts):
            raise ValueError("authorization-already-used-new-paid-approval-required")
        attempt = len(attempts) + 1
        client_id = "dst-" + uuid.uuid4().hex
        receipt_path = root / "requests" / (client_id + ".json")
        receipt = dict(summary, status="submitting", page_id=page_id, attempt=attempt,
                       authorization_ref=authorization_ref, client_request_id=client_id,
                       api_base_url=base, prompt_sha256=_sha(page["prompt"].encode()),
                       plan_sha256=confirmation["plan_sha256"],
                       submitted_at=datetime.now(timezone.utc).isoformat())
        _write_json(receipt_path, receipt, exclusive=True)
        headers.update({"Content-Type": prepared["content_type"], "X-Client-Request-Id": client_id})
        try:
            raw, response_headers = _http("POST", base + prepared["endpoint"], headers, prepared["body"])
        except HTTPError as error:
            receipt.update(status="http_error_no_retry", http_status=error.code,
                           request_id=error.headers.get("x-request-id") if error.headers else None)
            _write_json(receipt_path, receipt)
            raise ValueError("api-http-error-see-receipt-no-retry") from None
        except Exception:
            receipt["status"] = "submission_unknown"
            _write_json(receipt_path, receipt)
            raise ValueError("submission-unknown-see-receipt-do-not-resend") from None
        try:
            response = json.loads(raw)
            receipt.update(request_id=response_headers.get("x-request-id"),
                           returned_model=response.get("model"),
                           provider_task_id=response.get("id") or response.get("task_id"))
            _write_json(receipt_path, receipt)
            data = response["data"]
            if not isinstance(data, list) or len(data) != 1:
                raise ValueError("expected-one-synchronous-image")
            item = data[0]
            if item.get("b64_json"):
                image_bytes = base64.b64decode(item["b64_json"], validate=True)
            elif item.get("url"):
                url = item["url"]
                parsed = urlsplit(url)
                if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                    raise ValueError("invalid-result-url")
                # Signed result URLs are never stored; no API key on downloads.
                image_bytes, _ = _http("GET", url, {})
            else:
                raise ValueError("missing-image-data")
            with Image.open(io.BytesIO(image_bytes)) as image:
                actual_size, image_format = image.size, image.format
                image.verify()
            if image_format != "PNG":
                raise ValueError("provider-did-not-return-requested-png")
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as handle:
                handle.write(image_bytes)
            generated_at = datetime.now(timezone.utc).isoformat()
            record = {"page_id": page_id, "tool": "openai_images_api", "model": prepared["model"],
                      "returned_model": response.get("model"), "api_base_url": base,
                      "endpoint": prepared["endpoint"], "request_format": prepared["request_format"],
                      "request_id": response_headers.get("x-request-id") or client_id,
                      "client_request_id": client_id, "request_id_source": "provider" if response_headers.get("x-request-id") else "client",
                      "generated_at": generated_at, "prompt": page["prompt"],
                      "source_asset_ids": prepared["source_asset_ids"], "output": page["output"],
                      "output_sha256": _sha(image_bytes), "post_processing": [], "attempt": attempt,
                      "prompt_sha256": receipt["prompt_sha256"], "plan_sha256": receipt["plan_sha256"]}
            # Receipts retain every attempt; the contract log selects the current image.
            project["generation_log"] = [r for r in project.get("generation_log", []) if r.get("page_id") != page_id] + [record]
            _write_json(project_path, project)
            expected_size = tuple(map(int, prepared["size"].split("x")))
            expected_models = {prepared["model"], config.get("canonical_model", prepared["model"])}
            mismatch = actual_size != expected_size or response.get("model", prepared["model"]) not in expected_models
            receipt.update(status="output_mismatch_pending_review" if mismatch else "generated_pending_visual_review",
                           output=page["output"], output_sha256=_sha(image_bytes), actual_size=list(actual_size))
            _write_json(receipt_path, receipt)
            return receipt
        except Exception:
            receipt["status"] = "response_unusable_no_retry"
            _write_json(receipt_path, receipt)
            raise ValueError("response-unusable-see-receipt-do-not-resend") from None
    finally:
        lock.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_json")
    parser.add_argument("--page", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--submit", action="store_true")
    mode.add_argument("--check-model", action="store_true")
    parser.add_argument("--authorization-ref", default="")
    args = parser.parse_args()
    try:
        result = execute(args.project_json, args.page, submit=args.submit,
                         check_model=args.check_model, authorization_ref=args.authorization_ref)
    except (ValueError, OSError) as error:
        # Local path errors may expose private names; only stable errors for IO.
        raise SystemExit(str(error) if isinstance(error, ValueError) else "local-file-error") from None
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
