# ComfyUI BYOKey — ApiGo 适配版

[English](README.md) | [简体中文](README.zh-CN.md)

ComfyUI 自定义节点，支持使用自己的 API Key 和可配置的服务商或中转地址。本仓库基于 [MeteorAndy/comfyui-byokey](https://github.com/MeteorAndy/comfyui-byokey) 进行 ApiGo 适配，保留了上游历史。各服务商协议和中转兼容性不同；节点清单不表示所有服务商或工作流均已验证。

## 安装

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/apigo-labs/comfyui-byokey.git
```

重启 ComfyUI，节点位于 `api/byokey/...` 分类。项目使用 ComfyUI 的依赖（`torch`、`aiohttp`、`PIL`、`numpy` 和 `av`）。从上游更新时应保留并重新验证本地 ApiGo 改动。

## ApiGo：Seedance 文生视频

Seedance 文生视频和首尾帧图生视频节点可在 `https://api.apigo.ai` 上使用 ApiGo Media Tasks 统一协议或 BytePlus 原生兼容协议。手册附 5 秒工作流及协议切换说明。[ApiGo Seedance 使用手册](docs/apigo-seedance.zh-CN.md)

## ApiGo：Kling 文生、图生与 Omni 视频

ApiGo Kling 文生、图生和 Omni 节点使用当前 ApiGo Key 可用的公开模型代码，默认选择 Kling 兼容协议，也可使用 Media Tasks 统一协议。`BYOKey ApiGo Kling ...` 节点与现有直接调用 Kling 的 `BYOKey Kling ...` 节点相互独立。参见 [ApiGo Kling 使用手册](docs/apigo-kling.zh-CN.md)。

## 通过 ApiGo 使用 Aliyun HappyWan 和 Wan 3.0 视频

`BYOKey ApiGo Aliyun Video (HappyWan / Wan 3.0)` 节点通过 ApiGo Media Tasks 统一 API 使用四个 HappyWan 和 Wan 3.0 模型代码，与现有直连 Wan 节点相互独立。参见 [ApiGo Aliyun 视频使用手册](docs/apigo-wan.zh-CN.md)。

## ApiGo 工作区素材

使用 `BYOKey ApiGo Asset Link` 浏览工作区图片和视频、下载素材，或将临时链接传给兼容节点。参见 [ApiGo 素材使用手册](docs/apigo-assets.zh-CN.md)。

## 通用使用

模型节点提供 `api_key` 和 `base_url`。根据服务商或中转的协议选择地址与模型；各 API 支持范围不同。例如 OpenAI 兼容 LLM 节点：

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
- 视频：Seedance 2.0 和 2.5 文生/图生、Kling 直连文生/图生与 ApiGo Kling 文生/图生/Omni、ApiGo Aliyun HappyWan/Wan 3.0、MiniMax 文生/图生、Runway 图生、Luma 文生/图生、Google Veo、Wan 文生/图生、PixVerse 文生、Vidu 文生/图生、LTXV 文生、Grok、通用 Video Gen（提交并轮询）。
- 音频：ElevenLabs TTS 和 Sound Effects。

## 贡献与许可

检查入口和语言规则见 [CONTRIBUTING.zh-CN.md](CONTRIBUTING.zh-CN.md)。项目采用 [MIT 许可](LICENSE)，保留上游版权声明。
