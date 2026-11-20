# ComfyUI BYOKey — ApiGo adaptation

[English](README.md) | [简体中文](README.zh-CN.md)

Custom ComfyUI nodes for using your own API keys and configurable provider or relay URLs. This repository is an ApiGo adaptation based on [MeteorAndy/comfyui-byokey](https://github.com/MeteorAndy/comfyui-byokey), with upstream history retained. Provider contracts and relay compatibility vary; the node list is not a claim that every provider or workflow has been tested.

## Install

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/apigo-labs/comfyui-byokey.git
```

Restart ComfyUI. Nodes appear under `api/byokey/...`. The project uses ComfyUI's dependencies (`torch`, `aiohttp`, `PIL`, `numpy`, and `av`). When updating from upstream, preserve and revalidate the local ApiGo changes.

## ApiGo PRE: Seedance text to video

1. Store the PRE API key in `~/.config/comfyui-byokey/apigo-pre.key` as plain text, restricting file access to your user. Do not commit the key or share a workflow containing a directly entered key.
2. Add **BYOKey Seedance 2.0 Text to Video** and set:

```text
api_key:    @apigo-pre
base_url:   https://api-pre.apigo.ai/v1/media/compat/byteplus
model:      Seedance 2.0
duration:   5
resolution: 720p
ratio:      16:9
```

Enter a prompt and run the node. `@apigo-pre` reads the local key only for the exact PRE base above, optionally with a trailing slash. A real key can still be entered directly. The node appends `/api/v3/contents/generations/tasks`; do not include `/api/v3` in the base URL. The UI choice `Seedance 2.0` maps to `dreamina-seedance-2-0-260128`.

The native request sends top-level `model` and `content`, receives a task `id`, and polls the task endpoint for `status` and `content.video_url`. `expired` is a terminal failure. Video download omits the API bearer token, preserves encoded signed URLs, and does not expose the download URL in HTTP error messages.

PRE text-to-video has been verified; Seedance Fast and image-to-video on PRE have not been verified. Local loopback checks and an earlier real task status/download were checked; this migration did not submit a new paid generation.

## General usage

Each node exposes `api_key` and `base_url`. Choose a base URL and model compatible with the provider or relay; support differs by API. For example, for the OpenAI-compatible LLM node:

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
- Video: Seedance 2.0 text/image, Kling text/image, MiniMax text/image, Runway image, Luma text/image, Google Veo, Wan text/image, PixVerse text, Vidu text/image, LTXV text, Grok, Generic Video Gen (submit and poll).
- Audio: ElevenLabs TTS and Sound Effects.

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) for checks and language rules. Licensed under [MIT](LICENSE), with the upstream copyright retained.
