import difflib
import re
from typing import Optional, List, Tuple

from one_dragon.utils import i18_utils
from one_dragon.utils.i18_utils import gt

_WITH_CHINESE_PATTERN = re.compile(r'[\u4e00-\u9fff]+')

# 非中文文本匹配时 忽略的字符：空白和标点符号（保留字母、数字和中文）
_NON_WORD_PATTERN = re.compile(r'[\W_]+', re.UNICODE)

# 译文中分隔多个候选的符号 例如 Mon.|Tue.|Wed. 表示任一出现即算匹配
_ALTERNATIVE_SEPARATOR: str = '|'

# 非中文目标的 LCS 最低阈值。英文字母重复率高 低阈值容易误匹配 例如 Start 和 Store
_LATIN_MIN_LCS_PERCENT: float = 0.7
# 非中文时 difflib 相似度的最低要求 英文单词之间容易凑出相同字母 0.6 会把 Trial 认成 Thracian
_LATIN_MIN_DIFFLIB_CUTOFF: float = 0.75
_CJK_PATTERN = re.compile(r'[一-鿿]')
_LATIN_CHAR_PATTERN = re.compile(r'[A-Za-z0-9]')


def _is_latin_mode() -> bool:
    """
    当前游戏语言是否为非中文 非中文时启用英文文本的归一化匹配
    中文时所有匹配逻辑保持原样
    """
    return i18_utils.get_game_lang() != 'zh'


def normalize_for_match(s: str | None) -> str:
    """
    匹配前的文本归一化
    游戏语言为中文 或文本包含中文时 原样返回
    否则转小写 并去掉空白和标点 例如 'Claim All!' -> 'claimall'
    用于抵消英文界面的大小写差异（如全大写按钮）和 OCR 丢失/多出空格
    :param s: 原字符串
    :return: 归一化后的字符串
    """
    if s is None:
        return ''
    if not _is_latin_mode() or _is_mostly_chinese(s):
        return s
    # 英文文本里夹着的个别中文字符 多是图标被 OCR 认成了汉字（例如 'Armorer Synergy Test 公'） 去掉后再比较
    return _NON_WORD_PATTERN.sub('', _CJK_PATTERN.sub('', s.casefold()))


def _is_mostly_chinese(s: str) -> bool:
    """
    文本是否以中文为主 中文字符不少于英文字母和数字时算以中文为主
    以中文为主的文本（例如缺少翻译时回退的中文）保持原样 不会和英文匹配上
    """
    cjk_cnt = len(_CJK_PATTERN.findall(s))
    if cjk_cnt == 0:
        return False
    latin_cnt = len(_LATIN_CHAR_PATTERN.findall(s))
    return cjk_cnt >= latin_cnt


def _normalize_list(word_list: list[str]) -> list[str]:
    """
    对列表中每个字符串做匹配前归一化
    """
    return [normalize_for_match(i) for i in word_list]


def get_close_matches(word: str, possibilities: list[str], n: int = 3, cutoff: float = 0.6) -> list[str]:
    """
    difflib.get_close_matches 的封装 非中文时先归一化再比较
    返回的是 possibilities 中的原始字符串
    """
    if not _is_latin_mode():
        return difflib.get_close_matches(word, possibilities, n=n, cutoff=cutoff)

    norm_word = normalize_for_match(word)
    if len(norm_word) == 0:  # 只有标点的 OCR 噪声 不参与匹配
        return []
    norm_possibilities = _normalize_list(possibilities)
    norm_results = difflib.get_close_matches(norm_word, [i for i in norm_possibilities if len(i) > 0], n=n,
                                             cutoff=max(cutoff, _LATIN_MIN_DIFFLIB_CUTOFF))
    results: list[str] = []
    used_idx: set[int] = set()
    for norm_result in norm_results:
        for idx, norm_possibility in enumerate(norm_possibilities):
            if idx not in used_idx and norm_possibility == norm_result:
                used_idx.add(idx)
                results.append(possibilities[idx])
                break
    return results


