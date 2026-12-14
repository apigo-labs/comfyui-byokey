# ComfyUI BYOKey — ApiGo adaptation

[English](README.md) | [简体中文](README.zh-CN.md)

Custom ComfyUI nodes for using your own API keys and configurable provider or relay URLs. This repository is an ApiGo adaptation based on [MeteorAndy/comfyui-byokey](https://github.com/MeteorAndy/comfyui-byokey), with upstream history retained. Provider contracts and relay compatibility vary; the node list is not a claim that every provider or workflow has been tested.

## Install

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/apigo-labs/comfyui-byokey.git
```

Restart ComfyUI. Nodes appear under `api/byokey/...`. The project uses ComfyUI's dependencies (`torch`, `aiohttp`, `PIL`, `numpy`, and `av`). When updating from upstream, preserve and revalidate the local ApiGo changes.

## ApiGo: Seedance text to video

The Seedance text and first/last-frame nodes support ApiGo Media Tasks and BytePlus native compatibility at `https://api.apigo.ai`. The guide includes a five-second workflow and explains how to switch protocols. [ApiGo Seedance user guide](docs/apigo-seedance.md)

## ApiGo: Kling text, image, and Omni video

The ApiGo Kling text-to-video, image-to-video, and Omni nodes use a public model code available to your ApiGo key. They default to the Kling compatibility protocol and can use unified Media Tasks. These `BYOKey ApiGo Kling ...` nodes are separate from the existing direct `BYOKey Kling ...` nodes. See the [ApiGo Kling guide](docs/apigo-kling.md).

## Aliyun HappyWan and Wan 3.0 video via ApiGo

The `BYOKey ApiGo Aliyun Video (HappyWan / Wan 3.0)` node uses ApiGo's unified Media Tasks API for four HappyWan and Wan 3.0 model codes. It is separate from the existing direct Wan nodes. See the [ApiGo Aliyun video guide](docs/apigo-wan.md).

## ApiGo workspace assets

Use `BYOKey ApiGo Asset Link` to browse workspace images and videos, download them, or pass temporary links to compatible nodes. See the [ApiGo asset guide](docs/apigo-assets.md).

## General usage

Model nodes expose `api_key` and `base_url`. Choose a base URL and model compatible with the provider or relay; support differs by API. For example, for the OpenAI-compatible LLM node:

```text
api_key:  sk-your-key
base_url: https://api.deepseek.com/v1
model:    deepseek-chat
```

Other examples include `https://dashscope.aliyuncs.com/compatible-mode/v1` with `qwen-max`, or `https://api.openai.com/v1` with `gpt-image-2` in the GPT Image node. Refer to the provider for credentials, model availability, supported parameters, and charges. Some image-input nodes send inline base64 data URIs; the target API must accept them.

## Node list

Output categories are `STRING` for text, `IMAGE` for images, `VIDEO` for video, and `AUDIO` for audio. Actual compatibility depends on the selected API and ComfyUI version.

- Text: OpenAI-compatible LLM, Claude, Gemini, OpenRouter LLM, ByteDance Seed LLM.
- Image generation: GPT Image, Gemini Image, Flux, Stability AI, Grok, Ideogram, Recraft, Reve, Bria, Runway Text to Image.
- Upscale: Magnific, WaveSpeed.
- Video: Seedance 2.0 and 2.5 text/image, Kling direct text/image and ApiGo Kling text/image/Omni, ApiGo Aliyun HappyWan/Wan 3.0, MiniMax text/image, Runway image, Luma text/image, Google Veo, Wan text/image, PixVerse text, Vidu text/image, LTXV text, Grok, Generic Video Gen (submit and poll).
- Audio: ElevenLabs TTS and Sound Effects.

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) for checks and language rules. Licensed under [MIT](LICENSE), with the upstream copyright retained.
