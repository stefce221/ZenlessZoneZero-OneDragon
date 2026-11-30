"""
收集需要翻译的游戏文本（OCR 匹配目标），合并进 assets/text/game/<lang>.po

游戏文本 = 代码拿来和 OCR 结果比较的中文字符串。来源：
1. 画面配置 assets/game_data/screen_info/*.yml 中区域的 text
2. 游戏数据 咖啡 / 快捷手册 / 地图传送点 / 代理人名称
3. 代码中直接传给 OCR 匹配方法、或用 gt(..., 'game') 翻译的中文字面量

已有的翻译会保留，只追加新的条目（译文为空）。译文为空时运行中会回退到中文，
并在日志里输出「游戏文本缺少翻译」，方便补充。

用法：
    .venv/Scripts/python.exe src/one_dragon/devtools/extract_game_text.py --lang en
然后编译：
    .venv/Scripts/python.exe src/one_dragon/devtools/compile_po.py
"""
import argparse
import re
from collections import defaultdict
from pathlib import Path

import polib
import yaml

from one_dragon.utils import os_utils

_CHINESE_PATTERN = re.compile(r'[一-鿿]')

# 会把字符串参数当作 OCR 目标的方法 同一行里出现的中文字面量都收集
_OCR_CALL_PATTERN = re.compile(
    r'round_by_ocr\w*\(|find_by_ocr\(|match_word_list_by_priority\(|is_target_after_ocr_list\('
)
# gt('xxx', 'game') 形式
_GT_GAME_PATTERN = re.compile(r"""gt\(\s*(['"])([^'"]+?)\1\s*,\s*['"]game['"]\s*\)""")
# 普通字符串字面量
_STRING_LITERAL_PATTERN = re.compile(r"""(['"])([^'"\n]*?[一-鿿][^'"\n]*?)\1""")


def _has_chinese(text: str | None) -> bool:
    return text is not None and _CHINESE_PATTERN.search(text) is not None


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _collect_screen_info(root: Path, result: dict[str, set[str]]) -> None:
    """画面配置中区域的 text"""
    for yml_path in sorted((root / 'assets' / 'game_data' / 'screen_info').glob('*.yml')):
        if yml_path.name.startswith('_'):  # 合并生成的文件 跳过
            continue
        data = yaml.safe_load(yml_path.read_text(encoding='utf-8'))
        if isinstance(data, list):
            data = {'area_list': data}
        screen_id = data.get('screen_id', yml_path.stem) if isinstance(data, dict) else yml_path.stem
        for area in (data.get('area_list') or []) if isinstance(data, dict) else []:
            text = area.get('text')
            if _has_chinese(text):
                result[text].add(f'screen_info/{screen_id}: {area.get("area_name", "")}')


def _walk_values(node: object, keys: set[str], found: list[tuple[str, str]]) -> None:
    """递归找出 yml 中指定字段的值"""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in keys:
                if isinstance(v, str):
                    found.append((k, v))
                elif isinstance(v, list):
                    found.extend((k, i) for i in v if isinstance(i, str))
            _walk_values(v, keys, found)
    elif isinstance(node, list):
        for i in node:
            _walk_values(i, keys, found)


def _collect_game_data(root: Path, result: dict[str, set[str]]) -> None:
    """游戏数据中会被 OCR 匹配的名称"""
    game_data = root / 'assets' / 'game_data'
    sources: list[tuple[str, set[str]]] = [
        ('coffee_data.yml', {'coffee_name', 'tab_name', 'category_name', 'mission_type_name', 'mission_name'}),
        ('compendium_data.yml', {'tab_name', 'category_name', 'mission_type_name', 'mission_name', 'mission_name_display'}),
        ('map_area.yml', {'area_name', 'tp_list'}),
    ]
    for file_name, keys in sources:
        path = game_data / file_name
        if not path.exists():
            continue
        found: list[tuple[str, str]] = []
        _walk_values(yaml.safe_load(path.read_text(encoding='utf-8')), keys, found)
        for key, value in found:
            if _has_chinese(value):
                result[value].add(f'game_data/{file_name}: {key}')

    for path in sorted((game_data / 'agent').glob('*.yml')):
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
        name = data.get('agent_name') if isinstance(data, dict) else None
        if _has_chinese(name):
            result[name].add(f'game_data/agent/{path.name}: agent_name')


def _collect_code(root: Path, result: dict[str, set[str]]) -> None:
    """代码中的 OCR 目标中文字面量"""
    for py_path in sorted((root / 'src').rglob('*.py')):
        if 'devtools' in py_path.parts:
            continue
        try:
            lines = py_path.read_text(encoding='utf-8').splitlines()
        except UnicodeDecodeError:
            continue
        for line_no, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith('#'):
                continue
            ref = f'{_rel(py_path, root)}:{line_no}'
            for m in _GT_GAME_PATTERN.finditer(line):
                if _has_chinese(m.group(2)):
                    result[m.group(2)].add(ref)
            if _OCR_CALL_PATTERN.search(line):
                for m in _STRING_LITERAL_PATTERN.finditer(line):
                    text = m.group(2)
                    # 跳过 f-string 里的日志文本等 只要短的标签类文本
                    if len(text) <= 30 and '{' not in text:
                        result[text].add(ref)


def collect_game_text(root: Path) -> dict[str, set[str]]:
    """
    收集所有游戏文本
    :return: 中文文本 -> 出处列表
    """
    result: dict[str, set[str]] = defaultdict(set)
    _collect_screen_info(root, result)
    _collect_game_data(root, result)
    _collect_code(root, result)
    return result


def merge_into_po(lang: str, texts: dict[str, set[str]], root: Path) -> tuple[int, int, int]:
    """
    把收集到的文本合并进 po 文件 保留已有译文
    :return: (新增条目数, 已翻译条目数, 总条目数)
    """
    po_path = root / 'assets' / 'text' / 'game' / f'{lang}.po'
    po = polib.pofile(str(po_path)) if po_path.exists() else polib.POFile()
    if not po.metadata:
        po.metadata = {
            'Content-Type': 'text/plain; charset=UTF-8',
            'Content-Transfer-Encoding': '8bit',
        }

    existing = {entry.msgid: entry for entry in po}
    added = 0
    for msgid in sorted(texts):
        refs = sorted(texts[msgid])
        entry = existing.get(msgid)
        if entry is None:
            entry = polib.POEntry(msgid=msgid, msgstr='')
            po.append(entry)
            added += 1
        entry.obsolete = False  # 曾被标记废弃的文本重新用到时 恢复为有效条目
        # 出处只作为参考 每次重新生成
        entry.occurrences = []
        entry.comment = '\n'.join(refs[:5]) + (f'\n... +{len(refs) - 5}' if len(refs) > 5 else '')

    po.save(str(po_path))
    translated = sum(1 for entry in po if entry.msgstr)
    return added, translated, len(po)


def main() -> None:
    parser = argparse.ArgumentParser(description='收集游戏文本并合并进 po 文件')
    parser.add_argument('--lang', default='en', help='目标语言 默认 en')
    args = parser.parse_args()

    root = Path(os_utils.get_work_dir())
    texts = collect_game_text(root)
    added, translated, total = merge_into_po(args.lang, texts, root)
    print(f'收集到 {len(texts)} 条游戏文本；新增 {added} 条；已翻译 {translated}/{total}')


if __name__ == '__main__':
    main()
