# 在 ComfyUI 用 ApiGo 生成 Seedance 视频

[English](apigo-seedance.md) · [简体中文](apigo-seedance.zh-CN.md) · [项目 README](../README.zh-CN.md)

本手册把 BYOKey 的 ApiGo 适配版接到正式 API `https://api.apigo.ai`。示例请求生成一条带音频的 5 秒 720p 视频，并保存为 MP4。

运行示例需要正式 Key 有权通过所选路由调用 Seedance 2.0。下方出片预览来自此前的 PRE 验证。

## 1. 安装节点

在终端进入正在使用的 ComfyUI 实例的 `custom_nodes` 目录。将下面的示例路径换成实际目录。

```bash
cd "/path/to/ComfyUI/custom_nodes"
git clone https://github.com/apigo-labs/comfyui-byokey.git
```

如果已安装上游 BYOKey，先停用它，或把原插件目录移出 `custom_nodes`，再安装这一版。两份插件注册的节点名称相同。如果已经使用 ApiGo 适配版，请从 `main` 更新插件。重启 ComfyUI 后，在节点库的 `api/byokey/video` 分类中搜索 **BYOKey Seedance 2.0 Text to Video**。

## 2. 配置 API Key

在 macOS 或 Linux 上，用运行 ComfyUI 的账户准备密钥文件。

```bash
install -d -m 700 "$HOME/.config/comfyui-byokey"
(umask 077; touch "$HOME/.config/comfyui-byokey/apigo.key")
chmod 600 "$HOME/.config/comfyui-byokey/apigo.key"
```

用文本编辑器打开 `~/.config/comfyui-byokey/apigo.key`，仅写入正式 Key 并保存为纯文本。Windows 用户在运行 ComfyUI 的账户主目录下创建 `.config\comfyui-byokey\apigo.key`，将文件访问权限限于该账户，保存时使用 `.key` 后缀。

示例的 `api_key` 填 `@apigo`。节点只对正式 API 读取 `apigo.key`，工作流和 MP4 的工作流元数据里保存的是引用。PRE 的 `@apigo-pre` 使用独立的 Key 文件。直接在节点里填写真实 Key 时，它可能随工作流和导出文件一起保存。

## 3. 导入 5 秒工作流

将[示例工作流 JSON](examples/apigo-seedance-text-to-video.json) 保存为原始 `.json` 文件。在 ComfyUI 选择 **菜单 → 文件 → 打开**，或把文件拖进画布。

![ComfyUI 画布中 BYOKey Seedance 连接到保存视频节点，上方为运行按钮](images/apigo-seedance-workflow.jpg)

BYOKey 节点的 `video` 输出连到 **保存视频（Save Video）**。截图使用的是早期版本，当前版本的 `protocol` 下拉框位于 `max_wait` 下方。手动搭建时，连接这两个端口，然后按下面填写。

| 节点 | 字段 | 示例值 |
| --- | --- | --- |
| BYOKey Seedance | `api_key` | `@apigo` |
| BYOKey Seedance | `base_url` | `https://api.apigo.ai` |
| BYOKey Seedance | `model` | `Seedance 2.0` |
| BYOKey Seedance | `protocol` | `seedance_native` 或 `apigo` |
| BYOKey Seedance | `duration`、`resolution`、`ratio` | `5`、`720p`、`16:9` |
| BYOKey Seedance | `generate_audio` | 开启 |
| 保存视频 | `filename_prefix`、格式、编码器 | `ApiGo/Seedance`、`mp4`、`auto` |

两种协议填写相同的 `base_url` 和 Key。节点会拼接创建路径，再用同一路径加返回的任务 ID 轮询。

| `protocol` | 创建路径 | 查询响应中的视频地址 |
| --- | --- | --- |
| `seedance_native` | `/v1/media/compat/byteplus/api/v3/contents/generations/tasks` | `content.video_url` |
| `apigo` | `/v1/media/tasks` | `result.content.video_url` |

示例选用 `seedance_native`。未填写协议的旧工作流也默认使用 `seedance_native`。PRE 可以填写 `https://api-pre.apigo.ai`，配合 `@apigo-pre`。ApiGo 原生兼容入口接受 Seedance 2.0 和 2.5。Key 已开通 Seedance 2.0 Fast 时可选 `apigo` 协议调用。两个 BYOKey 节点用于文生或首尾帧生成新视频，时长为 4–15 秒。

## 4. 运行并查看 MP4

1. 修改 `prompt`，描述你想生成的画面。将批次数量设为 `1`，再点 **运行**。ApiGo 使用 Key 所属账户执行生成。
2. 在 ComfyUI 的任务队列查看进度。节点提交请求，按任务 ID 轮询，成功后下载返回的视频并交给 **保存视频**。
3. 任务完成后，在 **保存视频** 节点里播放预览。示例会在 ComfyUI 配置的输出目录下保存 `ApiGo/Seedance_*.mp4`，默认输出目录是 `ComfyUI/output`。

![之前通过 ApiGo Seedance 生成的清晨灯塔视频抽帧](images/apigo-seedance-preview.jpg)

上图是此前在 ApiGo PRE 生成的灯塔视频预览。

## 正式环境验证（2026-11-27）

通过 ComfyUI MCP 在 `https://api.apigo.ai` 上运行了 4 次 Seedance 2.0（`dreamina-seedance-2-0-260128`）真实生成。每次请求 5 秒、480p、16:9。两次图生视频使用同一张灯塔图片作为首帧。4 个任务均成功，下载的 MP4 均通过解码验证，成片规格为 864 × 496 像素、5.04 秒。

| `protocol` | 文生视频 | 图生视频 | 图生视频计费用量 | 图生视频实际扣费（USD） |
| --- | --- | --- | ---: | ---: |
| `apigo` | 成功 | 成功 | 50,638 视频输出 Token | 0.354466 |
| `seedance_native` | 成功 | 成功 | 50,638 视频输出 Token | 0.354466 |

两条图生视频的正式调用日志与 `GET /v1/media/tasks/{task_id}/billing` 回执一致。两笔账单均已结算，使用 `480p_without_video` 计价规则，单价为每百万视频输出 Token 7 美元，免费额度抵扣为 0。每笔实际扣费（`chargedAmountUsd`）为 0.354466 美元，合计 **101,276 Token，实际扣费 0.708932 美元**。

## 常见问题

| 现象 | 检查项 |
| --- | --- |
| 找不到 BYOKey 节点 | 确认适配版在当前实例的 `custom_nodes` 下，再重启 ComfyUI。 |
| 密钥文件无法读取或为空 | 检查文件名、内容，以及运行 ComfyUI 的账户能否读取该文件。 |
| API 返回 `401` 或 `403` | 检查 Key 是否适用于 ApiGo 正式环境，以及是否有 `Seedance 2.0` 调用权限。本手册用的是普通版文生视频。 |
| 提交时 API 返回 `404` | 核对网关地址，并确认所选协议已开通。 |
| 轮询超时或显示 `expired` | 先去 ApiGo 确认任务状态，再发起新的生成。本地超时后，远端任务仍可能在运行。 |
| 任务成功但没看到 MP4 | 检查 `VIDEO` 连线、输出目录，以及 Seedance 节点有无下载报错。下载签名链接过期时可能返回 HTTP `403`。 |
