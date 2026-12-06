# 在 ComfyUI 使用 ApiGo Kling 视频节点

[English](apigo-kling.md) · [简体中文](apigo-kling.zh-CN.md) · [项目 README](../README.zh-CN.md)

本手册介绍三个 ApiGo 专用 Kling 节点。现有 `BYOKey Kling Text to Video` 和 `BYOKey Kling Image to Video` 节点直接调用 Kling，仍是独立入口。实际调用前，需另行确认 ApiGo 账户权限以及路由和模型是否已开通。

## 1. 安装节点

在终端进入正在使用的 ComfyUI 实例的 `custom_nodes` 目录。将示例路径替换为实际目录。

```bash
cd /path/to/ComfyUI/custom_nodes
git clone https://github.com/apigo-labs/comfyui-byokey.git
```

如果已安装上游 BYOKey 插件，请先停用上游副本，或将其移出 `custom_nodes`。重启 ComfyUI 后，在 `api/byokey/video` 分类中搜索：

- `BYOKey ApiGo Kling Text to Video`
- `BYOKey ApiGo Kling Image to Video`
- `BYOKey ApiGo Kling Omni Video`

如果要直接调用 Kling，继续使用独立的 `BYOKey Kling Text to Video` 或 `BYOKey Kling Image to Video` 节点。

## 2. 配置 Key 和网关

在 macOS 或 Linux 上，用运行 ComfyUI 的账户准备本地密钥文件：

```bash
install -d -m 700 "$HOME/.config/comfyui-byokey"
(umask 077; touch "$HOME/.config/comfyui-byokey/apigo.key")
chmod 600 "$HOME/.config/comfyui-byokey/apigo.key"
(umask 077; touch "$HOME/.config/comfyui-byokey/apigo-pre.key")
chmod 600 "$HOME/.config/comfyui-byokey/apigo-pre.key"
```

将正式 Key 以纯文本保存到 `~/.config/comfyui-byokey/apigo.key`；需要时将 PRE Key 保存到 `apigo-pre.key`。Windows 用户在运行 ComfyUI 的账户主目录下创建 `.config\comfyui-byokey\apigo.key` 和 `apigo-pre.key`，并将文件访问权限限于该账户。

| 输入 | 值 | 说明 |
| --- | --- | --- |
| `api_key` | `@apigo` 或字面量 Key | `@apigo` 仅在正式 ApiGo 域名 `https://api.apigo.ai` 下读取 `apigo.key`。 |
| `api_key` | `@apigo-pre` | 仅在 PRE 域名 `https://api-pre.apigo.ai` 下读取 `apigo-pre.key`。 |
| `base_url` | `https://api.apigo.ai` | 默认值。可填写网关 origin，或以 `/v1/media/compat/kling` 结尾的 Kling 兼容 base URL。 |
| `model` | ApiGo 公开模型代码 | 填写当前租户可用的模型代码。节点不会映射或硬编码 Kling 模型别名。 |

字面量 API Key 可能随 ComfyUI 工作流保存。使用本地别名可让工作流只保存引用，不保存 Key 内容。

## 3. 选择协议并查看输出

`protocol` 默认值为 `kling_compat`。选择 `apigo` 可使用 Media Tasks 统一协议。

| `protocol` | 创建请求 | 任务查询 |
| --- | --- | --- |
| `kling_compat` | `POST /v1/media/compat/kling/{operation}/{model}` | `GET /v1/media/compat/kling/tasks?task_ids={task_id}` |
| `apigo` | `POST /v1/media/tasks` | `GET /v1/media/tasks/{task_id}` |

Kling 兼容任务也可以按调用方提供的订单 ID 查询：`GET /v1/media/compat/kling/tasks?external_task_ids={external_id}`。节点会提交一次请求，轮询任务，下载生成完成的视频，并输出 `VIDEO`、`video_id`、`duration` 和 `task_id`。

创建响应返回有效任务 ID 后，节点会在轮询前以 INFO 级别记录该 ID。任务或下载出错时，如果已经取得任务 ID，错误信息中也会包含该 ID。如果创建响应在节点收到 ID 前丢失，请先使用已保存的外部 ID 或幂等键调查原请求，再考虑重新排队。

## 4. 选择节点并填写输入

三个节点都需要 `prompt`。通用设置如下：

| 输入 | 默认值 | 行为 |
| --- | --- | --- |
| `duration` | `5` | 以整秒计；可选时长取决于所选模型。 |
| `resolution` | 空白 | 留空时沿用模型默认分辨率。 |
| `dynamic_range` | `default` | 可选 `default`、`sdr` 或 `hdr`；`default` 不发送覆盖设置。 |
| `aspect_ratio` | 有该输入时为空白 | 文生和 Omni 可选此项。图生比例随首帧。 |
| `audio` | `default` | 仅 Omni 提供：`default`、`native` 或 `original`。选择 `original` 时必须提供视频输入。 |
| `callback_url` | 空白 | 可选的 HTTPS 回调地址，最多 2048 个字符，不能包含凭据或 fragment。留空时不发送该字段。 |

统一协议将 `callback_url` 放在请求顶层；Kling 兼容协议将其放在 `options.callback_url`。ApiGo 网关必须能够访问回调地址。节点仍会轮询结果；节点完成本身不能证明回调已送达。工作流可能保存回调地址及其查询参数。

| 节点 | 图像/视频输入 | 说明 |
| --- | --- | --- |
| `BYOKey ApiGo Kling Text to Video` | 无 | 需要时填写 `aspect_ratio`。 |
| `BYOKey ApiGo Kling Image to Video` | 必填 `first_frame`；可选 `middle_frames` 和 `last_frame` | `middle_frames` 接收 `IMAGE` batch。提示词中的引用名为 `@middle1`、`@middle2` 等。视频比例随 `first_frame`。 |
| `BYOKey ApiGo Kling Omni Video` | 可选 `reference_images` batch、`reference_video_url` 和 `base_video_url` | 参考图引用名为 `@image1`、`@image2` 等。`reference_video_url` 使用引用名 `@motion`；`base_video_url` 使用 `@source`，并自动作为视频编辑输入。视频 URL 必须是公开的 HTTP(S) 地址。 |

## 5. 使用稳定任务标识恢复请求

`external_task_id` 仅适用于 `kling_compat`。同一订单请保留相同值；创建响应超时或丢失时，可用 `external_task_ids` 查询该订单。`apigo` 不接受 `external_task_id`。

两种协议都会发送 `Idempotency-Key`。可以为同一订单填写并保留相同的 `idempotency_key`。留空时，节点每次执行都会生成新 Key。节点不会自动重复提交创建请求；留空幂等键后手动重新排队，可能创建一条新的收费任务。重试前先按任务 ID 或外部 ID 查询已有任务。

## 常见问题

| 现象 | 检查项 |
| --- | --- |
| 返回 `401` 或 `403` | 确认 Key 别名与正式或 PRE 地址匹配，并检查账户是否有权调用所选模型和路由。 |
| 创建时返回 `404` | 核对 `base_url`、所选协议、操作类型和模型代码。 |
| 轮询超时 | 远端任务可能仍在运行。手动重新排队前，先按同一任务 ID 或外部 ID 查询。 |
| 任务完成但没有 `VIDEO` 输出 | 检查任务结果，以及节点是否报告视频下载错误。 |