def find(source: str, target: str, ignore_case: bool = False) -> int:
    """
    字符串find的封装 在原目标串中招目标字符串
    :param source: 原字符串
    :param target: 目标字符串
    :param ignore_case: 是否忽略大小写
    :return:
    """
    if source is None or target is None:
        return -1
    if ignore_case:
        return source.lower().find(target.lower())
    else:
        return source.find(target)


def find_by_lcs(source: str, target: str, percent: float = 0.3,
                ignore_case: bool = True) -> bool:
    """
    根据最长公共子序列长度和一定阈值 判断字符串是否有包含关系。
    用于OCR结果和目标的匹配
    :param source: OCR目标
    :param target: OCR结果
    :param percent: 最长公共子序列长度 需要占 source长度 的百分比
    :param ignore_case: 是否忽略大小写
    :return: 是否包含
    """
    if source is None or target is None or len(source) == 0 or len(target) == 0:
        return False

    if _is_latin_mode() and not with_chinese(source):
        # 译文可以用 | 分隔多个候选 任一匹配即可 例如星期在英文里每天不同 Mon.|Tue.|Wed.
        if _ALTERNATIVE_SEPARATOR in source:
            return any(
                _find_latin_in_text(alt, target, percent)
                for alt in source.split(_ALTERNATIVE_SEPARATOR)
                if len(alt.strip()) > 0
            )
        return _find_latin_in_text(source, target, percent)

    source_usage = source.lower() if ignore_case else source
    target_usage = target.lower() if ignore_case else target

    common_length = longest_common_subsequence_length(source_usage, target_usage)

    return common_length >= len(source) * percent


def _find_latin_in_text(source: str, target: str, percent: float) -> bool:
    """
    非中文目标在 OCR 结果中的包含判断

    英文不能直接用最长公共子序列：长句里几乎总能凑出目标单词的字母子序列，造成误匹配。
    这里只拿 OCR 结果中「连续的若干个完整单词」和目标比较，避免 Go 匹配到 Log out、Start 匹配到 Restart。
    单词拼起来比较（忽略大小写、空白和标点），兼容 OCR 丢失空格，例如 HollowZero。
    允许的错字数随目标长度变化：4 个字母以内必须完全一致，更长的按 1 - max(percent, 0.7) 的比例容错。
    :param source: OCR目标
    :param target: OCR结果
    :param percent: 调用方给的阈值 实际使用不低于 _LATIN_MIN_LCS_PERCENT
    :return: 是否包含
    """
    norm_source = normalize_for_match(source)
    if len(norm_source) == 0:
        return False
    words = [normalize_for_match(w) for w in _split_words(target)]
    words = [w for w in words if len(w) > 0]
    if len(words) == 0:
        return False

    threshold = max(percent, _LATIN_MIN_LCS_PERCENT)
    source_len = len(norm_source)
    allowed = 0 if source_len <= 4 else int(source_len * (1 - threshold) + 1e-9)

    for i in range(len(words)):
        joined = ''
        for j in range(i, len(words)):
            joined += words[j]
            if len(joined) > source_len + allowed:
                break
            if len(joined) < source_len - allowed:
                continue
            if joined == norm_source:
                return True
            if allowed > 0 and levenshtein_distance(norm_source, joined) <= allowed:
                return True
    return False


def _split_words(s: str) -> list[str]:
    """
    按空白和标点拆成单词
    """
    return [w for w in _NON_WORD_PATTERN.split(s) if len(w) > 0]


def longest_common_subsequence_length(str1: str, str2: str) -> int:
    """
    找两个字符串的最长公共子序列长度
    :param str1:
    :param str2:
    :return: 长度
    """
    m = len(str1)
    n = len(str2)

    # 创建一个二维数组用于存储中间结果
    dp = [[0] * (n + 1) for _ in range(m + 1)]

    # 动态规划求解
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if str1[i - 1] == str2[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])

    return dp[m][n]


