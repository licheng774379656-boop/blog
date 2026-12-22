# 成意满满

个人分享网站。访客可以浏览封面卡片、按分类筛选、搜索、阅读和分享文章。站长可以通过 Markdown 创建和预览草稿、编辑发布时间、发布、撤回或删除文章、上传并复用图片，以及编辑分类、首页和关于页。默认使用浅色主题，可在右上角切换，选择保存在当前浏览器。

站点采用 Flask、SQLite 和本地持久卷。前台与后台共用一个应用服务，Compose 通过 Caddy 提供访问入口。

[访问线上站点](https://www.cymm.space/)

## 本地预览

在项目目录执行以下命令。首次启动默认使用空内容库。如需查看示例，可在初始化前设置 `BLOG_SEED_DEMO=1`。

```sh
docker compose up -d --build --wait
docker compose exec app flask --app website set-admin
```

打开 [首页](http://127.0.0.1:8080/) 或 [创作后台](http://127.0.0.1:8080/admin/)。后台密码由第二条命令交互设置。

使用 Python 3.13 本地修改代码时，也可以直接启动应用。

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/flask --app website set-admin
.venv/bin/flask --app website run --debug --port 8787
```

直接启动时，数据默认保存在 `instance/`，可通过 `BLOG_DATA_DIR` 指定其他目录。

## EC2 部署配置

主机安装 Docker Engine 和 Compose 插件后，在部署目录使用 `.env.example` 创建 `.env`。下面是已有域名的配置示例，把 `blog.example.com` 改成实际域名。

```dotenv
BLOG_SITE_ADDRESS=blog.example.com
BLOG_TRUSTED_HOSTS=blog.example.com
BLOG_BIND=0.0.0.0
BLOG_HTTP_PORT=80
BLOG_HTTPS_PORT=443
BLOG_SECURE_COOKIES=1
BLOG_SEED_DEMO=0
```

将域名解析到 EC2 的公网地址，开放 80 和 443 的入站流量，然后运行 `docker compose up -d --build --wait`。Caddy 在域名可达后处理 HTTPS。运行 `docker compose exec app flask --app website set-admin` 设置站长密码，再检查首页、后台和 `/health`。[EC2 安全组文档](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/security-group-rules-reference.html#sg-rules-web-server)，[Caddy HTTPS 文档](https://caddyserver.com/docs/automatic-https)

`BLOG_SEED_DEMO` 只在首次初始化数据库时生效。用公网 IP 直接提供 HTTPS 时，将 `BLOG_SITE_ADDRESS` 和 `BLOG_TRUSTED_HOSTS` 改为实际 IP，并在启动前将 `ops/Caddyfile.ip` 复制为 `ops/Caddyfile`，让 Caddy 签发并续期短有效期的 IP 证书。[Let's Encrypt IP 证书说明](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability/)

## 备份与恢复

备份包含数据库、站点配置和上传的图片。备份文件也包含站长密码的哈希，因此应放在私有存储中。

```sh
mkdir -p backups
docker compose exec app flask --app website backup /backups/site.zip
docker compose cp app:/backups/site.zip ./backups/site.zip
```

恢复到新的目录并验证后，即可用恢复数据替换停机后保留好的数据目录。切换 Compose 数据卷时，保证恢复目录及文件归容器的 UID/GID `10001:10001` 所有。

```sh
.venv/bin/python -m website.maintenance backups/site.zip ./restored
BLOG_DATA_DIR=./restored .venv/bin/flask --app website run --port 8788
```

备份恢复后，先前的登录会话会失效。站长可用备份时的密码重新登录。

## 封面与图标素材

首页横幅和六张示例文章封面由内置 ImageGen 生成，网页使用的 WebP 文件位于 [website/static/images](website/static/images)。示例文章可在后台编辑或撤回，正式部署可跳过示例。

彩色卡通行星图标由内置 ImageGen 生成。网页使用 [行星标志](website/static/images/planet-logo.webp)，浏览器标签页使用 [标签页图标](website/static/planet-icon.png)。

<details>
<summary>图像生成提示词</summary>

**网站图标**

> Use case: logo-brand. Design a single colorful, simple cartoon icon for a Chinese personal tech blog named 成意满满, with no text at all. The brand mark is a smiling little purple planet wrapped in one bold golden-yellow orbit ring tilted about 28 degrees from lower left to upper right. Planet is one rounded solid bright lavender-violet disc with 2 subtly shaded flat color regions, two small oval deep indigo eyes and a small friendly U smile, face fully readable at 24px. Ring is a single clean yellow-orange shape interleaved around the planet like Saturn, in front only below the face. Add at most one small bright cyan four-point star close to upper right, distinct even as a favicon, and skip it if it makes the shape busy. Modern polished flat kawaii cartoon sticker / app logo, rounded curve edges, tight silhouette, no shading except one broad lavender highlight and subtle two-tone ring, all elements thick and bold. Distinct colored silhouettes visible on both white and very dark indigo, so minimal deep purple contour may be used on the planet only if needed. No white external sticker stroke, no tile, no container rectangle, no decorative background, no typography, no signature, no drop shadow, no gradients, no excessive measurements, no mockup. Center it visually with transparent padding; isolated on genuine transparent alpha. This will replace both a header logo and a tiny favicon.

**横幅**

> Use case: stylized-concept. Website hero background, panoramic 3:1 composition, premium editorial photography of a dark graphite-and-indigo futuristic personal workstation, cinematic low key. At the right third a retro-futurist CRT monitor displays a vivid electric lavender wireframe orbital sphere and small illegible dense grid; nearby keyboard, cable details, fuchsia and cyan reflected glows. Deep midnight navy, a little ultraviolet, restrained cyan and purple highlights. Left 52 percent near-black blue negative space with subtle grid texture, designed for overlaying white headline in HTML. Framing is tight interior and straight, evidence of a working engineer's space, atmospheric film grain, polished realistic retro cyberpunk. No people, no readable text, no lettering, no numbers, no logos. No outer frame.

**文章封面**

> Use case: stylized-concept. Six independent editorial blog cover images on one perfect CONTACT SHEET exactly three columns and two rows, rectangular poster landscape 3:2, each tile landscape 3:2, edge-to-edge grid, seamless grid edges with zero gutters, zero margins, no logos or text anywhere. Meant to be precisely cropped into six separate 3:2 thumbnails. All premium dark technology editorial still life, striking focal points. Top left: dark floating mechanical keyboard with purple and blue edge lighting, diagonal, graphite backdrop. Top middle: violet blue luminous crescent moon with copper topography orbiting over tight indigo rings, dark astronomy. Top right: cold aqua and mint cloud sculpture over floating matte-black circuit scaffolding with teal industrial lighting. Bottom left: blue-violet glowing torus of thin light filaments suspended in black digital space. Bottom middle: dark retro computer terminal in dappled forest light, dim moss green display, coarse grain. Bottom right: compact black-and-orange film camera afloat over a saturated rust-and-navy neon urban reflection. Every tile separately composed with focal point in center and small dark border inside its own scene. Exceptional tasteful modern tech magazine direction, crisp imagery. Do not add letters, watermark, margins or dividers.

</details>

## 许可证

项目采用 [MIT 许可证](LICENSE)。
