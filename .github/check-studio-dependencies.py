"""Verify the documented build dependencies without the private Studio package."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy"))
from studio_package import locked_dependencies


def build_block(name):
    guide = (ROOT / "docs" / name).read_text(encoding="utf-8")
    block, = [code for code in re.findall(r"```sh\n(.*?)```", guide, re.S)
              if "./install.sh studio build " in code]
    return block


def main():
    english = build_block("studio-pro-package.md")
    if english != build_block("studio-pro-package.ru.md"):
        raise SystemExit("Studio build commands differ between the English and Russian guides.")
    source = json.loads((ROOT / "versions.json").read_bytes())["components"]["1sell-storefront"]
    # Execute the public preparation steps verbatim. Full Studio builds require
    # the separate private package, which is intentionally absent from CI.
    commands, _, _ = english.partition("./install.sh studio build ")
    with tempfile.TemporaryDirectory() as work:
        env = os.environ | {"TMPDIR": work, "npm_config_cache": str(Path(work) / "npm-cache"),
                            "STOREFRONT_SHA": source["commit"], "STOREFRONT_SHA256": source["sha256"]}
        result = subprocess.run(["sh", "-eu", "-c", commands + 'printf "%s\\n" "$DEPS"'],
                                cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True, check=True)
        dependencies = Path(result.stdout.splitlines()[-1])
        locked_dependencies(dependencies / "node_modules", dependencies)
        subprocess.run(["node", "-e",
                        "const result = require('esbuild').transformSync('const probe: number = 1', {loader: 'ts'}); "
                        "if (!result.code.includes('probe = 1')) process.exit(1);"],
                       cwd=dependencies, check=True)
    print("Studio dependency lock and native esbuild passed.")


if __name__ == "__main__":
    main()
