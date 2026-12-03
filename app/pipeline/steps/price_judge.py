from ...integrations.price import GOOD_VERDICTS, URGENT_VERDICTS, fetch_verdict
from ...log import log
from ..context import Step


class PriceJudge(Step):
    """查价格判定（线报酷接口，失败就不判定）。放在汇总判断之前：best / near 设为急单，
    Enqueue 看到就不进汇总，马上发到发报群；good 只记下档次，发送前 Render 会加一行判定。"""

    name = "price_judge"

    async def run(self, ctx, svc):
        if not ctx.settings.price_judge.enabled or ctx.item.source != "xianbao_fun":   # 线报酷的文章 ID 才能查
            return None
        try:
            result = await fetch_verdict(svc.http, ctx.item.source_id, ctx.item.ref)
        except Exception as e:  # noqa: BLE001  价格判定只是附加信息，出任何错都不能影响这条线报和轮询
            log(f"{ctx.item.ref} 价格判定出错（{type(e).__name__}: {e}），照原流程发")
            return None
        if not result:
            return None
        verdict, label = result
        if verdict in URGENT_VERDICTS:
            ctx.price_verdict, ctx.price_label, ctx.price_urgent = verdict, label, True
        elif verdict in GOOD_VERDICTS:
            ctx.price_verdict, ctx.price_label = verdict, label
        return None
