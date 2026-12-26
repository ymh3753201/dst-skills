#!/usr/bin/env python3
"""Compile page strategy into complete model-native image prompts."""

import argparse
import json
from pathlib import Path


def _copy_blocks(copy_value):
    if not isinstance(copy_value, dict):
        return []
    blocks = []
    for key in ("headline", "subheadline"):
        block = copy_value.get(key)
        if isinstance(block, dict):
            blocks.append((key, block))
    for key in ("supporting_points", "microcopy"):
        value = copy_value.get(key, [])
        if isinstance(value, list):
            blocks.extend((key, block) for block in value if isinstance(block, dict))
    return blocks


def _joined(value):
    if isinstance(value, list):
        return "、".join(str(item) for item in value)
    if isinstance(value, dict):
        return "；".join(f"{key}={item}" for key, item in value.items())
    return str(value)


def compile_page_prompt(project, page):
    """Build one complete prompt from approved strategy, copy and layout fields."""
    product = project.get("product", {})
    target = project.get("target", {})
    visual = project.get("visual_direction", {})
    blueprint = page.get("visual_brief", {})
    copy_blocks = _copy_blocks(page.get("copy", {}))

    if copy_blocks:
        copy_lines = []
        for role, block in copy_blocks:
            fact_note = ""
            if isinstance(block.get("fact_ids"), list) and block["fact_ids"]:
                fact_note = f"，事实依据 {', '.join(map(str, block['fact_ids']))}"
            copy_lines.append(
                f"{role}：“{block.get('text', '')}”（{block.get('kind', '')}{fact_note}）"
            )
        copy_instruction = "；".join(copy_lines)
    else:
        copy_instruction = "本页按平台落点要求保持无附加文案。"

    direction = ""
    rendering = "逐字准确原生绘制，不省略支撑信息。"
    type_direction = (
        f"字体气质：{visual.get('typography', '')}。文案必须与商品、光影和图形"
        "建立可见关系，不做顶部悬浮大字。"
    )
    editorial = project.get("skill_version") == "8.5.0"
    if editorial or project.get("skill_version") == "8.4.0":
        from project_contract import DIRECTION_LABELS, SHOT_DIRECTIONS

        shot = SHOT_DIRECTIONS.get(str(blueprint.get("shot")), "")
        direction = f"取景要求：{shot}。"
        for field, label in DIRECTION_LABELS.items():
            if blueprint.get(field):
                direction += f"{label}：{blueprint[field]}。"
        if blueprint.get("visual_points"):
            direction += f"用画面表达，不印成文字：{_joined(blueprint['visual_points'])}。"
        if copy_blocks:
            copy_instruction = "只绘制下列引号内的文案，指令与证据编号不上图。" + copy_instruction
            rendering = "。逐字准确原生绘制，不补写文案。"
        else:
            rendering = "保留商品原有标识，不添加标题、标签、引线或注释。"
            type_direction = ""

    if editorial:
        from project_contract import ANNOTATION_SIDES

        if blueprint.get("shot") == "close":
            direction += "只放大参考图可辨的轮廓与表面关系，不补造针脚、纹理、接口或内部结构。"
        if blueprint.get("visual_points"):
            direction += "用可见关系代替说明文字，保留主体周围的留白。"
            if "subheadline" not in page.get("copy", {}):
                direction += "不补写副标题。"
        marks = blueprint.get("annotations")
        if isinstance(marks, list) and marks:
            direction += "标注对应关系（方位指文字所在位置，目标描述不上图，短线避开手指与细节）："
            for mark in marks:
                if isinstance(mark, dict):
                    side = ANNOTATION_SIDES.get(str(mark.get("side")), "")
                    direction += f"「{mark.get('text')}」放在{side}，指向{mark.get('target')}。"
        elif copy_blocks:
            direction += "文字遵循指定区域，不额外绘制引线或标签。"

    identity_lock = _joined(product.get("identity_lock", []))
    references = "、".join(page.get("references", []))
    if editorial or project.get("generation_config", {}).get("channel") == "openai_images_api":
        assets = {asset.get("id"): asset for asset in project.get("source_assets", [])}
        references = "；".join(
            f"图 {index}（{asset_id}）：角色={assets.get(asset_id, {}).get('role', '')}，"
            f"可证明={_joined(assets.get(asset_id, {}).get('proves', []))}，"
            f"限制={_joined(assets.get(asset_id, {}).get('limitations', []))}"
            for index, asset_id in enumerate(page.get("references", []), 1)
        )
    graphic_devices = _joined(blueprint.get("graphic_devices", []))
    content_modules = _joined(blueprint.get("content_modules", []))
    palette = _joined(visual.get("palette", []))
    consistency_rules = _joined(visual.get("consistency_rules", []))
    prohibited = _joined(
        visual.get("copy_strategy", {}).get("prohibited_inferences", [])
    )

    return (
        f"【页面任务】生成一张完整、可直接交付的 {page.get('size')} "
        f"电商成图，平台为 {target.get('platform')}，落点为 {page.get('placement_id')} / "
        f"{page.get('surface')}，页面角色为 {page.get('role')}。回答买家问题："
        f"“{page.get('buyer_question')}”。本页唯一价值是：{page.get('unique_evidence')}。"
        f"【商品身份】参考素材：{references}。商品身份摘要："
        f"{product.get('identity_summary', '')}。必须锁定：{identity_lock}。"
        f"【构图蓝图】{direction}商品尺度：{blueprint.get('product_scale', '')}；"
        f"商品数量与重复视图：{blueprint.get('product_multiplicity', '')}；"
        f"主焦点：{blueprint.get('focal_zone', '')}；文案区：{blueprint.get('copy_zone', '')}；"
        f"信息层级：{blueprint.get('hierarchy', '')}；内容模块：{content_modules}；"
        f"构图原因：{blueprint.get('composition_rationale', '')}。"
        f"【文案系统】{copy_instruction}{rendering}{type_direction}"
        f"【视觉执行】核心概念：{visual.get('creative_concept', '')}；"
        f"风格：{visual.get('style', '')}；色彩：{palette}；光线：{blueprint.get('lighting', '')}；"
        f"空间层次：{blueprint.get('depth', '')}；图形语言：{graphic_devices}；"
        f"信息密度：{blueprint.get('information_density', '')}。"
        f"【负面约束】商品一致性规则：{consistency_rules}。"
        f"不得推断：{prohibited}。不改变商品结构、数量、颜色、Logo、"
        "接口、缝线或比例；不生成空白文案框、重复圆角卡片、PPT 式排版"
        "或与页面任务无关的道具。"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project_json")
    parser.add_argument(
        "--write",
        action="store_true",
        help="write compiled prompts back to project.json",
    )
    args = parser.parse_args()
    project_path = Path(args.project_json)
    project = json.loads(project_path.read_text(encoding="utf-8"))
    for page in project.get("pages", []):
        page["prompt"] = compile_page_prompt(project, page)
    if args.write:
        project_path.write_text(
            json.dumps(project, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    else:
        print(json.dumps({page["id"]: page["prompt"] for page in project["pages"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
