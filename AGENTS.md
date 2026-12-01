# 本仓库 Agent 工作规则

> 跨项目通用规则、新机器 bootstrap 清单与历史失效记录见 private 仓库 `pengcheng-tech/agent-playbook`；本仓库的更新工作流见 `docs/update-workflow.md`。

这是 Peng Cheng 的学术个人主页，Jekyll + AcademicPages，
部署在 GitHub Pages（pengcheng-tech.github.io）。

## 可以修改
- _data/*.yml, _data/cv.json
- _publications/*.md, publications.bib
- _pages/*.md 中的内容区块
- scripts/*

## 禁止修改（除非我明确点名）
- _config.yml, Gemfile, Gemfile.lock
- _sass/, assets/, _layouts/, _includes/
- images/, files/ 下的既有文件

## 每次改动必须走的流程
1. 每轮先 `git fetch --prune`，以 fetch 后的 `origin/master` 判断基线；不要用缓存的远端引用或上一轮印象判断 PR 是否已合并。从 master 切出分支：agent/<任务简称>
2. 改完运行 `bundle exec jekyll build`，构建失败就停下报告，
   不要自作主张去改配置或依赖来"修好"它
3. `git commit` 提交后**停手**：不 push、不建 PR，把分支名和推送 / 建 PR 命令交给我
   执行（`git push -u origin <分支>` → `gh pr create`）；绝不直接 push 到 master
4. PR 描述里列出：改了哪些文件、新增/修改了哪些条目

**禁止项**：`git commit --no-verify` —— 该参数会跳过 pre-commit 钩子
（拒绝在 master 上直接提交的防线，见 docs/update-workflow.md §四）。
提交失败时排查并修复原因后重试，**不得**用 --no-verify 绕过钩子。

## 内容风格
- 新闻日期格式：**Month YYYY**，倒序，最新在最上
- 我的名字在作者列表中加粗，通讯作者在名字后加 *
- 学生成果保留 "Congratulations to X on ..." 句式
- 不要改写我的 bio 和 Research Interests 段落，除非我要求

## 不确定时
宁可停下来问我，也不要猜。涉及职位、单位、头衔的表述一律先问。