"""Regression cases for the plan, its prompt, and the human-readable review."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from compile_prompts import compile_page_prompt
from project_contract import _execution_manifest_sha256, validate_project
from test_v82_commercial_execution import _review_project, v82_project


def compile_all(project):
    for page in project["pages"]:
        page["prompt"] = compile_page_prompt(project, page)
    return project


def plan(review=False):
    project = _review_project() if review else v82_project()
    project["skill_version"] = "8.4.0"
    shots = [
        ("whole", "平视", "单椅两侧摇脚完整露出"),
        ("close", "斜俯", "座面与两侧扶手围合"),
        ("action", "平视", "读者前臂搭在扶手上"),
        ("close", "侧面", "弧轨与细支杆连接点"),
        ("comparison", "俯视", "同一款的三段配色关系"),
        ("diagram", "俯视", "净宽线对应左右边界"),
        ("flatlay", "俯视", "已知包装内容分开放置"),
        ("context", "平视", "窗边座位与通道相对位置"),
    ]
    for page, (shot, angle, focus) in zip(project["pages"], shots):
        b = page["visual_brief"]
        b.update(shot=shot, viewpoint=angle, must_show=focus, focal_zone=focus,
                 transition="转入" + focus)
        page["unique_evidence"] = focus
    compile_all(project)
    if review:
        project["confirmation"]["execution_manifest_sha256"] = _execution_manifest_sha256(project)
        rev = project["review"]
        for field in ("copy_richness", "buyer_value", "prompt_fidelity", "claim_safety"):
            rev["set_checks"][field] = {"status": "pass", "evidence": "page-01 和 page-04 的可见结构对照"}
        rev["set_checks"]["composition_diversity"]["evidence"] = "page-01 整椅与 page-04 的支杆近景区别清晰"
        rev["set_checks"]["detail_flow"] = {
            "status": "pass", "evidence": "page-06 净宽图转入 page-07 配件平铺，page-08 拉远展示通道",
        }
        for p, log, result in zip(project["pages"], project["generation_log"], rev["pages"]):
            log.update(prompt=p["prompt"], prompt_sha256=hashlib.sha256(p["prompt"].encode()).hexdigest())
            b = p["visual_brief"]
            result.update(observed_shot=b["shot"], proof_visible=True, deviation="",
                          evidence="原图中央清楚展示" + b["must_show"] + "，可见边缘与参考方向一致，标注和商品未互相遮挡。",
                          scores=dict.fromkeys(("commercial_value", "copy_hierarchy",
                                               "product_consistency", "prompt_fidelity", "visual_polish"), 5))
    return project


class VisualDirectionTests(unittest.TestCase):
    def setUp(self):
        self.project = plan()
        self.pages = self.project["pages"]

    def test_old_project_still_valid(self):
        legacy = v82_project()
        legacy["skill_version"] = "8.3.0"
        self.assertEqual(validate_project(legacy), [])

    def test_valid_new_plan(self):
        self.assertEqual(validate_project(self.project), [])

    def test_same_layout_different_labels_is_rejected(self):
        for p in self.pages[1:]:
            p["visual_brief"].update(product_scale="整机占宽70%", focal_zone="正面居中",
                                     copy_zone="上标题下标签", viewpoint="平视")
        self.assertIn("page-03:repeated-layout:page-02", validate_project(compile_all(self.project)))

    def test_reworded_layout_does_not_hide_three_whole_shots(self):
        for p in self.pages[1:4]:
            p["visual_brief"].update(shot="whole", viewpoint="斜侧")
        self.assertIn("page-04:repeated-whole-view:page-02", validate_project(compile_all(self.project)))

    def test_matching_sku_layout_is_legitimate(self):
        group = self.project["target"]["placements"][1]
        group["surface"] = "sku"
        for p in self.pages:
            if p["placement_id"] == group["id"]:
                p.update(surface="sku", copy={})
                p["visual_brief"].update(shot="whole", viewpoint="平视", focal_zone="整机正面")
        self.assertEqual(validate_project(compile_all(self.project)), [])

    def test_disclaimer_table(self):
        for block, name in zip(self.pages[6]["copy"]["supporting_points"], ("接口", "兼容设备")):
            block["text"] = name + "：以商品详情为准"
        self.assertIn("page-07:empty-commercial-answer", validate_project(compile_all(self.project)))

    def test_duplicate_support(self):
        points = self.pages[2]["copy"]["supporting_points"]
        points[1]["text"] = points[0]["text"] + "。"
        self.assertIn("page-03:duplicate-copy-point", validate_project(compile_all(self.project)))

    def test_light_action_needs_two_visible_cues(self):
        page = self.pages[2]
        page["copy"]["supporting_points"] = []
        b = page["visual_brief"]
        b.update(information_density="low", visual_points=["前臂贴合扶手", "膝上摊开一本书"])
        self.assertEqual(validate_project(compile_all(self.project)), [])
        self.assertIn("膝上摊开一本书", page["prompt"])
        b["visual_points"] *= 0
        self.assertIn("page-03:commercial-copy-needs-supporting-content",
                      validate_project(compile_all(self.project)))

    def test_light_cannot_exempt_still_life(self):
        self.pages[1]["copy"]["supporting_points"] = []
        self.pages[1]["visual_brief"].update(shot="whole", information_density="low",
                                               visual_points=["整体轮廓", "摆在桌上"])
        self.assertIn("page-02:commercial-copy-needs-supporting-content",
                      validate_project(compile_all(self.project)))

    def test_prompt_directs_focus_and_prevents_whole_view(self):
        p = self.pages[3]
        self.assertIn("局部主导", p["prompt"])
        self.assertIn("弧轨与细支杆连接点", p["prompt"])
        self.assertIn("侧面", p["prompt"])

    def test_detail_transition_required_and_compiled(self):
        p = self.pages[6]
        t = p["visual_brief"].pop("transition")
        self.assertIn(t, p["prompt"])
        self.assertIn("page-07:missing-art-direction:transition", validate_project(compile_all(self.project)))

    def test_prompt_cannot_lose_art_direction(self):
        self.pages[1]["visual_brief"]["must_show"] = "座面下凹的弧线延伸到两侧扶手"
        self.assertIn("page-02:prompt-missing-art-direction:must_show", validate_project(self.project))

    def test_valid_review(self):
        self.assertEqual(validate_project(plan(True)), [])

    def test_high_scores_do_not_override_whole_chair(self):
        doc = plan(True)
        doc["review"]["pages"][3]["observed_shot"] = "whole"
        self.assertIn("page-04:review-shot-mismatch:close:whole", validate_project(doc))

    def test_unproven_or_deviating_page_cannot_pass(self):
        doc = plan(True)
        doc["review"]["pages"][3].update(proof_visible=False, deviation="只看见整个椅子")
        self.assertIn("page-04:review-unresolved-deviation", validate_project(doc))

    def test_detail_flow_checks_all_detail_pages(self):
        doc = plan(True)
        doc["review"]["set_checks"]["detail_flow"]["evidence"] = "page-06 与 page-08 衔接自然"
        self.assertIn("review:detail-flow-missing-page:page-07", validate_project(doc))

    def test_real_templates_recompile_exactly(self):
        for path in ("templates/project_template.json", "examples/example_project.json"):
            doc = json.loads((ROOT / path).read_text(encoding="utf-8"))
            self.assertEqual(doc["skill_version"], "8.5.0")
            for p in doc["pages"]:
                self.assertEqual(compile_page_prompt(doc, p), p["prompt"])

    def test_fresh_proof_required_even_with_different_labels(self):
        self.pages[4]["visual_brief"]["must_show"] = self.pages[3]["visual_brief"]["must_show"] + "。"
        self.assertIn("page-05:repeated-visible-proof:page-04", validate_project(compile_all(self.project)))

    def test_comparison_can_reuse_framing_for_distinct_proof(self):
        for p in self.pages[1:3]:
            p["composition_type"] = "comparison"
            p["visual_brief"].update(shot="comparison", content_modules=["comparison_matrix"],
                                     focal_zone="中轴两侧", viewpoint="正面")
        self.assertEqual(validate_project(compile_all(self.project)), [])

    def test_comparison_label_alone_does_not_exempt_duplicate(self):
        for p in self.pages[1:3]:
            p["composition_type"] = "comparison"
            p["visual_brief"].update(content_modules=["callout"], focal_zone="居中", viewpoint="正面")
        self.assertIn("page-03:repeated-layout:page-02", validate_project(compile_all(self.project)))

    def test_light_comparison_requires_comparable_content(self):
        p = self.pages[1]
        p.update(composition_type="comparison")
        p["copy"]["supporting_points"] = []
        b = p["visual_brief"]
        b.update(information_density="low", shot="comparison", content_modules=["buyer_guidance"],
                 visual_points=["同侧角度看内面", "同样比例看外面"])
        self.assertIn("page-02:invalid-visual-points", validate_project(compile_all(self.project)))
        b["content_modules"] = ["comparison_matrix"]
        self.assertEqual(validate_project(compile_all(self.project)), [])

    def test_microcopy_does_not_count_as_an_answer(self):
        c = self.pages[1]["copy"]
        c["microcopy"] = [{"text": "以商品详情为准", "kind": "buyer_guidance", "fact_ids": []}]
        self.assertEqual(validate_project(compile_all(self.project)), [])

    def test_missing_proof_fails_even_if_scores_pass(self):
        doc = plan(True)
        del doc["review"]["pages"][0]["proof_visible"]
        self.assertIn("page-01:review-unresolved-deviation", validate_project(doc))

    def test_repeat_review_cannot_stand_in_for_observation(self):
        doc = plan(True)
        results = doc["review"]["pages"]
        results[2]["evidence"] = results[1]["evidence"]
        self.assertIn("page-03:repeated-review-evidence:page-02", validate_project(doc))

    def test_flow_is_more_than_an_index(self):
        doc = plan(True)
        doc["review"]["set_checks"]["detail_flow"]["evidence"] = "page-06 page-07 page-08"
        self.assertIn("review:detail-flow-needs-observation", validate_project(doc))

    def test_confirmation_covers_shot(self):
        doc = plan(True)
        doc["pages"][3]["visual_brief"]["shot"] = "whole"
        compile_all(doc)
        self.assertNotEqual(doc["confirmation"]["execution_manifest_sha256"],
                            _execution_manifest_sha256(doc))
        self.assertTrue(any("execution-manifest" in e for e in validate_project(doc)))

    def test_relabelling_version_cannot_disable_the_direction_contract(self):
        self.project["skill_version"] = "8.3.0"
        self.assertIn("visual-direction-requires-8.4.0", validate_project(self.project))

    def test_missing_focal_instruction_cannot_hide_in_another_section(self):
        p = self.pages[3]
        focus = p["visual_brief"]["must_show"]
        p["prompt"] = p["prompt"].replace("遮住标题也必须看见：" + focus + "。", "")
        self.assertIn("page-04:prompt-missing-art-direction:must_show", validate_project(self.project))

    def test_no_copy_prompt_does_not_request_typesetting(self):
        self.assertNotIn("字体气质", self.pages[0]["prompt"])
        self.assertIn("无附加文案", self.pages[0]["prompt"])

    def test_support_list_cannot_contain_fake_blocks(self):
        self.pages[1]["copy"]["supporting_points"] = [None, "占位"]
        self.assertIn("page-02:commercial-copy-needs-supporting-content",
                      validate_project(compile_all(self.project)))

    def test_review_records_cannot_be_ordered_by_file_name_instead_of_story(self):
        doc = plan(True)
        doc["review"]["set_checks"]["detail_flow"]["evidence"] = "page-07 清单转入 page-06 尺寸，最后 page-08 通道远景"
        self.assertIn("review:detail-flow-out-of-order", validate_project(doc))

    def test_same_layout_different_real_views_are_not_duplicates(self):
        p, q = self.pages[1:3]
        q["visual_brief"].update(focal_zone=p["visual_brief"]["focal_zone"],
                                 shot="whole", viewpoint="正后方")
        self.assertEqual(validate_project(compile_all(self.project)), [])
