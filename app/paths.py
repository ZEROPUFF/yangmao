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

# 管理台页面：web/ 目录用 npm run build 打包到这里（打包结果提交进仓库，服务器上不需要 Node）
ADMIN_DIST_DIR = os.path.join(PACKAGE_DIR, "static", "dist")
