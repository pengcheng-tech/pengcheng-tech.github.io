# pengcheng-tech.github.io

Peng Cheng 的学术主页源码：Jekyll + [AcademicPages](https://academicpages.github.io/) 主题，
部署在 GitHub Pages —— https://pengcheng-tech.github.io/

## 内容在哪里

- `_data/*.yml` —— 内容真相源：`news.yml`（首页动态）、`awards.yml`、`service.yml`、`patents.yml`
- `_data/cv.json` —— CV 页面与 CV PDF 的数据源
- `_pages/*.md` —— 页面模板（about / activities / awards / people / cv …）
- `publications.bib` —— 论文真相源；`_publications/` 由 `scripts/bib2md.py` 生成，勿手改
- `scripts/` —— 生成管线：`bib2md.py`、`cv2tex.py`、`check_consistency.py`、`export_obsidian.py` 等
- `files/` —— 对外分发的文件（CV PDF、证书）；`images/` —— 图片资源

## 本地运行

需要 rbenv + Ruby 3.3.5：

```bash
bundle install
bundle exec jekyll serve   # http://127.0.0.1:4000
```

## 更新内容

流程以 [docs/update-workflow.md](docs/update-workflow.md) 为唯一权威，摘要：
结构化输入 → 切 `agent/<任务名>` 分支 → 改数据文件 → `bundle exec jekyll build` →
`python3 scripts/check_consistency.py` → commit（agent 到此停手，由我 push 并建 PR）。

## 给 agent 会话

工作规则见 [AGENTS.md](AGENTS.md)：可改 / 禁改的文件清单、分支与提交约定、内容风格、安全约束。

## 主题出处

基于 [AcademicPages](https://github.com/academicpages/academicpages.github.io)（fork 自
[Minimal Mistakes](https://mmistakes.github.io/minimal-mistakes/)，© 2016 Michael Rose，
MIT License，见 `LICENSE.md`）。
