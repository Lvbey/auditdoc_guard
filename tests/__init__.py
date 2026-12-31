"""AuditDoc Guard package.

测试环境隔离：把插件目录指向一个空目录，避免本机 ~/.auditdoc_guard/plugins/
下真实存在的插件污染全局目录（CATALOG_BY_ID / CHECK_ITEMS），导致与插件无关
的测试在装有插件的机器上失败。test_plugins.py 会按需临时覆盖为自己的目录。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import rules.plugins as _plugins

_EMPTY_PLUGINS_DIR = Path(tempfile.mkdtemp(prefix="adg_test_plugins_"))
_plugins.get_plugins_dir = lambda: _EMPTY_PLUGINS_DIR
