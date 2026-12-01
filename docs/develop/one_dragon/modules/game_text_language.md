# 游戏文本语言（支持英文客户端）

## 概念

- **游戏文本**：代码拿来和 OCR 结果比较的中文字符串。例如画面配置里区域的 `text`、咖啡名、快捷手册副本名。
- 所有比较前都经过 `gt(中文, 'game')` 翻译成当前游戏语言，翻译表在 `assets/text/game/<lang>.po`，编译后为 `assets/text/output/<lang>/LC_MESSAGES/game.mo`。

## 游戏语言与界面语言分开

- 界面语言：`config/custom.yml` 的 `ui_language`，影响 `gt(..., 'ui')`。
- 游戏语言：每个账号实例的 `game_account.yml` 中的 `game_language`（`cn` / `en`），影响 `gt(..., 'game')`。
  - 设置入口：设置 → 账户设置 → 游戏语言。
  - 加载时机：`OneDragonContext.reload_instance_config()`（初始化、切换实例都会调用），以及修改设置时立即生效。
  - 对应关系：`cn` → `zh`，`en` → `en`。

## 英文的匹配规则

只在游戏语言不是中文时生效，中文时逻辑与之前完全一致（`str_utils`）。

- 比较前统一小写，去掉空白和标点：兼容全大写按钮、OCR 丢失空格。
- `find_by_lcs` 对英文目标不用最长公共子序列（长句容易凑出字母造成误匹配），改为只和 OCR 结果中连续的完整单词比较：
  - 4 个字母以内必须完全一致（避免 Next / Text）。
  - 更长的按 `1 - max(percent, 0.7)` 的比例允许错字。
  - 不会匹配到单词内部（避免 Start / Restart）。
- 直接用 `difflib.get_close_matches` 的地方改用 `str_utils.get_close_matches`。
- difflib 相似度阈值不低于 0.75（中文默认 0.6）：英文单词之间容易凑出相同字母，0.6 会把 Trial 认成 Thracian。
- 只有标点的 OCR 噪声不参与匹配。
- 以中文为主的文本（中文字符不少于英文字母和数字，例如缺少翻译时回退的中文）原样比较，不会和英文匹配上；英文文本里夹着的个别中文字符（图标被 OCR 认成汉字，例如 `Armorer Synergy Test 公`）会被去掉再比较。
- 一个译文里可以用 `|` 写多个候选，例如星期 `Mon.|Tue.|...`，命中任意一个即可。

## 英文换行

英文名称比中文长，在固定宽度的卡片里会折成两行（例如地图区域卡片的 `Booastrum` / `District`、咖啡菜单的 `Tin Master` / `Special`），OCR 会拆成两个结果。
`ocr_utils.merge_wrapped_lines` 把上下紧挨、水平有重叠的文字框合并成一个；左右相邻的文本不会合并。游戏语言非中文时使用：画面区域文字匹配（`screen_utils`，单行匹配不上时再用合并结果）、地图选区域与地图画面判断、咖啡选择、实战模拟室选副本。
快捷手册选分类时，中文按 40 像素合并多行会把英文里相邻的两个分类粘在一起，所以英文改为：每一行单独作为候选，再把每一行和正下方紧挨的一行拼起来作为候选（`CompendiumChooseCategory`）。

## 缺少翻译

游戏语言非中文时，找不到翻译的游戏文本会回退到中文，并在日志中输出一次 `[游戏文本缺少翻译]`。运行一遍流程后搜索日志即可知道还缺哪些。

## 补充翻译的工具

```shell
# 1. 收集所有游戏文本到 en.po（保留已有译文）
.venv/Scripts/python.exe src/one_dragon/devtools/extract_game_text.py --lang en
# 2. 从英文截图识别文字生成草稿；截图文件名为 <screen_id>.png 或 <screen_id>__<备注>.png
.venv/Scripts/python.exe src/one_dragon/devtools/harvest_game_text.py --dir <截图文件夹> [--write]
# 3. 人工检查 en.po 后编译
.venv/Scripts/python.exe src/one_dragon/devtools/compile_po.py
```

`harvest_game_text.py` 会标出 `[超出区域框]`：区域框按中文宽度画，英文更长时超出部分不会被识别，这类区域需要单独处理。

运行上述脚本需设置 `PYTHONPATH=src`，并安装开发依赖 `polib`。

## 界面显示游戏名称

界面语言不是中文时，界面文本（`gt(..., 'ui')`）找不到翻译，会改用同语言的游戏文本翻译。
界面上直接显示的游戏数据名称（代理人、副本、咖啡等）因此不用在 `ui` 翻译里再写一遍，例如预备编队的代理人下拉框。
带 `|` 的游戏译文是 OCR 用的多个候选，不会拿来显示。游戏译文不适合界面时（例如 `区域` 在游戏里译成 City），在 `assets/text/ui/en.po` 里单独写界面译文即可，界面译文优先。
