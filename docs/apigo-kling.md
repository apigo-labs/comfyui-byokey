# Use ApiGo Kling video nodes in ComfyUI

[English](apigo-kling.md) · [简体中文](apigo-kling.zh-CN.md) · [Project README](../README.md)

This guide covers the three ApiGo-specific Kling nodes. The existing `BYOKey Kling Text to Video` and `BYOKey Kling Image to Video` nodes call Kling directly and remain separate. Confirm ApiGo account access and route/model enablement before making a live request.

## 1. Install the nodes

In a terminal, use the `custom_nodes` directory of the ComfyUI instance you run. Replace the example path with that directory.

```bash
cd /path/to/ComfyUI/custom_nodes
git clone https://github.com/apigo-labs/comfyui-byokey.git
```

If the upstream BYOKey plugin is installed, disable that copy or move it out of `custom_nodes` before using this adaptation. Restart ComfyUI and search under `api/byokey/video` for:

- `BYOKey ApiGo Kling Text to Video`
- `BYOKey ApiGo Kling Image to Video`
- `BYOKey ApiGo Kling Omni Video`

Keep using `BYOKey Kling Text to Video` or `BYOKey Kling Image to Video` when you want the separate direct-Kling nodes.

## 2. Configure the key and gateway

On macOS or Linux, prepare the local key files as the user who runs ComfyUI:

```bash
install -d -m 700 "$HOME/.config/comfyui-byokey"
(umask 077; touch "$HOME/.config/comfyui-byokey/apigo.key")
chmod 600 "$HOME/.config/comfyui-byokey/apigo.key"
(umask 077; touch "$HOME/.config/comfyui-byokey/apigo-pre.key")
chmod 600 "$HOME/.config/comfyui-byokey/apigo-pre.key"
```

Save the production key as plain text in `~/.config/comfyui-byokey/apigo.key` and, if needed, the PRE key in `apigo-pre.key`. On Windows, create `.config\comfyui-byokey\apigo.key` and `apigo-pre.key` under the home folder of the ComfyUI user and restrict access to that user.

| Input | Value | Notes |
| --- | --- | --- |
| `api_key` | `@apigo` or a literal key | `@apigo` reads `apigo.key` only with the production ApiGo host `https://api.apigo.ai`. |
| `api_key` | `@apigo-pre` | Reads `apigo-pre.key` only with the PRE host `https://api-pre.apigo.ai`. |
| `base_url` | `https://api.apigo.ai` | Default. A gateway origin or its Kling compatibility base ending in `/v1/media/compat/kling` is accepted. |
| `model` | A public ApiGo model code | Enter a model code available to your tenant. The node does not map or hard-code Kling model aliases. |

A literal API key can be saved with the ComfyUI workflow. The aliases keep the key value in the local file instead of the workflow.

## 3. Select the protocol and check the outputs

The `protocol` input defaults to `kling_compat`. Select `apigo` to use the unified Media Tasks API.

| `protocol` | Create request | Task query |
| --- | --- | --- |
| `kling_compat` | `POST /v1/media/compat/kling/{operation}/{model}` | `GET /v1/media/compat/kling/tasks?task_ids={task_id}` |
| `apigo` | `POST /v1/media/tasks` | `GET /v1/media/tasks/{task_id}` |

For Kling compatibility tasks, ApiGo also supports lookup by the caller-supplied order ID: `GET /v1/media/compat/kling/tasks?external_task_ids={external_id}`. The node submits once, polls the task, downloads the completed video, and returns `VIDEO`, `video_id`, `duration`, and `task_id`.

Once the create response supplies a valid task ID, the node logs that ID at INFO level before polling. A task or download error also includes the ID when it is known. If the create response is lost before the node receives an ID, use the saved external ID or idempotency key to investigate the original request before requeueing it.

## 4. Choose a node and set its inputs

All three nodes require `prompt`. Their common settings are:

| Input | Default | Behavior |
| --- | --- | --- |
| `duration` | `5` | Whole seconds; allowed values depend on the selected model. |
| `resolution` | Empty | Empty leaves resolution selection to the model default. |
| `dynamic_range` | `default` | Choose `default`, `sdr`, or `hdr`. `default` omits the override. |
| `aspect_ratio` | Empty where available | Optional on text-to-video and Omni. Image-to-video follows the first frame. |
| `audio` | `default` | Omni only: `default`, `native`, or `original`. `original` requires a video input. |
| `callback_url` | Empty | Optional HTTPS callback URL, up to 2048 characters, without credentials or a fragment. Empty omits the field. |

The unified protocol sends `callback_url` at the request top level; Kling compatibility sends it in `options.callback_url`. The callback endpoint must be reachable by the ApiGo gateway. The node still polls for the result; a completed node does not itself confirm callback delivery. A workflow may save the callback URL, including any query parameters.

| Node | Image/video inputs | Notes |
| --- | --- | --- |
| `BYOKey ApiGo Kling Text to Video` | None | Add `aspect_ratio` if needed. |
| `BYOKey ApiGo Kling Image to Video` | Required `first_frame`; optional `middle_frames` and `last_frame` | `middle_frames` accepts an `IMAGE` batch. Prompt references are `@middle1`, `@middle2`, and so on. Aspect ratio follows `first_frame`. |
| `BYOKey ApiGo Kling Omni Video` | Optional `reference_images` batch, `reference_video_url`, and `base_video_url` | Reference image IDs are `@image1`, `@image2`, and so on. `reference_video_url` is referenced as `@motion`; `base_video_url` is referenced as `@source` and makes the request an edit. Video URLs must be public HTTP(S) URLs. |

## 5. Keep task IDs stable when recovering a request

`external_task_id` is available only with `kling_compat`. Keep the same value for one order so you can query that order with `external_task_ids` if the creation response times out or is lost. `apigo` does not accept `external_task_id`.

Both protocols send `Idempotency-Key`. You can fill and retain `idempotency_key` for the same order. If it is empty, the node generates a new key each time it runs. The node does not automatically resubmit a creation request; manually queueing it again with an empty key may create a new billable task. Check the existing task by task ID or external ID before retrying.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `401` or `403` | Match the API key alias to the production or PRE host, then confirm the account can use the selected model and route. |
| `404` on creation | Check `base_url`, the selected protocol, operation, and model code. |
| Polling times out | The remote task may still be running. Query the same task or external ID before manually queueing another request. |
| Task completes but no `VIDEO` output appears | Check the task result and the video download error on the node. |
