import base64
import copy
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import image_api
from project_contract import _execution_manifest_sha256, validate_project
from compile_prompts import compile_page_prompt
from test_v7_project_contract import planned_project, generation_record
from test_v8_strategy_contract import v80_project


def api_project():
    project = planned_project()
    project["generation_config"] = {
        "channel": "openai_images_api",
        "base_url": "https://relay.example/v1",
        "model": "gpt-image-2.5-sunburst",
    }
    project["pages"][0]["output"] = "images/page-01.png"
    return project


class ImageAPIContractTests(unittest.TestCase):
    def test_default_template_does_not_select_paid_api(self):
        project = json.loads((ROOT / "templates/project_template.json").read_text())
        self.assertNotEqual(project.get("generation_config", {}).get("channel"), "openai_images_api")
        self.assertEqual(validate_project(project), [])

    def test_skill_explicitly_prioritizes_builtin_for_official_accounts(self):
        skill = (ROOT / "SKILL.md").read_text()
        self.assertIn("默认优先使用 Codex 自带生图能力", skill)
        self.assertIn("官方账号且具备内置生图能力", skill)
        self.assertIn("只有用户明确选择第三方图片 API", skill)
        self.assertIn("切换到付费 API 需要用户明确授权", skill)

    def test_builtin_legacy_project_remains_valid(self):
        self.assertEqual(validate_project(planned_project()), [])

    def test_api_config_is_valid_before_generation(self):
        self.assertEqual(validate_project(api_project()), [])

    def test_unknown_channel_is_not_silently_ignored(self):
        project = api_project()
        project["generation_config"]["channel"] = "typo"
        self.assertIn("generation-config:unsupported-channel", validate_project(project))

    def test_alias_requires_explicit_canonical_model_and_evidence(self):
        project = api_project()
        project["generation_config"]["model"] = "image2.5"
        self.assertIn("generation-config:unverified-model-alias", validate_project(project))
        project["generation_config"].update(
            canonical_model="gpt-image-2.5-sunburst",
            model_evidence="https://relay.example/docs/image-alias",
        )
        self.assertEqual(validate_project(project), [])

    def test_model_config_change_invalidates_execution_hash(self):
        project = api_project()
        before = _execution_manifest_sha256(project)
        project["generation_config"]["model"] = "gpt-image-2.5-flare"
        self.assertNotEqual(before, _execution_manifest_sha256(project))

    def test_api_generation_cannot_claim_builtin_tool(self):
        project = api_project()
        project["generation_log"] = [generation_record("a" * 64)]
        self.assertIn("page-01:generation-channel-mismatch", validate_project(project))

    def test_api_record_requires_exact_configured_model_and_references(self):
        project = api_project()
        record = generation_record("a" * 64)
        record.update(tool="openai_images_api", model="gpt-image-2.5-flare",
                      endpoint="/images/edits", source_asset_ids=[])
        project["generation_log"] = [record]
        errors = validate_project(project)
        self.assertIn("page-01:api-request-model-mismatch", errors)
        self.assertIn("page-01:api-reference-input-mismatch", errors)

    def test_api_record_is_accepted_without_builtin_tool_restriction(self):
        project = api_project()
        record = generation_record("a" * 64)
        record.update(tool="openai_images_api", model="gpt-image-2.5-sunburst",
                      endpoint="/images/edits", request_format="multipart")
        project["generation_log"] = [record]
        self.assertEqual(validate_project(project), [])

    def test_server_reported_wrong_model_cannot_pass(self):
        project = api_project()
        record = generation_record("a" * 64)
        record.update(tool="openai_images_api", model="gpt-image-2.5-sunburst",
                      endpoint="/images/edits", request_format="multipart",
                      returned_model="other-model")
        project["generation_log"] = [record]
        self.assertIn("page-01:api-returned-model-mismatch", validate_project(project))

    def test_api_3840_edge_is_allowed_by_current_model_contract(self):
        project = v80_project()
        project["generation_config"] = api_project()["generation_config"]
        project["target"]["placements"][2].update(selected_size="3840x2160", aspect_ratio="16:9")
        for page in project["pages"]:
            if page["placement_id"] == "detail-module":
                page["size"] = "3840x2160"
        errors = validate_project(project)
        self.assertNotIn("detail-module:image2-size-edge-too-long:3840x2160", errors)

    def test_inline_credentials_are_rejected(self):
        project = api_project()
        project["generation_config"]["api_key"] = "not-a-real-key"
        self.assertIn("generation-config:unsupported-field-use-env-for-secrets", validate_project(project))

    def test_base_url_with_embedded_credentials_is_rejected(self):
        project = api_project()
        project["generation_config"]["base_url"] = "https://user:secret@relay.example/v1"
        self.assertIn("generation-config:invalid-base-url", validate_project(project))

    def test_api_base_url_is_required_in_confirmable_config(self):
        project = api_project()
        del project["generation_config"]["base_url"]
        self.assertIn("generation-config:invalid-base-url", validate_project(project))

    def test_invalid_configuration_field_types_return_errors(self):
        for field in ("channel", "request_format", "quality", "canonical_model"):
            project = api_project()
            project["generation_config"][field] = []
            self.assertTrue(validate_project(project), field)

    def test_base_url_trailing_slash_is_not_a_different_provider(self):
        project = api_project()
        project["generation_config"]["base_url"] += "/"
        record = generation_record("a" * 64)
        record.update(tool="openai_images_api", model="gpt-image-2.5-sunburst",
                      endpoint="/images/edits", request_format="multipart",
                      api_base_url="https://relay.example/v1")
        project["generation_log"] = [record]
        self.assertEqual(validate_project(project), [])

    def test_configuration_template_parses_under_real_validator(self):
        project = api_project()
        project["generation_config"] = json.loads((ROOT / "templates/image_api_config.json").read_text())
        self.assertEqual(validate_project(project), [])

    def test_api_prompt_labels_uploaded_reference_order_and_roles(self):
        project = json.loads((ROOT / "templates/project_template.json").read_text())
        project["generation_config"] = api_project()["generation_config"]
        asset = project["source_assets"][0]
        page = project["pages"][0]
        prompt = compile_page_prompt(project, page)
        self.assertIn("图 1", prompt)
        self.assertIn(asset["id"], prompt)
        self.assertIn(asset["role"], prompt)


class ImageAPITransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "source").mkdir()
        Image.new("RGB", (32, 32), "blue").save(self.root / "source/front.png")
        self.project = api_project()
        self.project["source_assets"][0]["sha256"] = hashlib.sha256(
            (self.root / "source/front.png").read_bytes()).hexdigest()
        (self.root / "plan.md").write_text("approved plan", encoding="utf-8")
        self.project["confirmation"].update(
            status="confirmed", confirmed_at="2020-01-01T00:00:00+00:00",
            plan_sha256=hashlib.sha256((self.root / "plan.md").read_bytes()).hexdigest(),
            execution_manifest_sha256=_execution_manifest_sha256(self.project),
        )
        self.project_path = self.root / "project.json"
        self.save()

    def save(self):
        self.project_path.write_text(json.dumps(self.project), encoding="utf-8")

    def prepare(self):
        return image_api.prepare_request(self.project, "page-01", self.root)

    def test_default_model_is_sunburst_for_reference_sensitive_products(self):
        del self.project["generation_config"]["model"]
        self.assertEqual(self.prepare()["model"], "gpt-image-2.5-sunburst")

    def test_multipart_really_contains_image_bytes_and_exact_model(self):
        request = self.prepare()
        self.assertEqual(request["endpoint"], "/images/edits")
        self.assertIn(b'gpt-image-2.5-sunburst', request["body"])
        self.assertIn(b'name="image[]"', request["body"])
        self.assertIn((self.root / "source/front.png").read_bytes(), request["body"])
        self.assertNotIn(b"input_fidelity", request["body"])

    def test_flare_is_preserved_for_reference_edit_too(self):
        self.project["generation_config"]["model"] = "gpt-image-2.5-flare"
        self.assertEqual(self.prepare()["model"], "gpt-image-2.5-flare")
        self.assertEqual(self.prepare()["endpoint"], "/images/edits")

    def test_verified_alias_is_sent_verbatim(self):
        self.project["generation_config"].update(
            model="openai/gpt-image-2.5-sunburst",
            canonical_model="gpt-image-2.5-sunburst",
            model_evidence="https://relay.example/models",
        )
        self.assertIn(b"openai/gpt-image-2.5-sunburst", self.prepare()["body"])

    def test_json_edits_use_real_data_urls(self):
        self.project["generation_config"]["request_format"] = "json"
        body = json.loads(self.prepare()["body"])
        self.assertTrue(body["images"][0]["image_url"].startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(body["images"][0]["image_url"].split(",")[1]),
                         (self.root / "source/front.png").read_bytes())

    def test_missing_or_changed_reference_stops_before_network(self):
        (self.root / "source/front.png").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "source-asset-sha256-mismatch"):
            self.prepare()

    def test_empty_references_cannot_become_text_only_generation(self):
        self.project["pages"][0]["references"] = []
        with self.assertRaisesRegex(ValueError, "reference-images-required"):
            self.prepare()

    def test_unsupported_size_stops_before_network_for_legacy_schema_too(self):
        self.project["pages"][0]["size"] = "1080x1440"
        with self.assertRaisesRegex(ValueError, "api-size-not-supported"):
            self.prepare()

    def test_api_3840_exact_boundary_is_not_rejected(self):
        self.project["pages"][0]["size"] = "3840x2160"
        self.assertEqual(self.prepare()["size"], "3840x2160")

    def test_dry_run_does_not_need_credentials_or_make_requests(self):
        with patch.object(image_api, "_http", side_effect=AssertionError("network")):
            summary = image_api.execute(self.project_path, "page-01")
        self.assertEqual(summary["status"], "dry_run")
        self.assertNotIn("body", summary)

    def test_submit_requires_paid_authorization(self):
        with self.assertRaisesRegex(ValueError, "paid-authorization-required"):
            image_api.execute(self.project_path, "page-01", submit=True)

    def test_changed_config_after_confirmation_cannot_submit(self):
        self.project["generation_config"]["model"] = "gpt-image-2.5-flare"
        self.save()
        with self.assertRaisesRegex(ValueError, "execution-manifest-changed"):
            image_api.execute(self.project_path, "page-01", submit=True, authorization_ref="user-message-1")

    def test_models_preflight_is_get_only_and_exact_match(self):
        with patch.dict(os.environ, DST_IMAGE_BASE_URL="https://relay.example/v1",
                        DST_IMAGE_API_KEY="test-only"), patch.object(
                image_api, "_http", return_value=(json.dumps({"data": [{"id": "gpt-image-2.5-sunburst"}]}).encode(), {})) as http:
            result = image_api.execute(self.project_path, "page-01", check_model=True)
        self.assertEqual(result["status"], "model_listed_edit_unverified")
        self.assertEqual(http.call_args.args[0], "GET")
        self.assertEqual(http.call_args.args[1], "https://relay.example/v1/models")

    def test_unlisted_model_does_not_trigger_paid_probe(self):
        with patch.dict(os.environ, DST_IMAGE_API_KEY="test-only"), patch.object(
                image_api, "_http", return_value=(b'{"data":[]}', {})) as http:
            with self.assertRaisesRegex(ValueError, "configured-model-not-listed"):
                image_api.execute(self.project_path, "page-01", check_model=True)
        self.assertEqual(http.call_count, 1)

    def test_http_error_sends_once_and_preserves_server_request_id(self):
        error = HTTPError("https://relay.example/v1/images/edits", 400, "bad", {"x-request-id": "req-failed"}, None)
        with patch.dict(os.environ, DST_IMAGE_API_KEY="test-only"), patch.object(
                image_api, "_http", side_effect=error) as http:
            with self.assertRaisesRegex(ValueError, "api-http-error"):
                image_api.execute(self.project_path, "page-01", submit=True, authorization_ref="user-message-1")
        receipt = json.loads(next((self.root / "requests").glob("*.json")).read_text())
        self.assertEqual(http.call_count, 1)
        self.assertEqual(receipt["request_id"], "req-failed")

    def test_unknown_attempt_cannot_reuse_same_paid_authorization(self):
        with patch.dict(os.environ, DST_IMAGE_API_KEY="test-only"), patch.object(image_api, "_http", side_effect=TimeoutError) as http:
            with self.assertRaises(ValueError):
                image_api.execute(self.project_path, "page-01", submit=True, authorization_ref="user-message-1")
            with self.assertRaisesRegex(ValueError, "authorization-already-used"):
                image_api.execute(self.project_path, "page-01", submit=True, authorization_ref="user-message-1")
        self.assertEqual(http.call_count, 1)

    def test_async_task_is_preserved_without_resubmission(self):
        with patch.dict(os.environ, DST_IMAGE_API_KEY="test-only"), patch.object(
                image_api, "_http", return_value=(b'{"task_id":"task-123"}', {"x-request-id":"req-123"})) as http:
            with self.assertRaisesRegex(ValueError, "response-unusable"):
                image_api.execute(self.project_path, "page-01", submit=True, authorization_ref="user-message-1")
        receipt = json.loads(next((self.root / "requests").glob("*.json")).read_text())
        self.assertEqual(receipt["provider_task_id"], "task-123")
        self.assertEqual(http.call_count, 1)

    def test_signed_result_url_download_never_sends_api_key_or_logs_url(self):
        image = io.BytesIO()
        Image.new("RGB", (1024, 1024), "blue").save(image, format="PNG")
        response = b'{"data":[{"url":"https://cdn.example/image?signature=private"}]}'
        with patch.dict(os.environ, DST_IMAGE_API_KEY="test-only"), patch.object(
                image_api, "_http", side_effect=[(response, {}), (image.getvalue(), {})]) as http:
            image_api.execute(self.project_path, "page-01", submit=True, authorization_ref="user-message-1")
        self.assertEqual(http.call_args_list[1].args[2], {})
        for path in (self.root / "requests").glob("*.json"):
            self.assertNotIn("signature", path.read_text())

    def test_wrong_output_dimensions_are_preserved_as_failed_candidate(self):
        image = io.BytesIO()
        Image.new("RGB", (512, 512), "blue").save(image, format="PNG")
        response = json.dumps({"data":[{"b64_json":base64.b64encode(image.getvalue()).decode()}]}).encode()
        with patch.dict(os.environ, DST_IMAGE_API_KEY="test-only"), patch.object(
                image_api, "_http", return_value=(response, {})):
            receipt = image_api.execute(self.project_path, "page-01", submit=True, authorization_ref="user-message-1")
        self.assertEqual(receipt["status"], "output_mismatch_pending_review")
        self.assertEqual((self.root / "images/page-01.png").read_bytes(), image.getvalue())

    def test_timeout_sends_once_and_preserves_unknown_receipt(self):
        with patch.dict(os.environ, DST_IMAGE_BASE_URL="https://relay.example/v1",
                        DST_IMAGE_API_KEY="test-only"), patch.object(
                image_api, "_http", side_effect=TimeoutError("unknown")) as http:
            with self.assertRaisesRegex(ValueError, "submission-unknown"):
                image_api.execute(self.project_path, "page-01", submit=True, authorization_ref="user-message-1")
        self.assertEqual(http.call_count, 1)
        receipts = list((self.root / "requests").glob("*.json"))
        self.assertEqual(len(receipts), 1)
        self.assertEqual(json.loads(receipts[0].read_text())["status"], "submission_unknown")

    def test_success_preserves_original_bytes_and_records_requested_model(self):
        image = io.BytesIO()
        Image.new("RGB", (1024, 1024), "blue").save(image, format="PNG")
        raw = image.getvalue()
        response = json.dumps({"data": [{"b64_json": base64.b64encode(raw).decode()}]}).encode()
        with patch.dict(os.environ, DST_IMAGE_BASE_URL="https://relay.example/v1",
                        DST_IMAGE_API_KEY="test-only"), patch.object(
                image_api, "_http", return_value=(response, {"x-request-id": "req-test"})):
            result = image_api.execute(self.project_path, "page-01", submit=True, authorization_ref="user-message-1")
        self.assertEqual(result["status"], "generated_pending_visual_review")
        self.assertEqual((self.root / "images/page-01.png").read_bytes(), raw)
        saved = json.loads(self.project_path.read_text())
        self.assertEqual(saved["generation_log"][0]["model"], "gpt-image-2.5-sunburst")
        self.assertIsNone(saved["generation_log"][0]["returned_model"])


if __name__ == "__main__":
    unittest.main()
