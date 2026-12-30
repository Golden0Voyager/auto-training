# 安全策略

## 支持范围

- 只对最新 `main` 分支上的代码提供安全支持；旧版本不单独维护。
- 覆盖 `product/`（盒练 BoxGrid 服务端与 Web 端）、`mp/`（微信小程序）与根目录原型页面。

## 如何报告漏洞

**请勿开公开 issue 描述漏洞细节。** 请通过 GitHub 私密漏洞报告（Private Vulnerability
Reporting / Security Advisories）提交：

<https://github.com/Golden0Voyager/auto-training/security/advisories/new>

请在报告里包含：受影响组件与版本、复现步骤、影响评估。收到后会在合理时间内回复并处理。

## 安全红线：绝不要提交以下内容

- 真实的 `garmin_tokens.json`（任何目录下）
- Garmin 账号、密码或任何第三方凭据
- `.env` 文件及其中的 `BOXGRID_SECRET_KEY`、`VISION_API_KEY` 等密钥
- 个人数据库（`*.sqlite` / `*.db`）或个人健康数据导出

仓库内置的种子数据均为虚构演示数据；个人数据请放在本地被 git 忽略的
`assets/seed.local.js`，不要写入被跟踪的文件。

如发现上述敏感信息已误提交：**立即在对应平台轮换相关凭据**（改密码、撤销并重新签发
token / API key），然后联系维护者清理历史。

## 凭据的存放方式（现状）

- Garmin token 在服务端数据库中使用 Python `cryptography` 的 `Fernet` 对称加密存储（密钥由 `BOXGRID_SECRET_KEY` 经 SHA-256 派生），数据库字段不存明文 token。
- **默认密钥限制**：未设置 `BOXGRID_SECRET_KEY` 时，`product/server/boxgrid/security.py` 会使用代码中公开的固定开发默认值（`dev-only-change-me`）。这只能用于本地演示/测试，一旦数据库泄露不能保护 token。凡存放真实 Garmin token 的环境都必须配置随机密钥（用 `openssl rand -base64 32` 生成并写入 `product/.env`（Docker Compose 自动加载此文件；本地在 `product/server` 下用 `uv run` 启动时必须加 `--env-file ../.env`，因为 `uv run` 默认不读取 `.env`））；更换密钥后原有密文无法解密，需重新连接 Garmin。
- **明文 token 文件的生命周期与位置**：
  - 网页同步（`garmin_source.py` 的 `load_garmin_client_from_token`）会把解密的 token JSON 短暂写入系统临时目录下的 `garmin_tokens.json`（`tempfile.TemporaryDirectory()`，通常位于 `/tmp` 或 `$TMPDIR`，目录权限 `0700`），供 Garmin 客户端登录并读取刷新后的 token；`with` 代码块退出时临时目录和明文文件会被自动删除。
  - 本地登录 / CLI 同步方式（`garmin-mcp-lite-login` 与 `load_garmin_client`）会在 token 目录（常见为 `~/.garmin-mcp-lite/`）持久保存明文 `garmin_tokens.json`。该文件已被 `.gitignore` 的 `**/garmin_tokens.json` 忽略；请确保其目录权限为 `0700`、文件权限为 `0600`，绝不要提交或粘贴到公开 issue。
- 模型 API key（如 `VISION_API_KEY`）只存于服务端环境变量 / 部署配置，不进入前端代码与仓库。
