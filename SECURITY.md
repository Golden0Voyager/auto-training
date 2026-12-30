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

- Garmin token 在服务端加密存储（`crypto` 模块，密钥来自环境变量），数据库与代码库中均无明文。
- 模型 API key（如 `VISION_API_KEY`）只存于服务端环境变量 / 部署配置，不进入前端代码与仓库。
