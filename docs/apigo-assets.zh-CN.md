# 在 ComfyUI 中使用 ApiGo 工作区素材

[English](apigo-assets.md) · [简体中文](apigo-assets.zh-CN.md) · [项目 README](../README.zh-CN.md)

`BYOKey ApiGo Asset Link`（`BYOKey_ApiGo_AssetLink`）位于 `api/byokey/assets` 分类，用于为工作区中 ready 状态的图片和视频创建临时链接，不支持音频。

安装插件并重启 ComfyUI 后，可以导入[下载示例工作流](examples/apigo-asset-link.json)。示例选用 PRE，未填写素材 ID。使用节点上的按钮即可下载，无需点击工作流的“运行”。

## 配置访问权限

仅在可信的单用户 ComfyUI 服务中使用此节点，服务必须绑定回环地址（`localhost`、`127.0.0.1` 或 `::1`）。不要使用公开监听地址、multi-user 模式、`enable-cors-header` 或 offline 模式。密钥文件位于运行 ComfyUI 服务的用户家目录，该用户可能与浏览器所在用户不同。

创建单独的 Workspace OpenAPI Key，不要使用推理 Key。将它以纯文本保存到对应文件，并限制为服务用户可访问（macOS/Linux 建议权限为 `600`）。Key 不会保存在工作流中。

| `environment` | `~/.config/comfyui-byokey/` 下的密钥文件 | OpenAPI 地址 |
| --- | --- | --- |
| `PRO`（默认） | `apigo-openapi.key` | `https://openapi.apigo.ai` |
| `PRE` | `apigo-openapi-pre.key` | `https://openapi-pre.apigo.ai` |

## 选择和下载素材

1. 选择环境并点击 **Browse assets**。可按名称和图片/视频类型筛选，并翻页查找。列表覆盖 Key 绑定的工作区，可能包含其他成员的素材。只能选择 ready 状态的图片和视频。浏览调用 `GET /v1/assets`，需要 `assets:read` 权限。
2. 也可以直接输入 `wma_...` 或 `asset://wma_...` 格式的 `asset_id`。直接输入需要 `assets:download`，不需要 `assets:read`；不支持 `mlib` ID。
3. 点击 **Get download link** 调用 `POST /v1/assets/{id}/download-link`，此操作不会调用模型。使用 **Copy link** 或 **Open link**，然后在浏览器中另存文件。

响应包含 `data.url` 和 `data.expires_at`。链接在 30 分钟后或素材删除时失效。请将链接视为凭证，不要分享，也不要通过预览节点记录。实际读取可能产生流量费用。

## 在工作流中使用链接

节点以 `STRING` 输出 `url` 和 `expires_at`。可根据素材和模型，将 `url` 连接到 ApiGo Aliyun 视频节点的 `first_frame_url`、`last_frame_url`、`reference_image_urls` 或 `reference_video_urls`。帧输入不能与参考素材列表混用。支持的输入参见 [Wan 使用手册](apigo-wan.zh-CN.md)。

视频链接也能接入 [Kling Omni](apigo-kling.zh-CN.md) 的 `reference_video_url` 或 `base_video_url`。Seedance 和 Kling 图生视频的帧输入需要 `IMAGE`，无法直接连接 `STRING`。请先下载图片，再用 Load Image 加载。

素材节点在工作流中只保存环境和素材 ID。若其中一项已连接上游节点，执行时会使用连线传入的值。先断开输入连线，才能用按钮浏览或签发链接。

每次执行都会重新签发链接，下游节点也会重新运行。重复排队可能再次提交计费任务，即使两次返回了同一个 URL。要恢复已知的 Wan 任务，断开素材连线，填写原 `resume_task_id`。提交结果未知时先核对任务记录，避免直接重试。

ComfyUI 在下游节点报错时可能把输入链接写入任务历史。分享日志或错误截图前，请删除完整链接及其中的 `token`。

## 直接调用 Workspace OpenAPI

已知素材 ID 时可以跳过 ComfyUI。以下示例使用 PRE，从环境变量读取 Workspace OpenAPI Key 和素材 ID。响应中的 `data.url` 可直接用 GET 读取，下载请求无需再附带 Key。

```bash
curl -fsS -X POST "https://openapi-pre.apigo.ai/v1/assets/${ASSET_ID}/download-link" \
  -H "Authorization: Bearer ${WORKSPACE_OPENAPI_KEY}"
```
