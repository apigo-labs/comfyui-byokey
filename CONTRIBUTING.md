# Contributing

[English](CONTRIBUTING.md) | [简体中文](CONTRIBUTING.zh-CN.md)

Keep changes focused, preserve unrelated work, and describe provider-specific behavior and verification accurately. Do not include credentials in code, examples, workflows, or commits. Retain upstream attribution and the MIT license.

All code comments, including comments in configuration, scripts, templates, and documentation code examples, must be English. The entire Git commit message, subject and body, must be English; inspect merge and squash messages as well. Maintain equivalent English and Simplified Chinese documentation together, with visible language links on published pages.

Before a new commit or push, run the local policy check from the repository root:

```bash
python3 scripts/check_policy.py --base 6f2aa13575e774eebaa3e7791fac47d9c3d62a12
```

The standard-library policy checker covers Python syntax and comments, documentation pairs and language links, and commit-message character checks. Use the appropriate base for the full set of commits introduced by your change and check all of them before pushing. CI must also run the policy checks before publication. Automated character checks cannot prove English prose or translation equivalence; review both manually. Run relevant behavioral checks for the changed functionality and report any unverified provider paths.

Run the policy regression tests as well:

```bash
python3 -m unittest discover -s tests -p test_policy.py -v
```

To run the eight Seedance loopback tests, use a ComfyUI Python environment with ComfyUI on `PYTHONPATH` (replace the path below):

```bash
COMFYUI_ROOT=/absolute/path/to/ComfyUI
PYTHONPATH="$COMFYUI_ROOT${PYTHONPATH:+:$PYTHONPATH}" "$COMFYUI_ROOT/.venv/bin/python" -m unittest discover -s tests -p test_seedance_relay.py -v
```

These tests create a tiny video in memory and use loopback API/media servers and dummy keys. They check native request fields, credential isolation, signed URL encoding, terminal failures, and local key resolution without a paid request or user media. CI runs the standard-library policy suite; the loopback suite requires the ComfyUI runtime and is run separately.
