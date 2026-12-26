# 模型原生电商图文案与提示词

## 参数不足时仍要完成商业表达

不能把“不编造参数”执行成“只写品类名和场景名”。文案分为：

- `product_fact` / `visual_fact` / `platform_fact`：事实文案，必须绑定已批准 `fact_ids`。
- `safe_commercial`：核心定位、可见设计语言、审美利益和消费者记忆点。
- `scenario_narrative`：日常节奏、情绪和生活代入，不暗示性能。
- `category_education`：帮买家看懂结构、角度、部件和选择方法的通用知识。
- `buyer_guidance`：下单前核对尺寸、型号、包装或服务的安全提示。

安全商业文案可以专业、有感召力，但不得使用“轻盈、稳固、舒适、耐用、高音质”等会暗示未证实性能的词。

## 结构化 `copy`

除无字搜索首图和无字 SKU 外，每页通常使用：

```json
{
  "headline": {"text": "环形轮廓，一眼看出不同", "kind": "safe_commercial", "fact_ids": []},
  "subheadline": {"text": "米白同色设计，从耳机到充电盒视觉更统一", "kind": "visual_fact", "fact_ids": ["fact-visible-product"]},
  "supporting_points": [
    {"text": "左右结构多角度看清", "kind": "category_education", "fact_ids": []},
    {"text": "圆润线条贯穿整套外观", "kind": "safe_commercial", "fact_ids": []}
  ],
  "microcopy": []
}
```

`headline` 提出一个明确价值，`subheadline` 解释为什么，普通页的 `supporting_points` 提供至少两条可扫读的支撑信息。`microcopy` 只用于必要的规格、风险或注释，不为了填空而增加。

安全不等于把整套图写成免责声明。优先顺序是可见设计解读、商品结构教育、场景利益和选择帮助；风险边界尽量收进 `microcopy`。除非用户或平台确实需要，纯买前核对/风险清单页默认最多一张。

## 布局蓝图

每页 `visual_brief` 必须具体记录：

- `product_scale`：商品占比与呼吸空间；
- `product_multiplicity`：实际展示几套商品；多角度、步骤或局部图是否只是同一商品的重复视图；
- `focal_zone` / `copy_zone`：主焦点和文案区；
- `hierarchy`：主标题、副标题、支撑信息的层级；
- `graphic_devices`：弧线、局部放大、标注线、色块或图形隐喻；
- `lighting` / `depth`：商业光线和前中后景关系；
- `information_density`：`low` / `medium` / `medium_high`；
- `composition_rationale`：为什么这样设计能回答买家问题；
- `content_modules`：本页真实包含的信息模块。

`detail` 页不能只有 `lifestyle_scene`，至少包含 `macro_proof` / `callout` / `material_proof` / `structure_proof` 之一。其他信息型页使用 `decision_diagram` / `buyer_guidance` / `process_steps` / `comparison_matrix` / `package_inventory` / `trust_evidence` 等真实模块。

## 六段式可执行提示词

先由 Codex 完成文案和布局蓝图，再运行 `python3 scripts/compile_prompts.py project.json --write`。每页最终提示词必须包含：

1. `【页面任务】`：尺寸、placement、页面角色、买家问题和独特证据。
2. `【商品身份】`：参考图角色、身份摘要和不可变特征。
3. `【构图蓝图】`：商品占比、商品数量/重复视图、焦点、文案区、层级、模块和构图原因。
4. `【文案系统】`：逐字文案、文案类型、事实引用、字体气质和空间关系。
5. `【视觉执行】`：创意概念、风格、色彩、光线、层次、图形语言和信息密度。
6. `【负面约束】`：只保留商品身份、事实安全和廉价模板风险等关键禁止项。

生图前逐字检查所有 copy 都已进入提示词，并检查正向创意是否足以支撑页面；不用大量“不要”掩盖正向设计的缺失。

## 返工

- 局部错字且商品稳定：图像编辑替换文字。
- 文案层级、信息密度、商品或构图错误：带完整参考图和六段提示词整页重做。
- 不写“预留文字区”“后期添加”或“生成干净底图”。

## 8.5 取景与文案分配

把以下字段直接放进 `visual_brief`。它们随逐页执行清单一起锁定。无字首图和无字 SKU 的 `copy` 为 `{}`。

- `shot` 选一个主导画面。整件用 `whole`，局部特写用 `close`，人物或物体动作用 `action`，空间关系用 `context`，并排对照用 `comparison`，说明图用 `diagram`，清单平铺用 `flatlay`。页面用途与实际取景分开记录。
- `viewpoint` 写稳定的机位称呼，同机位用同一写法。`must_show` 写看得见的具体关系，如「浅色弧轨与前支杆的连接点」。商品占比说明是局部还是整件。不要加入页码或同义词制造差异。
- 两个及以上详情模块都写 `transition`。首屏写如何进入下一屏，中间写承接变化，末屏写收束作用。它是导演指令，不印在图中。
- 普通页支撑信息可做部位短注、动作步骤、对比标签、包装项目，不强制排成两条列表。每项都应有独立信息。免责声明限必要的小字，删掉摄影指导和审核口吻。食品示例可用「夹起一块，酱汁还挂着」，不写「短弯分叉」。
- 精简文字仅用于 `information_density=low` 且画面本身能解释商品的页面。保留标题和 `supporting_points` 数组，数组可为空。把至少两条独立、能在原图上指出位置的关系写进 `visual_points`。这些是拍摄要求，不能照抄文案、堆形容词或把待证事实变成画面暗示。其他页省略该字段。

| 构图与取景 | 必要模块 | 少字时如何取舍 |
|---|---|---|
| scene + action / context | lifestyle_scene | 主标题可独立出现，省略 subheadline 键。让接触点、动作结果或空间尺度承担说明，保留必要的小字 |
| detail + close | macro_proof / structure_proof / material_proof 任一 | 主副标题保留。用两个可验证部位的关系代替重复标签，限制画幅，避免整件抢焦 |
| comparison + comparison | comparison_matrix | 主副标题保留。固定尺度、光线和机位，明确可见差异 |

`callout`、`size_diagram` 或任何需要部位指示的页，在 `visual_brief.annotations` 写每一处实际标注。示例为 `[{"text":"含柄总宽","target":"杯身左外缘至右侧把手最远端","side":"bottom"}]`。text 逐字来自 copy，同一条文字只登记一次。测量线目标写明两端，用“至”“到”“→”或英文 to 连接。side 指文字一侧，可选 left、right、top、bottom，只有事先允许就近放置时用 auto。成组说明可对应一个组合目标。描述句、分格色名无需指示时用普通说明模块，移除 callout 和多余引线。不得给无字图添加标注。

- 同条件对照和连续步骤可共享版式。连续步骤用 `process`、`action` 或 `diagram` 取景，配 `process_steps` 或 `operation_steps`。同机位也要让每一步发生可见变化。
- 校验会拦截相同机位、占比、焦点、文案区的重复组合，或第三次使用同一机位的整件内容图。AI 还须检查语义相同、仅换背景的重复画面，不能靠改字段绕过。
