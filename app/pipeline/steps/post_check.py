from ..context import Skip, Step
from ..post_check import check_post


class PostCheck(Step):
    """描述检查：步骤（领、拍……）后面没有链接、或者没有价格又说不出商品名的不发。
    放在取到原帖正文（有换行）之后，规则见 app/pipeline/post_check.py。"""

    name = "post_check"

    async def run(self, ctx, svc):
        item = ctx.item
        why = check_post(item.title, item.text)
        if why:
            return Skip(f"{item.ref}「{item.title[:30]}」{why}，不发", code="unclear")
        return None
