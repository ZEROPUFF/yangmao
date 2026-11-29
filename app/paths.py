"""所有文件路径集中在这里。

数据目录默认是项目根目录（forwarder.py 所在目录），
设置环境变量 FORWARDER_HOME 可以换到别处（本地测试时用，避免碰到正式配置）。
"""

import os

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("FORWARDER_HOME") or os.path.dirname(PACKAGE_DIR)

CONFIG_PATH = os.path.join(ROOT, "config.json")
LOG_PATH = os.path.join(ROOT, "forwarder.log")
DB_PATH = os.path.join(ROOT, "data.db")
LEGACY_SEEN_PATH = os.path.join(ROOT, "seen.json")  # v2 的去重文件，只在首次启动时迁移

ADMIN_HTML_PATH = os.path.join(PACKAGE_DIR, "static", "admin.html")
