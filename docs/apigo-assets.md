# Use ApiGo workspace assets in ComfyUI

[English](apigo-assets.md) · [简体中文](apigo-assets.zh-CN.md) · [Project README](../README.md)

`BYOKey ApiGo Asset Link` (`BYOKey_ApiGo_AssetLink`) is in `api/byokey/assets`. It creates temporary links to ready images and videos in a workspace. Audio is not supported.

After installing the plugin and restarting ComfyUI, import the [download example workflow](examples/apigo-asset-link.json). It selects PRE and leaves the asset ID blank. Use the buttons on the node without queuing the workflow.

## Configure access

Use this node only on a trusted, single-user ComfyUI server bound to loopback (`localhost`, `127.0.0.1`, or `::1`). Do not use it with a public listen address, multi-user mode, `enable-cors-header`, or offline mode. The key file belongs to the home directory of the user running the ComfyUI server, which may differ from your browser's user.

Create a Workspace OpenAPI Key separate from the inference key. Save it as plain text in the appropriate file and restrict access to the server user (on macOS/Linux, recommended mode `600`). The key is not stored in the workflow.

| `environment` | Key file under `~/.config/comfyui-byokey/` | OpenAPI origin |
| --- | --- | --- |
| `PRO` (default) | `apigo-openapi.key` | `https://openapi.apigo.ai` |
| `PRE` | `apigo-openapi-pre.key` | `https://openapi-pre.apigo.ai` |

## Select and download an asset

1. Select the environment and click **Browse assets**. Filter by name and image/video type, and use pagination to find an item. The list covers the workspace bound to the key and may include assets from other members. Only ready images and videos can be selected. Browsing uses `GET /v1/assets` and requires `assets:read`.
2. Alternatively, enter an `asset_id` as `wma_...` or `asset://wma_...`. Direct entry needs `assets:download` and does not require `assets:read`; an `mlib` ID is not supported.
3. Click **Get download link** to call `POST /v1/assets/{id}/download-link`. This action does not call a model. Use **Copy link** or **Open link** and save the file from the browser.

The response contains `data.url` and `data.expires_at`. A link expires after 30 minutes or when the asset is deleted. Treat it as a credential. Avoid sharing it or recording it with a preview node. Actual reads may incur traffic charges.

## Use a link in a workflow

The node outputs `url` and `expires_at` as `STRING`. Connect `url` to the ApiGo Aliyun video node's `first_frame_url`, `last_frame_url`, `reference_image_urls`, or `reference_video_urls`, as appropriate for the asset and model. Frame inputs cannot be combined with reference lists. See the [Wan guide](apigo-wan.md) for the supported inputs.

Video URLs also work with the `reference_video_url` and `base_video_url` inputs on [Kling Omni](apigo-kling.md). Seedance and Kling image-to-video frame inputs require an `IMAGE`. Download the image and use Load Image to connect it.

The asset node saves only its environment and asset ID in the workflow. When either input is connected, execution uses the linked value. Disconnect these inputs to browse or request a link with the buttons.

Every execution requests a fresh link and invalidates the downstream cache. Repeating a run can submit another billable generation even if the URL stays the same. To resume a known Wan task, disconnect the asset node and set the original `resume_task_id`. If the submission outcome is uncertain, check task records before retrying.

ComfyUI may include input links in the task history when a downstream node fails. Remove links and their `token` values before sharing logs or screenshots.

## Call the Workspace OpenAPI directly

With a known asset ID, you can skip ComfyUI. This PRE example reads the Workspace OpenAPI Key and asset ID from environment variables. Fetch the returned `data.url` with GET without sending the key again.

```bash
curl -fsS -X POST "https://openapi-pre.apigo.ai/v1/assets/${ASSET_ID}/download-link" \
  -H "Authorization: Bearer ${WORKSPACE_OPENAPI_KEY}"
```
