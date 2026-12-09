# AI 每日资讯

每天一份 AI 简报，精选模型、产品、行业动态与研究进展。

网站地址：<https://yongman.github.io/ai-news/>

RSS 订阅：<https://yongman.github.io/ai-news/index.xml>

## 内容发布

每日自动任务继续向 `main` 提交原有格式的 `news/YYYY-MM-DD.md`，无需手动添加
Hugo Front Matter。**网站唯一内容源是 `news/*.md`**，由 Hugo 原生渲染 Markdown；
历史 `html/` 文件保持原样，修改它们不会触发网站部署。

## 本地预览

安装 Python 3.9+ 与 Hugo Extended。最低验证版本为 Hugo **0.101.0**；
CI 固定使用 **0.147.9 Extended**，无需 npm、Python 第三方包或外部主题。

```bash
python3 scripts/sync_news_to_hugo.py
hugo server --baseURL http://localhost:1313/ai-news/ --appendPort=false
```

访问 <http://localhost:1313/ai-news/>。修改 `news/` 后重新运行同步脚本，
Hugo 会监听生成内容的变化。

构建及验证：

```bash
python3 -m unittest discover -s scripts/tests -v
python3 scripts/sync_news_to_hugo.py
hugo --minify
python3 scripts/check_site.py
```

`check_site.py` 检查全部 Markdown 对应的详情页、首页和归档日期倒序、
单一 H1、正文标题/链接/列表/引用块/免责声明、上一篇/下一篇、站内链接及两个 RSS Feed。
覆盖部署域名或子路径后，可再次执行同一检查：

```bash
hugo --minify --baseURL https://example.com/path/
python3 scripts/check_site.py
```

## 目录结构

```text
news/                         每日 Markdown（网站唯一内容源）
html/                         历史独立 HTML，保留不动
scripts/sync_news_to_hugo.py   Python 标准库同步脚本
scripts/check_site.py          构建结果自检
scripts/tests/                 同步与边界情况单元测试
config.toml                    Hugo 配置
layouts/                       自定义首页、归档、详情与共享模板
static/                        全站统一 CSS 与图标
.github/workflows/             PR 构建与 GitHub Pages 自动部署
content/posts/                 构建时生成的 Markdown，已忽略
public/                       Hugo 输出，已忽略
```

同步脚本在验证全部输入后清理并重建 `content/posts/`，删除源文件后不会残留旧文章。
**不要在这个生成目录存放手写内容，也不要将生成文件提交到 Git。**
`public/`、`resources/` 与 `.hugo_build.lock` 同样已忽略。

同步规则：

- 标题使用首个实际的 `# H1`（跳过代码块），否则回退文件名。
  输出带 YAML Front Matter 的 `.md` 文件，仅移除该 H1，保留剩余正文 Markdown。
  标题、摘要的引号和特殊字符经过转义，日期和 slug 自动生成。
- 摘要优先使用 `## 今日要点` 首段，否则使用首段非引用正文；跳过标题、列表和代码块，
  去除链接、加粗等 Markdown 标记，最多 180 字符。
- 日期优先读取文件名中的有效 `YYYY-MM-DD`，时间为北京时间 **06:00**；
  其他文件名或无效日期使用文件 mtime（UTC+8），不可读时回退到 1970-01-01 06:00。
  日常发布应使用日期文件名，避免 checkout 的 mtime 影响日期。
- 其他文件名会转为安全 slug；保留 Unicode 字符，规避 Hugo 的 `index` 特殊文件名。
  slug 冲突、空文件、仅有标题或无输入文件时构建失败，之前的生成内容保留。
- 所有正文由 Hugo 原生 Markdown 渲染及全站统一 CSS 排版，兼容旧版分节/三级标题
  和新版今日要点/加粗标签/嵌套列表/免责声明。HTML 目录不参与构建。

## GitHub Pages 自动部署

首次上线需由仓库管理员在 **Settings → Pages → Build and deployment → Source**
选择 **GitHub Actions**。本工作流不会自行启用 Pages；开启和合并由部署负责人处理。

工作流 `.github/workflows/deploy-pages.yml`：

1. `main` 的 push 在 `news/**`、`layouts/**`、`static/**`、`assets/**`、
   `scripts/**`、Hugo 配置或工作流自身改变时触发；也支持 `workflow_dispatch`。
2. 指向 `main` 的 PR 只执行测试、同步、Hugo 构建及产物自检，
   不查询 Pages 配置、不上传 Pages 产物、不部署。Pages 尚未启用也能验证 PR。
3. 仅 `main` 上的 push/手动运行使用官方 `configure-pages@v5` 提供的 `base_url`；
   PR 或其他分支的手动构建使用 `config.toml` 中的默认地址。
4. 固定版本的 Hugo Extended 下载后校验官方 SHA-256，构建成功后通过
   `upload-pages-artifact@v3` 和 `deploy-pages@v4` 发布 `public/`。
5. 构建作业仅有内容和 Pages 读取权限；部署作业具有 `pages: write`、
   `id-token: write` 权限。`pages` 并发组串行执行，避免部署互相覆盖。

所有站点导航基于 Hugo 的 `relURL` / `RelPermalink`，支持 `/ai-news/` 子路径。
每日自动任务无需调整：提交新 Markdown 后即可自动更新首页、详情、归档和 RSS。
