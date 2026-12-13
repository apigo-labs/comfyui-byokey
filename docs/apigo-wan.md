# Use ApiGo Aliyun video models in ComfyUI

[English](apigo-wan.md) · [简体中文](apigo-wan.zh-CN.md) · [Project README](../README.md)

This guide covers `BYOKey ApiGo Aliyun Video (HappyWan / Wan 3.0)`. The existing direct `BYOKey Wan ...` nodes remain unchanged. This ApiGo node uses the unified Media Tasks API. Check that your ApiGo workspace can use the selected model and action before submitting a live request.

## Install and find the node

Install this repository in the `custom_nodes` directory of the ComfyUI instance you run, then restart ComfyUI. Search under `api/byokey/video` for `BYOKey ApiGo Aliyun Video (HappyWan / Wan 3.0)`. Its internal node ID is `BYOKey_ApiGo_Wan_Video`.

## Configure the ApiGo key and gateway

Use an ApiGo inference key that has access to the selected model. Save the production key in `~/.config/comfyui-byokey/apigo.key` or the PRE key in `~/.config/comfyui-byokey/apigo-pre.key`. Restrict access to the account running ComfyUI. Use an alias to keep the key out of saved workflows.

| Input | Value | Behavior |
| --- | --- | --- |
| `api_key` | `@apigo` | Uses the production key with `https://api.apigo.ai`. |
| `api_key` | `@apigo-pre` | Uses the PRE key with `https://api-pre.apigo.ai`. |
| `base_url` | `https://api.apigo.ai` | Default. Set `https://api-pre.apigo.ai` when using PRE. |
| `model` | `happywan`, `happywan-prime`, `wan3.0-video`, `wan3.0-video-prime` | Select a public model code enabled for your workspace. |

The node submits to `POST /v1/media/tasks` and queries tasks with `GET /v1/media/tasks/{task_id}`. The following settings apply to new tasks.

| Input | Default | Options or behavior |
| --- | --- | --- |
| `duration` | `5` seconds | HappyWan supports 2–45 seconds and Wan 3.0 supports 2–30 seconds. |
| `resolution` | `720P` | `480P`, `720P`, or `1080P`. |
| `ratio` | `16:9` | Aspect ratio for the output video. |
| `audio` | `default` | `default`, `on`, or `off`. |
| `action` | `generate.video` | Choose `edit.video` to edit a reference video. This action requires `reference_video_urls`. |
| `poll_interval` | `5` seconds | Interval between task queries. |
| `max_wait` | `900` seconds | Maximum time to wait for completion. |
| `callback_url` | Empty | Optional HTTPS callback URL. |
| `idempotency_key` | Empty | Optional key to identify the same creation request when recovering from an uncertain submission. |

Enter `prompt` for a new task. Each of `reference_image_urls`, `reference_video_urls`, and `reference_audio_urls` accepts one accessible HTTPS URL per line. `first_frame_url` and `last_frame_url` are optional frame inputs. Do not combine either with any reference URL list. `edit.video` requires at least one URL in `reference_video_urls`.

## Resume a task and save the video

When `resume_task_id` is non-empty, the node only queries `GET /v1/media/tasks/{task_id}`. It does not create another task, so it does not submit a new billable generation. In this mode, `prompt` may be empty. Leave `resume_task_id` empty to create a task.

Connect the node's `VIDEO` output to ComfyUI's **Save Video** node to save the result. The other outputs are `task_id` and `served_model`. The latter may be empty when ApiGo cannot identify the actual public model. The node does not query billing automatically.

If submission times out, keep the original `idempotency_key` and any `request_id` in the error. The node shows its generated key if you left the field blank. Retry the same request within 24 hours using the same inputs and key. For HTTP `409`, check that the returned task belongs to the intended order, then enter its `task_id` in `resume_task_id`.

To check charges, use the same workspace key with `GET /v1/media/tasks/{task_id}/billing`. Wait until `billingStatus` is `finalized`, then read `bill.chargedAmountUsd`. Input and output video use separate billing quantities and may be charged differently. Task success or a pending bill does not establish the final charge.
