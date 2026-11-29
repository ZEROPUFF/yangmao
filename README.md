# 线报小助手 · 转发程序（天翼云 Windows 版）

一句话：这个小程序住在天翼云那台电脑上，负责两件事——

1. 连上 QQ 官方机器人「线报小助手」（AppID 1906574215），保持在线；
2. 本机开一个推送口（http://127.0.0.1:18080/push），线报酷的命中内容送进来，它就转发到你的 QQ 群里。

它不登录任何 QQ 号，只用官方机器人接口，AppSecret 只填在这台机器的 config.json 里，不经过聊天、不发给任何人。

## 部署（只做一次）

1. 把整个 `qq-forwarder` 文件夹放到天翼云那台电脑上（桌面就行）。
2. 如果这台电脑还没装 Python：去 https://www.python.org/downloads/ 装最新版，
   安装时务必勾上 **Add python.exe to PATH**。
   （已经在命令行敲 `python --version` 能出版本号的，跳过这步。）
3. 双击 **install_deps.bat**，等它装完 websockets。
4. 用记事本打开 **config.json**，把 `app_secret` 的空引号里填上密钥：
   QQ 开放平台（q.qq.com）→ 线报小助手 → 开发设置 → 点「查看 AppSecret」，
   复制那串字符粘进去，保存。**只填在这台机器上，不要发到聊天里。**
5. 双击 **start.bat**。看到日志出现「access_token 已刷新」「已上线: 线报小助手」
   就说明机器人活了。这个黑窗口**不要关**，关了程序就停。

## 让它记住你的群（只做一次）

1. 在 QQ 里把「线报小助手」拉进你的线报群（群设置 → 群机器人 → 添加机器人）；
2. 进群后在群里 **@线报小助手 随便发一句话**；
3. 程序会自动把这个群的 group_openid 写进 config.json（黑窗口里会打印「已捕获并保存」）。

## 测试推送

在天翼云那台电脑上打开 PowerShell，粘贴运行：

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:18080/push -Headers @{"X-Push-Key"="xbk-7f3d9"} -ContentType "application/json" -Body '{"text":"测试线报：转发程序已连通"}'
```

群里收到这条消息 = 全线打通。

## 之后的事

- 线报酷 → 这个推送口的对接（设备托管脚本那一段），等上面都跑通后 Muse 再陪你接。
- 如果发送返回错误（比如提示无权限/未上线之类），把 forwarder.log 发给 Muse 看。
- 开机自启、断线守护这些等先跑稳了再加，现在先手动双击 start.bat。
