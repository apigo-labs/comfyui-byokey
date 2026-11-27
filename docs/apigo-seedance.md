# Generate a Seedance video in ComfyUI with ApiGo

[English](apigo-seedance.md) · [简体中文](apigo-seedance.zh-CN.md) · [Project README](../README.md)

This guide configures the ApiGo adaptation of BYOKey for the production API at `https://api.apigo.ai`. The example requests a five-second, 720p video with audio and saves it as an MP4.

Running the example requires an ApiGo production key with access to Seedance 2.0 on the selected route. The output preview below comes from an earlier PRE run.

## 1. Install the nodes

In a terminal, use the `custom_nodes` directory of the ComfyUI instance you run. Replace the example path with that directory.

```bash
cd "/path/to/ComfyUI/custom_nodes"
git clone https://github.com/apigo-labs/comfyui-byokey.git
```

If you already have upstream BYOKey installed, disable it or move its folder out of `custom_nodes` before installing this adaptation. Both copies register the same node names. If you already use the ApiGo adaptation, update it from `main`. Restart ComfyUI, then search for **BYOKey Seedance 2.0 Text to Video** in the node library under `api/byokey/video`.

## 2. Set up the API key

On macOS or Linux, prepare the key file as the user who runs ComfyUI:

```bash
install -d -m 700 "$HOME/.config/comfyui-byokey"
(umask 077; touch "$HOME/.config/comfyui-byokey/apigo.key")
chmod 600 "$HOME/.config/comfyui-byokey/apigo.key"
```

Open `~/.config/comfyui-byokey/apigo.key` in a text editor and save just the production key in plain text. On Windows, create `.config\comfyui-byokey\apigo.key` in the home folder of the user who runs ComfyUI and restrict access to that user. Use the `.key` extension when saving.

The example uses `@apigo` in `api_key`. The node reads `apigo.key` only for the production API, so the workflow and the MP4's workflow metadata contain the alias. The PRE alias `@apigo-pre` uses its own key file. A key entered directly in the node can be saved with the workflow and its outputs.

## 3. Import the five-second workflow

Save the [example workflow JSON](examples/apigo-seedance-text-to-video.json) as a raw `.json` file. In ComfyUI, choose **Menu → File → Open** and select it, or drag the file onto the canvas.

![ComfyUI canvas with BYOKey Seedance connected to Save Video and the Run button above](images/apigo-seedance-workflow.jpg)

The BYOKey node's `video` output connects to **Save Video** (`保存视频` in the screenshot). The screenshot shows an earlier version of the node. In the current version, the `protocol` selector is below `max_wait`. If you build the workflow by hand, connect those ports and use the values below.

| Node | Field | Example value |
| --- | --- | --- |
| BYOKey Seedance | `api_key` | `@apigo` |
| BYOKey Seedance | `base_url` | `https://api.apigo.ai` |
| BYOKey Seedance | `model` | `Seedance 2.0` |
| BYOKey Seedance | `protocol` | `seedance_native` or `apigo` |
| BYOKey Seedance | `duration`, `resolution`, `ratio` | `5`, `720p`, `16:9` |
| BYOKey Seedance | `generate_audio` | On |
| Save Video | `filename_prefix`, format, codec | `ApiGo/Seedance`, `mp4`, `auto` |

Use the same `base_url` and key for both protocols. The node appends the creation path and polls the same path with the returned task ID.

| `protocol` | Creation path | Video URL in the query response |
| --- | --- | --- |
| `seedance_native` | `/v1/media/compat/byteplus/api/v3/contents/generations/tasks` | `content.video_url` |
| `apigo` | `/v1/media/tasks` | `result.content.video_url` |

The example selects `seedance_native`. Existing workflows without a protocol value also use `seedance_native`. The node accepts `https://api-pre.apigo.ai` with `@apigo-pre`. ApiGo native compatibility accepts Seedance 2.0 and 2.5. Choose `apigo` for Seedance 2.0 Fast when the model is available to your key. The two BYOKey nodes generate new videos from text or first/last frames, with durations of 4–15 seconds.

## 4. Run and find the MP4

1. Edit `prompt` to describe your video. Set the batch count to `1` and click **Run** (`运行`). Generation uses the ApiGo account associated with your key.
2. Follow the task queue in ComfyUI. The node submits the request, polls the task ID, and downloads the video URL returned on success. It supplies the clip to **Save Video**.
3. After the job finishes, play the video in the **Save Video** node. The example writes `ApiGo/Seedance_*.mp4` under your configured ComfyUI output folder, which defaults to `ComfyUI/output`.

![Selected frames from a previously generated ApiGo Seedance lighthouse video at dawn](images/apigo-seedance-preview.jpg)

Preview frames from the earlier ApiGo PRE lighthouse video.

## Production verification (2026-11-27)

Four real Seedance 2.0 (`dreamina-seedance-2-0-260128`) generation jobs ran through ComfyUI MCP against `https://api.apigo.ai`. Each requested 5 seconds at 480p and 16:9. Both image-to-video jobs used the same lighthouse image as the first frame. All four jobs succeeded, and the downloaded MP4s decoded successfully at 864 × 496 pixels and 5.04 seconds.

| `protocol` | Text-to-video | Image-to-video | Billed image-to-video output | Actual image-to-video charge (USD) |
| --- | --- | --- | ---: | ---: |
| `apigo` | Succeeded | Succeeded | 50,638 tokens | 0.354466 |
| `seedance_native` | Succeeded | Succeeded | 50,638 tokens | 0.354466 |

The production call logs and `GET /v1/media/tasks/{task_id}/billing` agreed for both image-to-video jobs. Each bill was finalized and applied `480p_without_video` at USD 7 per million video output tokens with zero free tokens. The actual charge (`chargedAmountUsd`) was USD 0.354466 per job, for a total of **101,276 tokens and USD 0.708932**.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Missing BYOKey node | Confirm this adaptation is in the running instance's `custom_nodes` directory and restart ComfyUI. |
| Key file is unreadable or empty | Check the filename, contents, and read access for the user who runs ComfyUI. |
| API returns `401` or `403` | Check that your key belongs to ApiGo production and can use `Seedance 2.0`. The guide covers the standard text-to-video model. |
| API returns `404` when submitting | Check the gateway address and confirm that the selected protocol is enabled. |
| Polling times out or reports `expired` | Check the task status in ApiGo before starting a new generation. A local timeout can leave a generation running remotely. |
| Task succeeds but no MP4 appears | Check the `VIDEO` connection, the output folder, and any download error on the Seedance node. An expired signed link can cause an HTTP `403` during download. |
