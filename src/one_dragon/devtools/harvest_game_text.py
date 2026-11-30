"""
从英文游戏截图中 识别画面区域里的文字 生成游戏文本翻译草稿

对指定画面（screen_info 中的 screen_id），把截图整张做一次 OCR，
再把落在每个文字区域（area.text 为中文的区域）里的识别结果拼起来，作为该中文文本的英文草稿。

同时检查英文文字是否超出了区域框：区域框是按中文文字宽度画的，英文通常更长，
超出的部分不会被识别到，这类区域需要单独加宽。

用法（截图需为 1920x1080 游戏画面）：
    .venv/Scripts/python.exe src/one_dragon/devtools/harvest_game_text.py --screen email --image shots/email.png
    加 --write 把草稿写进 assets/text/game/en.po（只填译文为空的条目）
"""
import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import polib
import yaml

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.matcher.ocr.onnx_ocr_matcher import OnnxOcrMatcher, OnnxOcrParam
from one_dragon.utils import cv2_utils, os_utils, str_utils

# 识别结果的中心点落在区域框外这么多像素内 也算属于该区域（英文常常比中文宽）
_AREA_MARGIN_X: int = 120
_AREA_MARGIN_Y: int = 10


@dataclass
class HarvestItem:
    """一个文字区域的识别结果"""
    area_name: str
    cn_text: str
    en_text: str
    overflow: bool  # 英文文字是否超出了区域框
    rect: Rect


def _load_text_areas(screen_id: str) -> list[dict]:
    """读取画面中 text 为中文的区域"""
    path = Path(os_utils.get_path_under_work_dir('assets', 'game_data', 'screen_info')) / f'{screen_id}.yml'
    data = yaml.safe_load(path.read_text(encoding='utf-8'))
    if isinstance(data, list):
        data = {'area_list': data}
    return [
        a for a in data.get('area_list') or []
        if a.get('text') and str_utils.with_chinese(a['text']) and a.get('pc_rect')
    ]


def harvest(screen_id: str, image_path: str) -> list[HarvestItem]:
    """
    识别截图中各文字区域的英文
    :param screen_id: 画面ID
    :param image_path: 截图路径
    :return: 每个区域的识别结果
    """
    image = cv2_utils.read_image(image_path)
    if image is None:
        raise FileNotFoundError(image_path)
    h, w = image.shape[:2]
    if (w, h) != (1920, 1080):
        if abs(w / h - 16 / 9) < 0.01:
            # 其它 16:9 分辨率的全屏截图（如 2560x1440）缩放到 1080p
            image = cv2.resize(image, (1920, 1080), interpolation=cv2.INTER_AREA)
        else:
            print(f'警告：截图尺寸为 {w}x{h}，不是 16:9，区域坐标按 1920x1080 计算，结果可能不准', file=sys.stderr)

    ocr = OnnxOcrMatcher(OnnxOcrParam(det_limit_side_len=1920))
    ocr_map = ocr.run_ocr(image)

    # 展平成 (文字, x1, y1, x2, y2)
    boxes: list[tuple[str, int, int, int, int]] = []
    for text, mrl in ocr_map.items():
        for mr in mrl:
            boxes.append((text, mr.x, mr.y, mr.x + mr.w, mr.y + mr.h))

    items: list[HarvestItem] = []
    for area in _load_text_areas(screen_id):
        x1, y1, x2, y2 = area['pc_rect']
        picked: list[tuple[str, int, int, int, int]] = []
        for box in boxes:
            cx = (box[1] + box[3]) / 2
            cy = (box[2] + box[4]) / 2
            if x1 - _AREA_MARGIN_X <= cx <= x2 + _AREA_MARGIN_X and y1 - _AREA_MARGIN_Y <= cy <= y2 + _AREA_MARGIN_Y:
                picked.append(box)
        picked.sort(key=lambda b: (b[2] // 20, b[1]))  # 先按行 再按从左到右
        en_text = ' '.join(b[0] for b in picked).strip()
        overflow = any(b[1] < x1 or b[3] > x2 or b[2] < y1 or b[4] > y2 for b in picked)
        items.append(HarvestItem(
            area_name=area.get('area_name', ''),
            cn_text=area['text'],
            en_text=en_text,
            overflow=overflow,
            rect=Rect(x1, y1, x2, y2),
        ))
    return items


def write_to_po(items: list[HarvestItem], lang: str = 'en') -> int:
    """
    把识别到的英文写入 po 文件 只填译文为空的条目
    :return: 写入条数
    """
    po_path = Path(os_utils.get_path_under_work_dir('assets', 'text', 'game')) / f'{lang}.po'
    po = polib.pofile(str(po_path))
    entries = {e.msgid: e for e in po}
    written = 0
    for item in items:
        if not item.en_text or str_utils.with_chinese(item.en_text):
            continue
        entry = entries.get(item.cn_text)
        if entry is None:
            entry = polib.POEntry(msgid=item.cn_text, msgstr='')
            po.append(entry)
            entries[item.cn_text] = entry
        if entry.msgstr:
            continue
        entry.msgstr = item.en_text
        written += 1
    po.save(str(po_path))
    return written


def main() -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='从英文截图识别画面文字 生成翻译草稿')
    parser.add_argument('--screen', help='画面ID 即 screen_info 下的文件名')
    parser.add_argument('--image', help='16:9 的英文游戏截图 最好是 1920x1080')
    parser.add_argument('--dir', help='批量处理文件夹 文件名为 <画面ID>.png 或 <画面ID>__<备注>.png')
    parser.add_argument('--write', action='store_true', help='把草稿写进 en.po（只填空白条目）')
    args = parser.parse_args()

    jobs: list[tuple[str, str]] = []
    if args.dir:
        for path in sorted(Path(args.dir).iterdir()):
            if path.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp', '.bmp'):
                jobs.append((path.stem.split('__')[0], str(path)))
    elif args.screen and args.image:
        jobs.append((args.screen, args.image))
    else:
        parser.error('需要 --screen 和 --image，或者 --dir')

    all_items: list[HarvestItem] = []
    for screen_id, image_path in jobs:
        print(f'=== {screen_id} ({Path(image_path).name})')
        try:
            items = harvest(screen_id, image_path)
        except FileNotFoundError as e:
            print(f'  跳过：找不到 {e}')
            continue
        for item in items:
            flag = ' [超出区域框]' if item.overflow else ''
            en = item.en_text if item.en_text else '(未识别到)'
            print(f'  {item.area_name} | {item.cn_text} -> {en}{flag}')
        all_items.extend(items)
    if args.write:
        print(f'写入 {write_to_po(all_items)} 条')


if __name__ == '__main__':
    main()
