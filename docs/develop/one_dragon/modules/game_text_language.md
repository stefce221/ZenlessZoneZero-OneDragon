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
- 只有标点的 OCR 噪声不参与匹配。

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
