# Outlook Mail Bridge

[![build](https://github.com/nana-smy/outlook-mail-bridge/actions/workflows/build.yml/badge.svg)](https://github.com/nana-smy/outlook-mail-bridge/actions/workflows/build.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

让还在用 **基础身份验证** 的老邮件客户端（Windows 邮件、Foxmail、老版 Outlook 等）重新连上 **Outlook.com / Microsoft 365** 邮箱。

## 这是什么

微软在两件事上关掉了旧门：

- **2024-09-16** 起，Outlook.com 停用基础认证（用户名 + 密码）
- **2024-12-31** 起，Windows「邮件」应用停止支持，只接受现代认证（OAuth2）

结果是大量老客户端表现为：收件箱空白、同步一直转圈、提示「需要更新密码」，但新密码怎么填都没用——因为它根本不会 OAuth。

这个工具在本机做三件事：

1. **OAuth2 代理**：客户端用固定假密码连本地端口，程序拿着 OAuth2 令牌去连微软服务器，客户端全程无感。
2. **问候语泵**：Windows 邮件这类客户端不等服务器问候语就抢发命令，代理会直接掐断；泵先接住问候语再放行，兼容「抢跑」和「守规矩」两种客户端。
3. **证书与配置托管**：自动生成本地自签证书、导入当前用户受信任根、生成代理配置、管理后台进程和开机自启。

令牌只存在本机并加密落盘，不经过任何第三方服务器。

## 快速开始

### 方式一：安装包（推荐）

1. 从 [Releases](https://github.com/nana-smy/outlook-mail-bridge/releases) 下载 `OutlookMailBridge-Setup-x.y.z.exe` 并安装
2. 打开程序，点「添加账户」，填 Outlook 邮箱
3. 点「授权」，浏览器会弹出 Microsoft 登录页，登录并同意
4. 回到程序，看到「已授权」后点「启动服务」
5. 在邮件客户端里按下面参数添加账户

### 方式二：便携版

下载 `OutlookMailBridge-Portable-x.y.z.zip`，解压到任意目录，双击 `OutlookMailBridge.exe`。
在程序目录放一个空文件 `portable.marker`，数据（设置、令牌、证书）会写进 `data/` 子目录，整个文件夹可随身带走。

### 方式三：源码运行

```bash
git clone https://github.com/nana-smy/outlook-mail-bridge.git
cd outlook-mail-bridge
pip install -r requirements.txt
python -m outlookbridge
```

需要 Python 3.10+ 和 WebView2 运行时（Windows 10/11 通常已自带）。

## 客户端配置参数

| 项目 | 值 |
| --- | --- |
| 服务器 | `127.0.0.1` |
| IMAP 端口 | `1143` |
| SMTP 端口 | `1587` |
| 用户名 | 完整邮箱地址 |
| 密码 | `proxy` |
| 加密方式 | **不要勾选 SSL / TLS** |

> 端口可以在程序里改。密码必须是 `proxy`——代理用客户端密码作为令牌解密密钥，填别的会解密失败。

## 它是怎么工作的

```
邮件客户端 --明文/TLS--> 问候语泵(1143/1587) --明文/TLS--> emailproxy(1144/1145/1588/1589) --OAuth2--> outlook.office365.com
```

- 客户端只认「本地服务器 + 密码」，不知道背后是 OAuth2。
- 代理程序（[email-oauth2-proxy](https://github.com/simonrob/email-oauth2-proxy)）负责令牌的获取、刷新和缓存。
- 泵负责协议时序兼容，并同时接受 TLS 与明文两种连接方式，所以客户端勾不勾 SSL 都能连。
- 令牌缓存用客户端密码（`proxy`）派生的密钥加密，PBKDF2 迭代 120 万次。

## 关于 client_id

程序默认使用 **Thunderbird 的公开 client_id**，好处是开箱即用、不需要你去 Azure 注册应用。
如果你希望完全使用自己的应用身份，可以：

1. 在 [Azure 门户](https://portal.azure.com) 注册应用（支持个人账户）
2. 添加重定向 URI：`http://localhost:8080`
3. 添加委托权限：`IMAP.AccessAsUser.All`、`SMTP.Send`
4. 在程序「添加账户」时把 client_id 填进去

两种方式功能完全相同，按你的合规要求选择。

## 常见问题

**Q：客户端提示「服务器不支持 SSL」或连接被重置？**
去掉 SSL 勾选。本程序在本地端口侧同时支持明文与隐式 TLS，但多数老客户端按配置走明文更稳。

**Q：为什么每次都要重新授权？**
不需要。微软的 refresh token 约 90 天不活动才失效，日常使用会自动续期。长期不用后再打开，重新点一次「授权」即可。

**Q：收件箱同步很慢或只同步了一部分？**
这是客户端的同步窗口策略（Windows 邮件默认只同步最近一段时间）。程序侧不做额外限制，200+ 封全量同步实测正常。

**Q：能在多台电脑上用吗？**
可以。每台机器独立授权一次，令牌不跨机共享。

**Q：会不会把我的邮件内容传出去？**
不会。程序只做协议转换，流量直连微软服务器，不经过任何第三方。

## 卸载

### 安装包安装的

「设置 → 应用 → 已安装的应用」里找 **Outlook Mail Bridge**，点卸载即可。

### 便携版 / 解压覆盖部署的

仓库根目录带一个 `uninstall.ps1`，在 PowerShell 里执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```

它会依次：停掉后台服务 → 删开机自启和快捷方式 → 删程序目录 → 删数据目录 → 清掉受信任根里的自签证书（`CN=127.0.0.1, O=Local OAuth2 Mail Proxy`）。

两个可选开关：

- `-KeepCredentials`：保留 `emailproxy.cache`，重装后不用重新授权
- `-PurgeSystemCertificates`：连 `LocalMachine\Root` 里那张一起清，需要管理员权限

脚本放在程序目录里直接运行也没问题，它会把自己复制到临时目录再执行，避免「删除自己正在占用的目录」。

### 手动清理

1. 在邮件客户端里删掉指向 `127.0.0.1:1143` 的账户，否则它会一直重连
2. 退出 `OutlookMailBridge.exe`，删掉 `%LOCALAPPDATA%\Programs\Outlook Mail Bridge`
3. 删掉 `%APPDATA%\OutlookMailBridge`（设置、令牌缓存、私钥、日志都在这里）
4. `certmgr.msc` → 受信任的根证书颁发机构 → 删掉 `CN=127.0.0.1, O=Local OAuth2 Mail Proxy`

> 曾经用管理员权限导入过系统级证书的话，`LocalMachine\Root` 里还有一张，需要再删一次。

## 安全说明

- 令牌缓存（`emailproxy.cache`）用客户端密码（默认 `proxy`）加密，请不要把这个文件分享给别人。
- 自签证书仅用于本机 `127.0.0.1`，安装到**当前用户**的受信任根存储，不修改系统级证书。
- 程序只监听 `127.0.0.1`，不对局域网暴露。

## 开发

```bash
pip install -r requirements.txt
python assets/make_icon.py             # 生成图标（二进制不入库）
python -m outlookbridge                # 源码模式启动 GUI
python -m outlookbridge --hidden       # 无窗口启动后台服务（开机自启用）
python -m pytest tests -q              # 单元测试
pyinstaller --noconfirm build.spec     # 打包到 dist/OutlookMailBridge
```

目录结构：

```
outlookbridge/
  api.py        前端调用的接口层
  app.py        WebView 窗口
  autostart.py  开机自启（HKCU Run，失败时回退启动文件夹快捷方式）
  shortcut.py   用 ctypes 生成 .lnk（无需 pywin32）
  bootstrap.py  无窗口启动
  certs.py      自签证书生成与信任安装
  paths.py      路径与常量
  pump.py       问候语泵
  service.py    进程监管 + OAuth 授权流程
  settings.py   设置模型与代理配置生成
web/            界面（HTML/CSS/JS，无构建步骤）
installer/      Inno Setup 脚本
tests/          单元测试
```

## 第三方组件

`emailproxy.py` 来自 [email-oauth2-proxy](https://github.com/simonrob/email-oauth2-proxy)（作者 Simon Robinson，Apache License 2.0），以未修改的单文件形式随仓库分发，因为它没有发布到 PyPI。升级时替换该文件后重跑构建与 `--selftest`。

## 许可证

MIT，见 [LICENSE](LICENSE)。

## 免责声明

本项目与 Microsoft Corporation 无关联。使用前请确认符合你所在组织的邮件访问策略。作者不对因使用本工具导致的账号、数据或合规问题负责。
