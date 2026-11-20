# ComfyUI BYOKey — ApiGo 适配版

[English](README.md) | [简体中文](README.zh-CN.md)

ComfyUI 自定义节点，支持使用自己的 API Key 和可配置的服务商或中转地址。本仓库基于 [MeteorAndy/comfyui-byokey](https://github.com/MeteorAndy/comfyui-byokey) 进行 ApiGo 适配，保留了上游历史。各服务商协议和中转兼容性不同；节点清单不表示所有服务商或工作流均已验证。

## 安装

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/apigo-labs/comfyui-byokey.git
```

重启 ComfyUI，节点位于 `api/byokey/...` 分类。项目使用 ComfyUI 的依赖（`torch`、`aiohttp`、`PIL`、`numpy` 和 `av`）。从上游更新时应保留并重新验证本地 ApiGo 改动。

## ApiGo PRE：Seedance 文生视频

1. 将 PRE API Key 以纯文本保存在 `~/.config/comfyui-byokey/apigo-pre.key`，并将文件访问权限限制为当前用户。不要提交密钥，也不要分享包含直接填写密钥的工作流。
2. 添加 **BYOKey Seedance 2.0 Text to Video** 节点并设置：

```text
api_key:    @apigo-pre
base_url:   https://api-pre.apigo.ai/v1/media/compat/byteplus
model:      Seedance 2.0
duration:   5
resolution: 720p
ratio:      16:9
```

输入提示词并运行节点。`@apigo-pre` 仅在上述精确 PRE 基址下读取本机密钥，末尾可带斜杠；仍可直接填写真实 Key。节点会自动追加 `/api/v3/contents/generations/tasks`，因此基址中不要重复包含 `/api/v3`。界面中的 `Seedance 2.0` 对应 `dreamina-seedance-2-0-260128`。

原生请求使用顶层 `model` 和 `content`，返回任务 `id`，随后轮询任务接口读取 `status` 和 `content.video_url`。`expired` 是终态失败。下载视频时不携带 API bearer token，保留签名 URL 的编码，HTTP 错误消息不暴露下载 URL。

PRE 文生视频已验证；PRE 上的 Seedance Fast 和图生视频尚未验证。已检查本地 loopback 测试及此前真实任务的状态查询和下载；本次迁移没有提交新的付费生成任务。

## 通用使用

每个节点提供 `api_key` 和 `base_url`。根据服务商或中转的协议选择地址与模型；各 API 支持范围不同。例如 OpenAI 兼容 LLM 节点：

```text
api_key:  sk-your-key
base_url: https://api.deepseek.com/v1
model:    deepseek-chat
```

其他示例包括 `https://dashscope.aliyuncs.com/compatible-mode/v1` 配合 `qwen-max`，或在 GPT Image 节点中使用 `https://api.openai.com/v1` 和 `gpt-image-2`。凭证、模型可用性、支持参数及费用请以服务商说明为准。部分图片输入节点发送 inline base64 data URI，目标 API 必须支持该格式。

## 节点清单

输出类别为文本 `STRING`、图像 `IMAGE`、视频 `VIDEO` 和音频 `AUDIO`。实际兼容性取决于所选 API 和 ComfyUI 版本。

- 文本：OpenAI 兼容 LLM、Claude、Gemini、OpenRouter LLM、ByteDance Seed LLM。
- 图像生成：GPT Image、Gemini Image、Flux、Stability AI、Grok、Ideogram、Recraft、Reve、Bria、Runway Text to Image。
- 超分：Magnific、WaveSpeed。
- 视频：Seedance 2.0 文生/图生、Kling 文生/图生、MiniMax 文生/图生、Runway 图生、Luma 文生/图生、Google Veo、Wan 文生/图生、PixVerse 文生、Vidu 文生/图生、LTXV 文生、Grok、通用 Video Gen（提交并轮询）。
- 音频：ElevenLabs TTS 和 Sound Effects。

## 贡献与许可

检查入口和语言规则见 [CONTRIBUTING.zh-CN.md](CONTRIBUTING.zh-CN.md)。项目采用 [MIT 许可](LICENSE)，保留上游版权声明。
