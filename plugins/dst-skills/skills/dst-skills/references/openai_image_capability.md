# OpenAI 图像能力依据

2026-11-04 已核对 GPT Image 2.5 的官方模型页与图片接口文档；下方保留原 Image 2 工作流依据。内置工具和第三方 API 是不同渠道，配置 API 不会自动改变内置工具的模型。

## GPT Image 2.5 模型选择

| 官方 Images API ID | 用途 | 商品参考图 |
| --- | --- | --- |
| `gpt-image-2.5-sunburst` | 侧重编辑精度；本 Skill 对商品身份敏感任务的 API 默认建议 | 支持 |
| `gpt-image-2.5-flare` | 快速、高质量日常生成；用户明确选择时保留 | 支持 |
| `gpt-image-2.5-sunburst-2026-09-08` | Sunburst 固定快照；仅在该站提供时使用 | 支持 |
| `gpt-image-2.5-flare-2026-09-08` | Flare 固定快照；仅在该站提供时使用 | 支持 |

模型依据：[Sunburst](https://developers.openai.com/api/docs/models/gpt-image-2.5-sunburst)、[Flare](https://developers.openai.com/api/docs/models/gpt-image-2.5-flare)、[生成与编辑](https://developers.openai.com/api/docs/guides/image-generation)、[编辑接口](https://developers.openai.com/api/reference/resources/images/methods/edit)。

2.5 原生尺寸：宽高均为 16 的倍数、最大边不超过 3840（包含 3840）、长宽比介于 1:3—3:1、总像素 655,360—8,294,400；超过 2560×1440 属实验范围。中转站可能只开放其中一部分，必须取其与平台落点要求的交集。内置工具原有尺寸规则不在本轮改动范围。

不要直接提交 `image2.5`、`gpt-image2.5`、`gpt-image-2.5` 或 `2.5-sunburst`。它们可能是某个中转站的别名，但不是这里已核实的官方 ID。若该站要求 `openai/…` 或其他自定义 ID，在 `model` 填该站完整 ID，另填 `canonical_model` 和该站明确说明映射关系的公开 `model_evidence` 链接；不得自动加前缀、去前缀或替换模型。

“默认建议”不覆盖用户明确配置；Sunburst 也不能保证一次生成就保持商品完全一致，仍需逐图验收。

## 第三方 API 执行合同

本 Skill 支持 **OpenAI 兼容的同步 Images 编辑接口**。不绑定中转站；第三方自己的异步任务接口、Chat Completions 生图和 Responses 工具生图不自动套用本执行器。Responses 顶层是推理模型，图片模型在 `image_generation` 工具里；不能把图片 ID 填到任意接口的顶层。

1. 取得该站公开文档和账户模型列表；完整 API 根地址按该站文档填写，通常以 `/v1` 结尾。`/v1/models` 只证明 ID 可见，不证明额度、参考图编辑、尺寸或实际底层模型已验证。该站没有模型列表时保留“文档核对，未实测”的状态，不用付费请求试探。
2. 将 `templates/image_api_config.json` 的对象作为项目顶层 `generation_config`。`base_url` 必须是用户选择的 HTTPS API 根地址，不能包含密钥、用户密码、查询参数；它会绑定方案确认。不要使用占位地址 `relay.example` 发请求。密钥只存环境变量，`api_key_env` 默认 `DST_IMAGE_API_KEY`；不在聊天、项目 JSON 或公开安装包中保存密钥。不借用 Codex 聊天模型的 `model` 或配置推断图片服务地址与权限。
3. 在确认前写齐每页 `output`（PNG 路径）、`references` 和原始素材的 SHA-256；参考图按数组顺序输入，并在六段提示词的商品身份部分标明“图 1/图 2”各自角色。商品正面、结构细节与风格图不得混淆，每页至少包含该 SKU 的身份参考图。原图不能用已漂移的生成图取代。
4. 默认 `request_format: "multipart"`：向 `base_url + /images/edits` 发送 `image[]` 原始文件。若该站文档明确支持 JSON 编辑请求，可选 `"json"`：发送 `images: [{"image_url": "data:image/…;base64,…"}]`。两种格式都真实包含图片数据，不上传本地路径字符串；不向 `/images/generations` 发送纯文字冒充参考图生图。多图输入支持 1—16 张 PNG/JPEG/WebP；为兼容两类传输，每张暂限小于 20 MiB，不自动压缩或裁切。
5. 逐页请求使用已编译提示词、精确 `size`、`n=1`、`output_format=png`，默认 `quality=high`，可显式选择 `auto/low/medium/high/xhigh/max`，以该站文档为准。不要盲加旧模型的 `input_fidelity`、`style`、`response_format` 或异步参数；字段不支持时先核对文档，不删图重试。

在 Skill 根目录执行，本地预检不联网、不需要密钥：

```bash
python3 scripts/image_api.py path/to/project.json --page page-01
```

只读查询当前账户是否列出精确 ID（密钥已在本机环境配置）：

```bash
python3 scripts/image_api.py path/to/project.json --page page-01 --check-model
```

将最终配置、参考图哈希、每页提示词、输出路径与尺寸写入方案。用户确认后使用 `project_contract._execution_manifest_sha256(project)` 计算执行哈希，不自行仿写旧版哈希算法。`plan_sha256` 是 `plan_document` 实际文件的 SHA-256。改模型、渠道、服务地址、请求格式或参考图后重新确认。服务地址必须写在受确认的 `base_url`，不会从其他环境变量偷偷替换。

**只有用户已明确授权本次付费提交，才可执行：**

```bash
python3 scripts/image_api.py path/to/project.json --page page-01 --submit --authorization-ref user-message-identifier
```

`authorization-ref` 应引用实际授权消息或记录，不能用脚本生成的文字伪装用户授权。每次提交只处理一页；同一授权引用不能用于同页重试。原方案确认不等于付费重试授权。不得自动切站、换模型、改参数、移除参考图或重发。

执行器提交前写 `requests/` 收据，记录实际请求 ID、客户端 ID、原模型名和参考图顺序；返回 URL 只用于无密钥下载，不写入日志。支持 `data[0].b64_json` 或 HTTPS `data[0].url` 同步返回。异步任务 ID 会保留供人工核对，但不会假装成图或自动重新提交。超时标记 `submission_unknown`；HTTP 错误与返回不可用分别记录，均停止。运行中断留下锁文件时先检查收据和服务端任务，不盲目删除锁重发。

候选图片保留服务端原始字节；尺寸或返回模型不符标记待审，不裁切补边。`generation_log.model` 表示**实际请求的模型 ID**，`returned_model` 单独记录服务端声明；服务端没返回模型时填 `null`，不能声称已经验证实际底层模型。每次尝试保留独立收据，项目生成日志仅选择该页当前输出；换输出路径和提示词须按照原确认规则处理。结构校验和模型列表查询都不能替代逐张原图、Contact Sheet 与用户视觉验收。

## 原 Image 2 工作流依据

2026-07-15 核对的原依据如下，保留用于既有内置工作流：

- GPT Image 2 接受文字和图片输入并输出图片，支持高保真参考图输入与灵活尺寸：<https://developers.openai.com/api/docs/models/gpt-image-2>
- 官方把 GPT Image 2 推荐为新工作流默认模型，适合高质量生成与编辑、图内文字、写实商品、组合设计和身份敏感编辑：<https://developers.openai.com/cookbook/examples/multimodal/image-gen-models-prompting-guide>
- 图像接口支持一张或多张参考图、图像编辑和多轮迭代；具体使用 Codex 内置 `imagegen` 时，以工具真实返回的模型与记录为准，不伪造底层模型名：<https://developers.openai.com/api/docs/guides/image-generation>

因此，本 Skill 让当前 Codex 多模态推理模型完成商品理解与方案设计，再让图像模型完成整页商品、场景和原生图文构图。不要把 GPT-5.x 等会变化的推理模型名称硬编码进流程，也不需要先生成底图再用本地程序排版。

## GPT Image 2 尺寸合同

官方提示词指南列出的当前约束必须在确认方案前检查：

- 两条边都必须是 **16 的倍数**；
- 最大边必须小于 **3840** 像素；
- 长边与短边比例不得超过 3:1；
- 总像素不得超过 **8,294,400**，也不得低于 **655,360**；
- 超过 2560×1440 的输出应视为实验范围，稳定性可能下降。

因此 `1080x1440`、`800x800` 等看似常见的平台尺寸不一定能直接作为 Image 2 请求尺寸。应先确认平台接受范围，再选择兼容的实际生成与交付尺寸，例如 `1200x1200` 或 `1200x1600`；如果平台硬规则与模型能力冲突，项目保持未通过并如实说明。

## 提示词应发挥的能力

- 按“场景/背景 → 商品主体 → 关键细节 → 约束”组织页面提示词，并写明最终用途。
- 多张参考图按编号和角色说明，例如“图 1 是正面身份参考，图 2 是接口细节，图 3 只参考风格”。
- 需要出现在图中的逐字文字放在引号中，要求原样呈现，同时描述字体气质、大小、颜色、位置、层级和与商品的空间关系。
- 明确要求保持商品身份、几何比例、Logo、结构、颜色和关键细节；一次修改尽量只解决一个问题，便于控制漂移。
- 电商成图提示词应像创意简报：同时写明品牌/商品定位、目标买家、创意概念、场景、构图和准确文案，而不是只堆镜头与负面词。

以上方法来自 OpenAI 官方 [GPT Image 提示词指南](https://developers.openai.com/cookbook/examples/multimodal/image-gen-models-prompting-guide)。

## 能力边界与验收

官方仍提示：精确文字位置与清晰度、跨次生成一致性、品牌元素和复杂结构化布局可能失误。因此“模型原生”不等于“一次必过”。文字、商品身份、布局层级、品牌风格和视觉质量应分别验收，任何关键项失败就继续用图像模型编辑或重做。

OpenAI 的图像评测示例也把指令遵循与文字正确性设为硬门槛，把布局层级、品牌风格和视觉质量分开评分，并保留人工视觉复核：<https://developers.openai.com/cookbook/examples/multimodal/image_evals>。本 Skill 的逐图检查和 Contact Sheet 复核沿用这一原则，不用平均分掩盖错字或商品漂移。

## 原生尺寸偏差

规划时分别写清平台硬要求、商家指定值与设计建议。先核对同一渠道可执行的规格，区分请求像素和实际返回像素。曾经返回某种尺寸不能证明下一次可指定它。生成后按原始文件检查，宽高比相同也不抵消像素偏差。

发现偏差时在 attempt_notes 记录目标、实得尺寸、渠道和本次调整。若仅像素不符且同渠道持续返回相同尺寸，停止无变化的重试，其他已授权的独立页继续。保留原件、标记该页偏差，查明能否原生满足要求。硬性规格不放宽。建议规格确需更改时，在再次生成前一次汇总变更并重新确认，禁止倒改计划、补写确认、重采样或自动切换付费渠道。
