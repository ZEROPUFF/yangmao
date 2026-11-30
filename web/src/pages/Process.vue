<script setup>
import Card from '@/components/Card.vue'
import KvTable from '@/components/KvTable.vue'
import Opt from '@/components/Opt.vue'
import PageHead from '@/components/PageHead.vue'
import Seg from '@/components/Seg.vue'
import Switch from '@/components/Switch.vue'
import { splitList } from '@/lib/settings.js'
import { defaults, ui } from '@/store.js'
</script>

<template>
  <section>
    <PageHead title="消息处理" desc="命中规则之后，按顺序做：邀请链接和内容过滤 → 去重 → （AI 审核）→ 转链和配图 → 文字替换 → 发送" />

    <Card title="内容过滤">
      <Opt title="跳过纯文字帖（全局默认）" desc="没有链接、口令、小程序的帖子不发。规则里可以单独设置">
        <Switch v-model="ui.skip_no_action" />
      </Opt>
      <Opt title="内容太单薄的不发" desc="没有链接、而且有效文字少于这个字数（例如只写了「如图」）" unit="字">
        <input type="number" min="0" v-model.number="ui.min_prose_chars">
      </Opt>
      <Opt title="发送合集帖" desc="一帖里链接很多、又没有一个是具体商品（活动会场拼盘），标为【合集】">
        <Switch v-model="ui.enable_roundup" />
      </Opt>
      <Opt title="合集判定：链接数至少" desc="达到这个数且没有具体商品，算合集帖" unit="个">
        <input type="number" min="2" v-model.number="ui.roundup_min_links">
      </Opt>
    </Card>

    <Card title="别人的邀请链接"
      sub="原帖带着别人的邀请码、推广链接时整条不发。只介绍「邀请好友各得一杯」玩法、没贴别人链接的不在这里拦（靠规则排除词和 AI 审核）；京东淘宝链接会换成自己的，不检查"
      v-model:toggle="ui.aff_filter.enabled">
      <div class="field">
        <div class="row between">
          <label>链接参数名（{{ splitList(ui._affParams).length }} 个，出现任意一个且有值就拦，不区分大小写）</label>
          <button class="icon-btn" @click="ui._affParams = defaults.aff_params.join('，')">恢复默认</button>
        </div>
        <textarea v-model="ui._affParams" rows="3" spellcheck="false"></textarea>
        <div class="hint">例如 inviteCode、inviter、aff。用逗号分隔</div>
      </div>
      <div class="grid wide">
        <div class="field">
          <div class="row between">
            <label>链接里出现就拦（每行一条，正则）</label>
            <button class="icon-btn" @click="ui._affUrl = defaults.aff_url_patterns.join('\n')">恢复默认</button>
          </div>
          <textarea class="mono" v-model="ui._affUrl" rows="4" spellcheck="false"></textarea>
        </div>
        <div class="field">
          <div class="row between">
            <label>正文里出现就拦（每行一条，正则）</label>
            <button class="icon-btn" @click="ui._affText = defaults.aff_text_patterns.join('\n')">恢复默认</button>
          </div>
          <textarea class="mono" v-model="ui._affText" rows="4" spellcheck="false"></textarea>
        </div>
      </div>
      <div class="hint">被拦下的会出现在概览「最近处理记录 › 内容过滤」里，写明是哪个链接或哪句话。</div>
    </Card>

    <Card title="去重" sub="同一个活动常被好几个人重复发，标题相似的只发第一条" v-model:toggle="ui.dedupe.enabled">
      <Opt title="和多久以内发过的比" desc="超过这个时间再出现，算新的一条" unit="小时">
        <input type="number" min="1" v-model.number="ui.dedupe.window_hours">
      </Opt>
      <Opt :title="'相似度：' + Math.round(ui.dedupe.similarity * 100) + '%'" desc="两个标题对上的字数占较短那个的比例达到这个值算重复。误判多就调高，漏判多就调低">
        <input type="range" min="0.6" max="1" step="0.01" v-model.number="ui.dedupe.similarity" style="width:160px">
      </Opt>
      <Opt title="短标题保护" desc="较短的标题不到这么多字时，只有完全一样才算重复" unit="字">
        <input type="number" min="1" v-model.number="ui.dedupe.min_chars">
      </Opt>
    </Card>

    <Card title="转链和配图">
      <Opt title="转链" desc="把京东、淘宝链接换成自己的推广链接，失败时保留原链接。账号在「连接与账号」页">
        <Switch v-model="ui.enable_convert" />
      </Opt>
      <Opt title="淘宝发送形式" desc="淘宝链接在 QQ 里打不开，一般只发口令">
        <select v-model="ui.tb_link_mode" style="width:150px">
          <option value="tpwd">只发淘口令</option>
          <option value="link">链接 + 淘口令</option>
        </select>
      </Opt>
      <Opt title="每条最多保留链接数" desc="按原文顺序取前几个转链发送，店铺首页链接不算。一帖写了好几个商品时要调大" unit="个">
        <input type="number" min="1" v-model.number="ui.max_links_per_post">
      </Opt>
      <Opt title="发送格式">
        <template #desc>
          <template v-if="ui.send_format === 'markdown'">文字、可点的链接和所有图片合成一条消息。发送失败会自动改用经典格式再发</template>
          <template v-else>第一张图和文字合成一条消息，其余每张图各发一条</template>
        </template>
        <Seg v-model="ui.send_format" :options="[['markdown', 'Markdown 一条'], ['classic', '经典']]" />
      </Opt>
      <Opt title="配图" desc="关掉就只发文字">
        <Switch v-model="ui.enable_image" />
      </Opt>
      <template v-if="ui.enable_image">
        <Opt v-if="ui.send_format === 'markdown'" title="图片显示大小" desc="每张图的宽度，高度按原图比例；长图按最大高度再缩小。电脑上并排，手机上可能竖排" unit="px">
          <span class="hint">宽</span><input class="narrow" type="number" min="40" max="600" v-model.number="ui.md_image_width">
          <span class="hint">最高</span><input class="narrow" type="number" min="40" max="800" v-model.number="ui.md_image_max_height">
        </Opt>
        <Opt title="用原帖里的图" desc="原帖有图就用原帖的图（截图、二维码、多张商品图），没有再用转链拿到的商品主图。每条要多请求一次原帖页面">
          <Switch v-model="ui.post_images" />
        </Opt>
        <Opt title="每条最多配图数" desc="原帖图多时只取前几张。经典格式下图越多，一条线报占的消息越多" unit="张">
          <input type="number" min="1" v-model.number="ui.max_images_per_post">
        </Opt>
      </template>
    </Card>

    <Card title="正文清理" sub="删掉原帖正文里的版规、自动提示这类套话，规则匹配、AI 审核和发出的消息都看不到它们" v-model:toggle="ui.noise_filter.enabled">
      <div class="row between" style="margin-bottom:6px">
        <label class="lbl" style="margin:0">要删掉的内容（每行一条，正则表达式）</label>
        <button class="icon-btn" @click="ui._noise = defaults.noise_patterns.join('\n')">恢复默认</button>
      </div>
      <textarea class="mono" v-model="ui._noise" rows="5" spellcheck="false"></textarea>
      <div class="hint">只作用于正文，不动标题和链接。普通文字直接写就行；<code>.</code> <code>(</code> <code>)</code> <code>?</code> 这类符号要在前面加 <code>\</code>。写错了保存时会提示是第几条。</div>
    </Card>

    <Card title="文字替换">
      <div class="grid wide">
        <KvTable v-model="ui._norm" :defaults="defaults.normalize_map" key-hint="原帖写法" value-hint="还原成（可留空=删除）">
          <template #title><Switch v-model="ui.text_replace.normalize" label="收进来时还原"><b>收进来时还原</b></Switch></template>
          <template #hint>原帖里的变体写法 → 正常字，规则和价格识别才认得（例如 1亓 → 1元）</template>
        </KvTable>
        <KvTable v-model="ui._obf" :defaults="defaults.obfuscate_map" key-hint="原文" value-hint="替换成">
          <template #title><Switch v-model="ui.text_replace.obfuscate" label="发出去前替换"><b>发出去前替换</b></Switch></template>
          <template #hint>只替换标题和正文，链接、口令所在的行不动</template>
        </KvTable>
      </div>
      <div class="hint warn" style="margin-top:12px">用变体字绕开 QQ 文字检查可能违反平台规则。机器人收到警告的话，关掉「发出去前替换」。</div>
    </Card>
  </section>
</template>
