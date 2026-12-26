"""Editorial regression cases. No merchant photos or live image service needed."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_v84_visual_direction import ROOT, compile_all, plan, validate_project, _execution_manifest_sha256


def editorial(review=False):
    doc = plan(review)
    doc["skill_version"] = "8.5.0"
    for p in doc["pages"]:
        b = p["visual_brief"]
        if "callout" in b["content_modules"]:
            b["annotations"] = [
                {"text": point["text"], "target": target, "side": "right"}
                for point, target in zip(p["copy"]["supporting_points"], ("扶手上缘", "弧轨前端"))
            ]
    compile_all(doc)
    if review:
        doc["confirmation"]["execution_manifest_sha256"] = _execution_manifest_sha256(doc)
        for p, log, res in zip(doc["pages"], doc["generation_log"], doc["review"]["pages"]):
            log.update(prompt=p["prompt"], prompt_sha256=hashlib.sha256(p["prompt"].encode()).hexdigest())
            b = p["visual_brief"]
            if "annotations" in b:
                res["observed_annotations"] = [dict(a, clear=True) for a in b["annotations"]]
            if b["shot"] == "close":
                res["reference_check"] = dict(asset_id="asset-01", consistent=True,
                                              observation=b["must_show"] + "的轮廓与参考对应")
    return doc


class EditorialTests(unittest.TestCase):
    def setUp(self):
        self.doc = editorial()
        self.pages = self.doc["pages"]

    def errors(self):
        return validate_project(compile_all(self.doc))

    def test_legacy_confirmed_prompts_stay_on_original_path(self):
        self.assertEqual(validate_project(plan(True)), [])
        self.assertEqual(validate_project(self.doc), [])

    def test_context_can_let_two_spatial_relationships_carry_copy(self):
        p = self.pages[2]
        p["visual_brief"].update(shot="context", information_density="low",
                                 visual_points=["椅背低于窗台", "椅侧露出过道"])
        p["copy"]["supporting_points"] = []
        del p["copy"]["subheadline"]
        self.assertEqual(self.errors(), [])
        self.assertIn("椅侧露出过道", p["prompt"])
        self.assertIn("不补写副标题", p["prompt"])
        p["visual_brief"]["visual_points"] = ["椅侧露出过道"]
        self.assertIn("page-03:commercial-copy-needs-subheadline", self.errors())

    def test_informative_closeup_without_redundant_labels(self):
        p = self.pages[3]
        p["visual_brief"].pop("annotations")
        p["visual_brief"].update(content_modules=["structure_proof"], information_density="low",
                                 visual_points=["弧轨前端向上翘起", "支杆与弧轨交接处清晰"])
        p["copy"]["supporting_points"] = []
        self.assertEqual(self.errors(), [])
        self.assertIn("不补造", p["prompt"])
        p["visual_brief"]["shot"] = "whole"
        self.assertIn("page-04:commercial-copy-needs-supporting-content", self.errors())

    def test_visual_cues_cannot_reprint_titles(self):
        p = self.pages[2]
        p["visual_brief"].update(information_density="low",
                                 visual_points=[p["copy"]["headline"]["text"], "书页在前景展开"])
        p["copy"]["supporting_points"] = []
        self.assertIn("page-03:invalid-visual-points", self.errors())

    def test_sleeve_rewording_is_not_three_ideas(self):
        c = self.pages[1]["copy"]
        c["headline"]["text"] = "短袖边的细波浪"
        c["subheadline"]["text"] = "沿袖口看见起伏的边线"
        c["supporting_points"][0]["text"] = "细波浪袖缘"
        self.assertIn("page-02:copy-restates-heading", self.errors())
        c["supporting_points"][0]["text"] = "深咖线沿袖口收边"
        self.assertEqual(self.errors(), [])

    def test_uniform_density_and_counts_across_mixed_set(self):
        for p in self.pages[1:]:
            p["visual_brief"]["information_density"] = "medium"
        self.assertIn("set:uniform-copy-rhythm", self.errors())
        self.doc["target"]["full_set"] = False
        self.assertNotIn("set:uniform-copy-rhythm", self.errors())

    def test_annotations_bind_exact_copy_and_prompt(self):
        p = self.pages[3]
        marks = p["visual_brief"]["annotations"]
        marks[0]["text"] = "未列入文案"
        self.assertIn("page-04:invalid-annotation:1", self.errors())
        marks[0]["text"] = p["copy"]["supporting_points"][0]["text"]
        self.assertEqual(self.errors(), [])
        self.assertIn("扶手上缘", p["prompt"])
        marks[0]["side"] = "left"
        self.assertIn("page-04:prompt-editorial-mismatch", validate_project(self.doc))
        del p["visual_brief"]["annotations"]
        self.assertIn("page-04:missing-annotations", self.errors())

    def test_size_lines_require_targets(self):
        self.pages[5]["visual_brief"]["content_modules"] = ["size_diagram"]
        self.assertIn("page-06:missing-annotations", self.errors())

    def test_review_requires_each_actual_target_and_side(self):
        d = editorial(True)
        self.assertEqual(validate_project(d), [])
        marks = d["review"]["pages"][3]["observed_annotations"]
        for change in ({"target": "袖口附近"}, {"side": "left"}, {"clear": False}):
            original = marks[0].copy()
            marks[0].update(change)
            self.assertIn("page-04:annotation-mismatch:1", validate_project(d))
            marks[0] = original
        marks.pop()
        self.assertIn("page-04:annotation-count-mismatch", validate_project(d))

    def test_macro_must_compare_actual_reference_even_at_five_stars(self):
        d = editorial(True)
        result = d["review"]["pages"][3]
        for bad in (None, {"asset_id":"other", "consistent":True, "observation":"接缝边界清楚"},
                    dict(result["reference_check"], consistent=False)):
            result["reference_check"] = bad
            self.assertIn("page-04:review-reference-check", validate_project(d))

    def test_undefined_in_readable_plan_cannot_reach_confirmation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "project.json"
            path.write_text(json.dumps(self.doc), encoding="utf-8")
            (path.parent / "plan.md").write_text("- **模特**　undefined\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(ROOT / "scripts/validate_project.py"), str(path),
                                "--schema-only", "--project-dir", folder], capture_output=True, text=True)
            self.assertIn("plan:unresolved-placeholder:1", r.stdout)
            self.assertNotEqual(r.returncode, 0)

    def test_measurement_distinguishes_start_and_end(self):
        p = self.pages[5]
        p["visual_brief"].update(content_modules=["size_diagram"], annotations=[
            dict(text=p["copy"]["supporting_points"][0]["text"], side="right", target="衣长")])
        self.assertIn("page-06:measurement-needs-endpoints:1", self.errors())
        p["visual_brief"]["annotations"][0]["target"] = "领侧肩点至右侧低摆布边（不含花边）"
        self.assertEqual(self.errors(), [])

    def test_reference_swap_invalidates_approval(self):
        d = editorial(True)
        d["source_assets"][0]["sha256"] = "c" * 64
        self.assertIn("confirmation:execution-manifest-changed-after-confirmation", validate_project(d))

    def test_builtin_cannot_omit_actual_reference(self):
        d = editorial(True)
        d["generation_log"][3]["source_asset_ids"] = []
        self.assertIn("page-04:builtin-reference-input-mismatch", validate_project(d))

    def test_auto_side_still_needs_actual_position(self):
        doc = editorial(True)
        page = doc["pages"][3]
        page["visual_brief"]["annotations"][0]["side"] = "auto"
        compile_all(doc)
        doc["confirmation"]["execution_manifest_sha256"] = _execution_manifest_sha256(doc)
        doc["generation_log"][3].update(prompt=page["prompt"],
            prompt_sha256=hashlib.sha256(page["prompt"].encode()).hexdigest())
        obs = doc["review"]["pages"][3]["observed_annotations"][0]
        obs["side"] = "left"
        self.assertEqual(validate_project(doc), [])
        obs["side"] = "auto"
        self.assertIn("page-04:annotation-mismatch:1", validate_project(doc))

    def test_low_copy_requires_observation_for_both_visual_points(self):
        d = editorial(True)
        p = d["pages"][2]
        p["visual_brief"].update(information_density="low", visual_points=["手肘贴扶手","书摊在膝上"])
        p["copy"]["supporting_points"] = []
        compile_all(d)
        d["confirmation"]["execution_manifest_sha256"] = _execution_manifest_sha256(d)
        d["generation_log"][2].update(prompt=p["prompt"],prompt_sha256=hashlib.sha256(p["prompt"].encode()).hexdigest())
        self.assertIn("page-03:review-visual-points", validate_project(d))
        d["review"]["pages"][2]["visual_point_observations"] = ["左前臂靠在浅色椅扶手上", "膝盖上有摊开的书页"]
        self.assertEqual(validate_project(d), [])

    def test_side_by_side_color_options_are_not_semantic_duplicates(self):
        p = self.pages[1]
        p["copy"]["headline"]["text"] = "黑白双色可选"
        p["copy"]["supporting_points"][0]["text"] = "白色款可选"
        self.assertEqual(self.errors(), [])

    def test_v85_annotations_cannot_be_bypassed_by_relabelling(self):
        self.doc["skill_version"] = "8.4.0"
        self.assertIn("annotations-require-8.5.0", self.errors())

    def test_empty_adjectives_do_not_replace_visible_evidence(self):
        p = self.pages[2]
        p["visual_brief"].update(information_density="low", visual_points=["高级感", "很精致"])
        p["copy"]["supporting_points"] = []
        self.assertIn("page-03:invalid-visual-points", self.errors())

    def test_invalid_fact_binding_reports_error_instead_of_crashing(self):
        self.pages[1]["copy"]["headline"]["fact_ids"] = 1
        self.assertIn("page-02:copy-block-1-fact-ids-must-be-list", validate_project(self.doc))

    def test_uniform_sku_group_excluded_from_rhythm(self):
        for p in self.pages[1:]:
            p["visual_brief"]["information_density"] = "medium"
        # Three matching SKU pages leave only four editorial pages.
        placement = self.doc["target"]["placements"][2]
        placement["surface"] = "sku"
        for p in self.pages:
            if p["placement_id"] == placement["id"]:
                p["surface"] = "sku"
        self.assertNotIn("set:uniform-copy-rhythm", self.errors())

    def test_size_mismatch_guidance_does_not_waive_actual_pixels(self):
        from unittest.mock import patch
        import contextlib
        import io
        import validate_project as cli

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "project.json"
            path.write_text(json.dumps(self.doc), encoding="utf-8")
            out = io.StringIO()
            mismatch = "page-01:output-size-mismatch:1254x1254!=1024x1024"
            with patch.object(sys, "argv", ["validate_project.py", str(path)]), \
                    patch.object(cli, "validate_project", return_value=[mismatch]), \
                    contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as result:
                cli.main()
            self.assertEqual(result.exception.code, 1)
            self.assertIn(mismatch, out.getvalue())
            self.assertIn("停止原样重试", out.getvalue())
