# 贡献指南

[English](CONTRIBUTING.md) | [简体中文](CONTRIBUTING.zh-CN.md)

保持改动聚焦，保留无关工作，准确说明服务商特有行为和验证范围。不要将凭证写入代码、示例、工作流或提交。保留上游署名和 MIT 许可。

所有代码注释必须使用英文，包括配置、脚本、模板和文档代码示例中的注释。Git commit 信息全文必须使用英文，包括标题和正文；也要检查 merge 和 squash 信息。同步维护内容等价的英文和简体中文文档，公开页面须提供可见的语言互链。

新提交或推送前，在仓库根目录运行本地策略检查：

```bash
python3 scripts/check_policy.py --base 6f2aa13575e774eebaa3e7791fac47d9c3d62a12
```

该策略检查器使用标准库，检查 Python 语法与注释、文档配对和语言互链，以及提交信息字符。应选择能覆盖本次引入的全部提交的 base，并在推送前检查所有这些提交。发布前 CI 也须运行策略检查。自动字符检查不能证明自然语言确为英文或翻译语义等价，须人工审阅。针对变更功能运行相关行为检查，并说明尚未验证的服务商路径。

同时运行策略回归测试：

```bash
python3 -m unittest discover -s tests -p test_policy.py -v
```

八项 Seedance loopback 测试需要使用 ComfyUI 的 Python 环境，并将 ComfyUI 加入 `PYTHONPATH`（替换下面的路径）：

```bash
COMFYUI_ROOT=/absolute/path/to/ComfyUI
PYTHONPATH="$COMFYUI_ROOT${PYTHONPATH:+:$PYTHONPATH}" "$COMFYUI_ROOT/.venv/bin/python" -m unittest discover -s tests -p test_seedance_relay.py -v
```

这些测试在内存中生成微型视频，使用本机 API/媒体服务和虚构 Key，检查原生请求字段、凭据隔离、签名 URL 编码、失败终态及本机密钥解析，不发送付费请求，也不使用用户视频。CI 运行标准库策略测试；loopback 测试依赖 ComfyUI 运行环境，单独执行。
