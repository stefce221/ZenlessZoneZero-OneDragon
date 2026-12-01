
from one_dragon.base.geometry.point import Point
from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.operation.operation_node import operation_node
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from one_dragon.utils import i18_utils, str_utils
from one_dragon.utils.i18_utils import gt
from zzz_od.context.zzz_context import ZContext
from zzz_od.operation.zzz_operation import ZOperation


class CompendiumChooseCategory(ZOperation):

    def __init__(self, ctx: ZContext, category_name: str):
        """
        已经打开了快捷手册了 选择了一个Tab
        目标是选择一个分类
        :param ctx:
        """
        ZOperation.__init__(
            self, ctx,
            op_name='%s %s %s' % (
                gt('快捷手册', 'game'),
                gt('选择分类'),
                gt(category_name, 'game')
            )
        )

        self.category_name: str = category_name

    @operation_node(name='选择分类', is_start_node=True)
    def choose_tab(self) -> OperationRoundResult:
        area = self.ctx.screen_loader.get_area('快捷手册', '分类列表')

        target_point: Point | None = None
        if i18_utils.get_game_lang() == 'zh':
            ocr_results = self.ctx.ocr.crop_and_run_ocr(self.last_screenshot, area.rect, merge_line_distance=40)
            candidates = [(ocr_result, area.left_top + mrl.max.center)
                          for ocr_result, mrl in ocr_results.items() if mrl.max is not None]
        else:
            candidates = self._get_wrapped_line_candidates(area.rect)
        for ocr_result, point in candidates:
            if str_utils.find_by_lcs(gt(self.category_name, 'game'), ocr_result, percent=0.5):
                target_point = point
                break

        if target_point is None:
            return self.round_retry(status=f'找不到 {self.category_name}', wait=1)

        self.ctx.controller.click(target_point)
        return self.round_success(wait=1)

    def _get_wrapped_line_candidates(self, rect: Rect) -> list[tuple[str, Point]]:
        """
        英文分类名会折成两行 按 40 像素合并会把相邻分类粘在一起
        这里每一行单独作为候选 再把每一行和正下方紧挨的一行拼起来作为候选
        :return: (文本, 点击位置) 列表
        """
        line_list = self.ctx.ocr_service.get_ocr_result_list(self.last_screenshot, rect=rect, crop_first=False)
        line_list = sorted(line_list, key=lambda mr: (mr.y, mr.x))
        # 单行候选全部排在拼接候选前面：英文按整词匹配 拼接文本里包含下一行的分类名
        # 如果拼接候选先比较 选下面的分类时会点到上面那一行
        candidates: list[tuple[str, Point]] = [(line.data, line.center) for line in line_list]
        for idx, line in enumerate(line_list):
            for below in line_list[idx + 1:]:
                gap = below.y - (line.y + line.h)
                if gap > line.h:
                    break
                overlap = min(line.x + line.w, below.x + below.w) - max(line.x, below.x)
                if gap >= -line.h // 2 and overlap >= min(line.w, below.w) * 0.5:
                    candidates.append((f'{line.data} {below.data}', line.center))
                    break
        return candidates


def __debug():
    ctx = ZContext()
    ctx.init_by_config()
    ctx.init_ocr()
    ctx.run_context.start_running()
    op = CompendiumChooseCategory(ctx, '区域巡防')
    op.execute()


if __name__ == '__main__':
    __debug()