def get_positive_digits(v: str, err: Optional[int] = None) -> Optional[int]:
    """
    返回字符串中的数字部分 不包含符号
    :param v: 字符串
    :param err: 原字符串中没有数字的话返回的值
    :return: 字符串中的数字
    """
    try:
        return int(remove_not_digit(v))
    except Exception:
        return err


def get_positive_float(v: str, err: Optional[int] = None) -> Optional[float]:
    """
    返回字符串中的数字部分 不包含符号
    :param v: 字符串
    :param err: 原字符串中没有数字的话返回的值
    :return: 字符串中的数字
    """
    try:
        fix = re.sub(r'[^\d.]+', '', v)
        return float(fix)
    except Exception:
        return err


def remove_not_digit(v: str) -> str:
    """
    移除字符串中的非数字部分
    :param v:
    :return:
    """
    return re.sub(r"\D", "", v)


def find_best_match_by_lcs(word: str, target_word_list: List[str],
                           lcs_percent_threshold: Optional[float] = None) -> Optional[int]:
    """
    在目标词中，找出LCS比例最大的
    :param word: 候选词
    :param target_word_list: 目标词列表
    :param lcs_percent_threshold: 要求的LCS阈值
    :return: 最符合的目标词的下标
    """
    target_idx: Optional[int] = None
    target_lcs_percent: Optional[float] = None

    if _is_latin_mode():
        word = normalize_for_match(word)
        target_word_list = _normalize_list(target_word_list)

    for idx, target_word in enumerate(target_word_list):
        if len(target_word) == 0:
            continue
        lcs = longest_common_subsequence_length(word, target_word)
        if lcs == 0:  # 至少要有一个匹配
            continue
        lcs_percent = lcs * 1.0 / len(target_word)
        if lcs_percent_threshold is not None and lcs_percent < lcs_percent_threshold:
            continue
        if target_idx is None or lcs_percent > target_lcs_percent:
            target_idx = idx
            target_lcs_percent = lcs_percent

    return target_idx


def find_best_match_by_difflib(word: str, target_word_list: List[str], cutoff=0.6) -> Optional[int]:
    """
    在目标列表中，找出最相近的一个词语对应的下标
    :param word:
    :param target_word_list:
    :return:
    """
    if _is_latin_mode():
        norm_word = normalize_for_match(word)
        if len(norm_word) == 0:  # 只有标点的 OCR 噪声 不参与匹配
            return None
        norm_list = _normalize_list(target_word_list)
        results = difflib.get_close_matches(norm_word, [i for i in norm_list if len(i) > 0], n=1,
                                            cutoff=max(cutoff, _LATIN_MIN_DIFFLIB_CUTOFF))
        if results is not None and len(results) > 0:
            return norm_list.index(results[0])
        return None

    results = difflib.get_close_matches(word, target_word_list, n=1, cutoff=cutoff)
    if results is not None and len(results) > 0:
        return target_word_list.index(results[0])
    else:
        return None


def find_in_list_with_fuzzy(target: str, word_list: list[str], cutoff: float = 0.6) -> int | None:
    """
    精确匹配优先 + 兜底模糊匹配，返回目标在列表中的索引
    """
    # 精确匹配
    if target in word_list:
        return word_list.index(target)
    if _is_latin_mode():
        norm_target = normalize_for_match(target)
        if len(norm_target) == 0:  # 只有标点的 OCR 噪声 不参与匹配
            return None
        norm_list = _normalize_list(word_list)
        if norm_target in norm_list:
            return norm_list.index(norm_target)
    # 模糊匹配
    return find_best_match_by_difflib(target, word_list, cutoff=cutoff)


