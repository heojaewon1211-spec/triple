"""Triple, its package and the Claude app plugin carry one version: the pane compares them for the user."""
import json
import re
from pathlib import Path

import triple

ROOT = Path(__file__).resolve().parent.parent


def test_every_place_names_the_same_version():
    plugin = json.loads((ROOT / "plugins/triple/.claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]
    pane = re.search(r"const VERSION = '([^']+)'", (ROOT / "plugins/triple/hooks/register.tsx").read_text(encoding="utf-8"))
    package = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    log = re.search(r"^## (\S+)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    assert {plugin, pane.group(1), package.group(1), log.group(1)} == {triple.__version__}
