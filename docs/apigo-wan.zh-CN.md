# 在 ComfyUI 使用 ApiGo Aliyun 视频模型

[English](apigo-wan.md) · [简体中文](apigo-wan.zh-CN.md) · [项目 README](../README.zh-CN.md)

本手册介绍 `BYOKey ApiGo Aliyun Video (HappyWan / Wan 3.0)`。现有 `BYOKey Wan ...` 直连节点保持不变。这个 ApiGo 节点使用 Media Tasks 统一 API。提交实际请求前，请确认 ApiGo 工作区已开通所选模型和操作。

## 安装并查找节点

将本仓库安装到正在使用的 ComfyUI 实例的 `custom_nodes` 目录，然后重启 ComfyUI。在 `api/byokey/video` 分类中搜索 `BYOKey ApiGo Aliyun Video (HappyWan / Wan 3.0)`。节点内部 ID 为 `BYOKey_ApiGo_Wan_Video`。

## 配置 ApiGo Key 和网关

使用已获准调用所选模型的 ApiGo 推理 Key。正式环境密钥保存在 `~/.config/comfyui-byokey/apigo.key`，PRE 密钥保存在 `~/.config/comfyui-byokey/apigo-pre.key`。只允许运行 ComfyUI 的账户读取对应文件。使用别名可避免工作流保存密钥明文。

| 输入 | 值 | 行为 |
| --- | --- | --- |
| `api_key` | `@apigo` | 配合 `https://api.apigo.ai` 使用正式环境 Key。 |
| `api_key` | `@apigo-pre` | 配合 `https://api-pre.apigo.ai` 使用 PRE Key。 |
| `base_url` | `https://api.apigo.ai` | 默认值。使用 PRE 时改为 `https://api-pre.apigo.ai`。 |
| `model` | `happywan`、`happywan-prime`、`wan3.0-video`、`wan3.0-video-prime` | 选择工作区已开通的公开模型代码。 |

节点向 `POST /v1/media/tasks` 提交任务，并通过 `GET /v1/media/tasks/{task_id}` 查询。以下设置用于创建新任务。

| 输入 | 默认值 | 选项或行为 |
| --- | --- | --- |
| `duration` | `5` 秒 | HappyWan 支持 2–45 秒，Wan 3.0 支持 2–30 秒。 |
| `resolution` | `720P` | `480P`、`720P` 或 `1080P`。 |
| `ratio` | `16:9` | 输出视频宽高比。 |
| `audio` | `default` | `default`、`on` 或 `off`。 |
| `action` | `generate.video` | 选择 `edit.video` 编辑参考视频。此操作要求填写 `reference_video_urls`。 |
| `poll_interval` | `5` 秒 | 两次任务查询之间的间隔。 |
| `max_wait` | `900` 秒 | 等待任务完成的最长时间。 |
| `callback_url` | 空白 | 可选的 HTTPS 回调地址。 |
| `idempotency_key` | 空白 | 可选的创建请求标识，用于处理提交结果不确定的情况。 |

创建新任务时填写 `prompt`。`reference_image_urls`、`reference_video_urls` 和 `reference_audio_urls` 均为每行一个可访问的 HTTPS URL。`first_frame_url` 和 `last_frame_url` 是可选首尾帧输入。填写任一首尾帧时，不要同时填写任何参考 URL 列表。`edit.video` 至少需要一个 `reference_video_urls` 地址。

## 恢复任务并保存视频

`resume_task_id` 非空时，节点只调用 `GET /v1/media/tasks/{task_id}` 查询，不会提交新的付费任务。此时 `prompt` 可以留空。新建任务时请将 `resume_task_id` 留空。

将节点的 `VIDEO` 输出连接到 ComfyUI 的 **Save Video** 节点以保存结果。其他输出为 `task_id` 和 `served_model`。ApiGo 无法识别实际公开型号时，`served_model` 可能为空。节点不会自动查询账单。

提交超时后，请保留原 `idempotency_key` 和错误信息中可用的 `request_id`。若幂等键留空，节点会在提交失败时显示自动生成的键。重试同一次请求时，请在 24 小时内使用原参数和原幂等键。若收到 HTTP `409`，先确认返回的任务对应原订单，再将其 `task_id` 填入 `resume_task_id`。

核对费用时，用同一工作区的 Key 调用 `GET /v1/media/tasks/{task_id}/billing`。等待 `billingStatus` 为 `finalized` 后读取 `bill.chargedAmountUsd`。输入和输出视频分别按用量计费，规则可能不同。任务成功或账单待结算都不能确定最终扣费。