def find_most_similar(str_list1: List[str], str_list2: List[str]) -> Tuple[Optional[int], Optional[int]]:
    """
    多个字符串之间的匹配 找出最匹配的一组下标
    :param str_list1:
    :param str_list2:
    :return:
    """
    if _is_latin_mode():
        norm_list1 = _normalize_list(str_list1)
        norm_list2 = _normalize_list(str_list2)
        idx1, idx2 = _find_most_similar_raw(norm_list1, norm_list2)
        return idx1, idx2

    return _find_most_similar_raw(str_list1, str_list2)


def _find_most_similar_raw(str_list1: list[str], str_list2: list[str]) -> tuple[int | None, int | None]:
    """
    find_most_similar 的原始实现 不做归一化
    """
    for str1 in str_list1:
        str2_results = difflib.get_close_matches(str1, str_list2, n=1)
        if str2_results is None or len(str2_results) == 0:
            continue

        str2 = str2_results[0]

        str1_results = difflib.get_close_matches(str2, str_list1, n=1)
        if str1_results is None or len(str1_results) == 0 or str1_results[0] != str1:
            continue

        return (str_list1.index(str1_results[0]), str_list2.index(str2_results[0]))

    return (None, None)


def with_chinese(s: str) -> bool:
    """
    判断一个字符串是否包含中文
    """
    return _WITH_CHINESE_PATTERN.search(s) is not None


def levenshtein_distance(s1: str, s2: str) -> int:
    """
    计算两个字符串之间的 Levenshtein 编辑距离
    """
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)

    if len(s2) == 0:
        return len(s1)

    previous_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row

    return previous_row[-1]


def find_best_match_by_similarity(
    ocr_text: str,
    target_texts: List[str],
    threshold: float = 0.5
) -> Tuple[Optional[str], float]:
    """
    在目标列表中，根据编辑距离找出与OCR文本最相似的一个
    :param ocr_text: OCR识别出的文本
    :param target_texts: 目标文本列表
    :param threshold: 相似度阈值，高于此值才被认为有效
    :return: (最佳匹配的文本, 相似度分数)
    """
    if not ocr_text or not target_texts:
        return None, 0.0

    best_match = None
    highest_score = -1.0

    latin_mode = _is_latin_mode()
    ocr_usage = normalize_for_match(ocr_text) if latin_mode else ocr_text

    for target in target_texts:
        if not target:
            continue
        target_usage = normalize_for_match(target) if latin_mode else target
        distance = levenshtein_distance(ocr_usage, target_usage)
        max_len = max(len(ocr_usage), len(target_usage))
        if max_len == 0:
            score = 1.0 if distance == 0 else 0.0
        else:
            score = 1.0 - (distance / max_len)

        if score > highest_score:
            highest_score = score
            best_match = target

    if highest_score >= threshold:
        return best_match, highest_score
    else:
        return None, highest_score


def is_target_after_ocr_list(
        target_cn: str,
        order_cn_list: list[str],
        ocr_result_list: list[str],
        gt_mode: str = 'game',
        cutoff: float = 0.6,
) -> bool:
    """
    根据已知的顺序列表，判断目标字符串是否在当前识别的文本列表后方出现

    通常用于一堆副本中找目标副本的位置

    Args:
        target_cn: 目标字符串
        order_cn_list: 已知的有序列表
        ocr_result_list: 当前画面识别的文本列表
        gt_mode: 多语言模式
        cutoff: 相似度阈值

    Returns:
        bool: 目标字符串是否在当前识别的文本列表后方出现
    """
    found_target: bool = False  # 遍历是否已经发现目标
    found_before_target: bool = False  # 遍历是否发现在目标前的内容

    for order_cn in order_cn_list:
        if target_cn == order_cn:
            found_target = True
            break

        if find_in_list_with_fuzzy(gt(order_cn, gt_mode), ocr_result_list, cutoff=cutoff) is not None:
            found_before_target = True

    return found_target and found_before_target

def remove_whitespace(v: str | None) -> str:
    """
    移除字符串中的所有空白字符
    :param v: 原始字符串
    :return: 清理空白字符后的字符串
    """
    if v is None:
        return ""

    # 移除空格
    return re.sub(r'\s', '', v)