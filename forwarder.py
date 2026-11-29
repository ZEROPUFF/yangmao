#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""线报小助手 · 转发程序启动入口（双击 start.bat 或运行 python forwarder.py）。

代码都在 app/ 目录里，结构说明见 README.md。
管理台：启动后在本机浏览器打开 http://127.0.0.1:18080/
"""

import sys


def main():
    try:
        from app.main import run
    except ImportError as e:
        print(f"缺少依赖库（{e.name}）：先双击 install_deps.bat 安装依赖，再启动。")
        try:
            input("按回车退出")
        except EOFError:
            pass
        sys.exit(1)
    run()


if __name__ == "__main__":
    main()
