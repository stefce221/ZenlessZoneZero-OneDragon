import gettext
import locale
import os

from one_dragon.utils import os_utils

_gt = {}
_default_lang = 'zh'

# 游戏文本（OCR 匹配目标）的语言 跟随游戏客户端语言 与界面语言相互独立
_game_lang = 'zh'

# 游戏客户端语言配置值 -> 翻译文件语言
_GAME_LANGUAGE_2_LANG: dict[str, str] = {
    'cn': 'zh',
    'en': 'en',
}

# 游戏语言非中文时 找不到翻译的游戏文本 每个只记录一次日志
_missing_game_text: set[str] = set()


def detect_language():
    """自动检测系统语言"""
    try:
        system_locale = locale.getdefaultlocale()[0]
        if system_locale and system_locale.startswith('zh'):
            return 'zh'
        else:
            return 'en'
    except Exception:
        return 'zh'


def detect_and_set_default_language():
    """
    检测系统语言并设置为默认语言
    :return:
    """
    return update_default_lang(detect_language())

def get_translations(model: str, lang: str):
    """
    加载语言
    :param model: 模块 将ocr 界面 日志等翻译区分开来
    :param lang: 语言
    :return:
    """
    translate_path = os_utils.get_resource_path('assets', 'text', 'output')
    lang_dir = os.path.join(translate_path, lang, 'LC_MESSAGES', f'{model}.mo')
    # 未有对应的文本mo文件
    if not os.path.exists(lang_dir):
        return None
    gettext.bindtextdomain(model, translate_path)
    translation = gettext.translation(model, localedir=translate_path, languages=[lang])
    # 注册翻译函数为全局函数
    translation.install()
    return translation


def gt(msg: str | None, model: str = 'ui', lang: str | None = None) -> str:
    if msg is None or len(msg) == 0:
        return ''
    if lang is None:
        lang = _game_lang if model == 'game' else _default_lang
    if model not in _gt:
        _gt[model] = {}
    if lang not in _gt[model]:
        _gt[model][lang] = get_translations(model, lang)

    trans = _gt[model][lang]
    result = trans.gettext(msg) if trans is not None else msg
    if model == 'game' and lang != 'zh' and result == msg:
        _record_missing_game_text(msg, lang)
    if model == 'ui' and lang != 'zh' and result == msg:
        result = _ui_fallback_to_game_text(msg, lang)
    return result


def _ui_fallback_to_game_text(msg: str, lang: str) -> str:
    """
    界面文本缺少翻译时 改用同语言的游戏文本翻译
    界面上会直接显示游戏数据里的名称（代理人、副本、咖啡等） 游戏文本翻译里已有它们的游戏内英文名
    带 | 的译文是 OCR 用的多个候选 不适合直接显示 不使用
    """
    if not any('一' <= c <= '鿿' for c in msg):
        return msg
    if 'game' not in _gt:
        _gt['game'] = {}
    if lang not in _gt['game']:
        _gt['game'][lang] = get_translations('game', lang)
    game_trans = _gt['game'][lang]
    if game_trans is None:
        return msg
    game_result = game_trans.gettext(msg)
    if game_result == msg or '|' in game_result:
        return msg
    return game_result


def _record_missing_game_text(msg: str, lang: str) -> None:
    """
    记录缺少翻译的游戏文本 方便补充翻译文件
    只记录包含中文的文本 每个文本只记录一次
    """
    if msg in _missing_game_text:
        return
    if not any('一' <= c <= '鿿' for c in msg):
        return
    _missing_game_text.add(msg)
    # 延迟导入 避免 log_utils 与本模块循环导入
    from one_dragon.utils.log_utils import log
    log.warning(f'[游戏文本缺少翻译] lang={lang} text={msg}')


def get_missing_game_text() -> list[str]:
    """
    获取本次运行中缺少翻译的游戏文本
    """
    return sorted(_missing_game_text)


def coalesce_gt(msg: str | None, default: str, model: str = 'ui', lang: str | None = None) -> str:
    """
    带有默认值的获取多语言
    :param msg: 原字符串
    :param default: 默认值
    :param model:
    :param lang:
    :return:
    """
    return gt(msg if msg is not None else default, model, lang)


def update_default_lang(lang: str):
    global _default_lang
    _default_lang = lang


def get_default_lang() -> str:
    """
    获取默认语言
    :return:
    """
    global _default_lang
    return _default_lang


def update_game_lang(game_language: str) -> None:
    """
    按游戏客户端语言 设置游戏文本的翻译语言
    :param game_language: 游戏语言配置值 例如 cn / en 也接受 zh
    """
    global _game_lang
    _game_lang = _GAME_LANGUAGE_2_LANG.get(game_language, game_language if game_language in ('zh', 'en') else 'zh')


def get_game_lang() -> str:
    """
    获取游戏文本的翻译语言 zh / en
    """
    return _game_lang
