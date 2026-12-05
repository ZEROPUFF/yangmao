<!-- 消息处理页：按处理顺序分成几个标签页，一次只看一块 -->
<script setup>
import { ref } from 'vue'
import Hint from '@/components/Hint.vue'
import KvTable from '@/components/KvTable.vue'
import Num from '@/components/Num.vue'
import Opt from '@/components/Opt.vue'
import PageHead from '@/components/PageHead.vue'
import Seg from '@/components/Seg.vue'
import Switch from '@/components/Switch.vue'
import { splitList } from '@/lib/settings.js'
import { defaults, ui } from '@/store.js'

const tab = ref('filter')

// 商品大类（和后端 app/pipeline/classify.py 的大类名一致）
const GOODS_CATEGORIES = [
  '羊毛福利', '餐饮外卖', '纸品', '个护', '美妆护肤', '洗衣清洁', '图书', '家居日用', '母婴', '宠物',
  '医药保健', '零食', '乳品饮料', '粮油调味', '速食冻品', '数码', '生鲜果蔬',
]
</script>

<template>
  <section class="page">
    <PageHead title="消息处理" desc="命中规则之后，按顺序做：邀请链接和内容过滤 → 去重 → （AI 审核）→ 转链和配图 → 文字替换 → 发送" />

    <div class="card fill">
      <el-tabs v-model="tab" class="fill-tabs">
        <el-tab-pane label="内容过滤" name="filter">
          <Opt title="跳过纯文字帖（全局默认）" desc="没有链接、口令、小程序的帖子不发。规则里可以单独设置">
            <Switch v-model="ui.filter.skip_no_action" />
          </Opt>
          <Opt title="内容太单薄的不发" desc="没有链接、而且有效文字少于这个字数（例如只写了「如图」）" unit="字">
            <Num v-model="ui.filter.min_prose_chars" :min="0" />
          </Opt>
          <Opt title="发送合集帖" desc="一帖里链接很多、又没有一个是具体商品（活动会场拼盘），标为【合集】">
            <Switch v-model="ui.filter.roundup" />
          </Opt>
          <Opt title="合集判定：链接数至少" desc="达到这个数且没有具体商品，算合集帖" unit="个">
            <Num v-model="ui.filter.roundup_min_links" :min="2" />
          </Opt>
          <Opt title="商品大类白名单" desc="只发选中大类的线报，其余不发（包括认不出大类的）。不选 = 不限。大类由关键词表认，要「商品分类」开着才生效">
            <el-select v-model="ui.classify.whitelist" multiple clearable collapse-tags placeholder="不限" :disabled="!ui.classify.enabled" style="width:420px">
              <el-option v-for="c in GOODS_CATEGORIES" :key="c" :value="c" :label="c" />
            </el-select>
          </Opt>
        </el-tab-pane>

        <el-tab-pane name="own">
          <template #label>只发自己的推广<span class="dot" :class="{ ok: ui.filter.own.enabled }" style="margin:0 0 0 6px"></span></template>
          <div class="pane-h">
            <span class="hint" style="margin:0">发出去的链接、口令都得是自己转的
              <Hint placement="left">去掉之后一个能用的入口都不剩的线报不发，处理记录里是「别人的推广」。<br><br>京东、淘宝、拼多多链接转成自己的；转链失败、平台关了或账号没填全的，去掉这个链接。<br><br>原帖里的淘口令解析成商品再换成自己的口令，换不了就去掉。<br><br>其他网站的链接（美团、饿了么、抖音、微博、各种中转短链……）都去掉，下面放行名单里的除外。</Hint>
            </span>
            <Switch v-model="ui.filter.own.enabled" />
          </div>
          <div :class="{ dim: !ui.filter.own.enabled }">
            <Opt title="别人的搜索码整条不发" desc="「美团app搜 222550」「搜【红包88】」「吱口令」这类">
              <Switch v-model="ui.filter.own.search_codes" />
            </Opt>
            <Opt title="提到扫码的不用原帖图片" desc="正文里有「扫码」「二维码」「长按识别」时，图里多半是别人的码，改用转链拿到的商品图">
              <Switch v-model="ui.filter.own.scan_no_images" />
            </Opt>
            <Opt title="带二维码的整条不发" desc="正文提到扫码 / 二维码 / 长按识别，或原帖图片里识别出二维码（程序装了 opencv 才看图）。「银行类」只管带银行、立减金、云闪付、信用卡这类字的线报">
              <Seg v-model="ui.filter.own.block_qr" :options="[['off', '不管'], ['bank', '银行类'], ['all', '所有线报']]" />
            </Opt>
            <el-form label-position="top" style="margin-top:8px">
              <el-form-item label="放行的网站（不带推广归属的官方网站，链接照常发；一行一个域名，子域名也算）">
                <el-input type="textarea" class="mono" v-model="ui._allowDomains" :rows="6" spellcheck="false" />
              </el-form-item>
            </el-form>
          </div>
        </el-tab-pane>

        <el-tab-pane name="aff">
          <template #label>别人的邀请链接<span class="dot" :class="{ ok: ui.filter.aff.enabled }" style="margin:0 0 0 6px"></span></template>
          <div class="pane-h">
            <span class="hint" style="margin:0">原帖带着别人的邀请码、推广链接时整条不发
              <Hint placement="left">只介绍「邀请好友各得一杯」这类玩法、没贴别人链接的不在这里拦；京东淘宝链接会换成自己的，不检查。</Hint>
            </span>
            <Switch v-model="ui.filter.aff.enabled" :label="true" />
          </div>
          <el-form label-position="top" :disabled="!ui.filter.aff.enabled">
            <el-form-item>
              <template #label>
                <span class="lbl-row">链接参数名（{{ splitList(ui._affParams).length }} 个，出现任意一个且有值就拦，不区分大小写，用逗号分隔）
                  <el-button link type="primary" @click="ui._affParams = defaults.aff_params.join('，')">恢复默认</el-button></span>
              </template>
              <el-input type="textarea" v-model="ui._affParams" :rows="3" spellcheck="false" />
            </el-form-item>
            <div class="grid">
              <el-form-item>
                <template #label>
                  <span class="lbl-row">链接里出现就拦（每行一条，正则）
                    <el-button link type="primary" @click="ui._affUrl = defaults.aff_url_patterns.join('\n')">恢复默认</el-button></span>
                </template>
                <el-input type="textarea" class="mono" v-model="ui._affUrl" :rows="6" spellcheck="false" />
              </el-form-item>
              <el-form-item>
                <template #label>
                  <span class="lbl-row">正文里出现就拦（每行一条，正则）
                    <el-button link type="primary" @click="ui._affText = defaults.aff_text_patterns.join('\n')">恢复默认</el-button></span>
                </template>
                <el-input type="textarea" class="mono" v-model="ui._affText" :rows="6" spellcheck="false" />
              </el-form-item>
            </div>
            <div class="hint">被拦下的会出现在概览「最近处理记录 › 内容过滤」里，写明是哪个链接或哪句话。</div>
          </el-form>
        </el-tab-pane>

        <el-tab-pane name="dedupe">
          <template #label>去重<span class="dot" :class="{ ok: ui.filter.dedupe.enabled }" style="margin:0 0 0 6px"></span></template>
          <div class="pane-h">
            <span class="hint" style="margin:0">同一个活动常被好几个人重复发，标题相似的只发第一条</span>
            <Switch v-model="ui.filter.dedupe.enabled" :label="true" />
          </div>
          <div :class="{ dim: !ui.filter.dedupe.enabled }">
            <Opt title="和多久以内发过的比" desc="超过这个时间再出现，算新的一条" unit="小时">
              <Num v-model="ui.filter.dedupe.window_hours" :min="1" />
            </Opt>
            <Opt :title="'相似度：' + Math.round(ui.filter.dedupe.similarity * 100) + '%'" desc="两个标题对上的字数占较短那个的比例达到这个值算重复。误判多就调高，漏判多就调低">
              <el-slider v-model="ui.filter.dedupe.similarity" :min="0.6" :max="1" :step="0.01" :format-tooltip="v => Math.round(v * 100) + '%'" style="width:200px" />
            </Opt>
            <Opt title="短标题保护" desc="较短的标题不到这么多字时，只有完全一样才算重复" unit="字">
              <Num v-model="ui.filter.dedupe.min_chars" :min="1" />
            </Opt>
          </div>
        </el-tab-pane>

        <el-tab-pane label="转链和配图" name="convert">
          <Opt title="转链（总开关）" desc="把京东、淘宝、拼多多链接换成自己的推广链接，失败时保留原链接。每个平台的开关和账号在「连接与账号」页">
            <Switch v-model="ui.convert.enabled" />
          </Opt>
          <Opt title="每条最多保留链接数" desc="按原文顺序取前几个转链发送，店铺首页链接不算。一帖写了好几个商品时要调大" unit="个">
            <Num v-model="ui.convert.max_links" :min="1" />
          </Opt>
          <Opt title="发送格式">
            <template #desc>
              <template v-if="ui.send.format === 'markdown'">文字、可点的链接和所有图片合成一条消息。发送失败会自动改用经典格式再发</template>
              <template v-else>第一张图和文字合成一条消息，其余每张图各发一条</template>
            </template>
            <Seg v-model="ui.send.format" :options="[['markdown', 'Markdown 一条'], ['classic', '经典']]" />
          </Opt>
          <Opt title="价格后面加单价" desc="按标题里的规格算：有包、瓶、盒这类按件，只有容量按每 100ml，例如「19.9元（0.83元/包）」；只有重量（斤、g、kg）的不加。线报标题、汇总、时段选品都加；算不准的不加">
            <Switch v-model="ui.send.unit_price" />
          </Opt>
          <Opt title="配图" desc="关掉就只发文字">
            <Switch v-model="ui.send.images" />
          </Opt>
          <template v-if="ui.send.images">
            <Opt v-if="ui.send.format === 'markdown'" title="图片显示大小" desc="每张图的宽度，高度按原图比例；长图按最大高度再缩小。电脑上并排，手机上可能竖排" unit="px">
              <span class="hint">宽</span><Num v-model="ui.send.md_image_width" :min="40" :max="600" width="110px" />
              <span class="hint">最高</span><Num v-model="ui.send.md_image_max_height" :min="40" :max="800" width="110px" />
            </Opt>
            <Opt title="用原帖里的图" desc="原帖有图就用原帖的图（截图、二维码、多张商品图），没有再用转链拿到的商品主图。每条要多请求一次原帖页面">
              <Switch v-model="ui.send.post_images" />
            </Opt>
            <Opt title="每条最多配图数" desc="原帖图多时只取前几张。经典格式下图越多，一条线报占的消息越多" unit="张">
              <Num v-model="ui.send.max_images" :min="1" />
            </Opt>
          </template>
        </el-tab-pane>

        <el-tab-pane name="noise">
          <template #label>正文清理<span class="dot" :class="{ ok: ui.filter.noise.enabled }" style="margin:0 0 0 6px"></span></template>
          <div class="pane-h">
            <span class="hint" style="margin:0">删掉原帖正文里的版规、自动提示这类套话，规则匹配、AI 审核和发出的消息都看不到它们</span>
            <Switch v-model="ui.filter.noise.enabled" :label="true" />
          </div>
          <el-form label-position="top" :disabled="!ui.filter.noise.enabled">
            <el-form-item>
              <template #label>
                <span class="lbl-row">要删掉的内容（每行一条，正则表达式）
                  <el-button link type="primary" @click="ui._noise = defaults.noise_patterns.join('\n')">恢复默认</el-button></span>
              </template>
              <el-input type="textarea" class="mono" v-model="ui._noise" :rows="10" spellcheck="false" />
              <Hint>只作用于正文，不动标题和链接。普通文字直接写就行；<code>.</code> <code>(</code> <code>)</code> <code>?</code> 这类符号要在前面加 <code>\</code>。写错了保存时会提示是第几条。</Hint>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="文字替换" name="replace">
          <div class="grid kv-grid">
            <KvTable v-model="ui._norm" :defaults="defaults.normalize_map" key-hint="原帖写法" value-hint="还原成（可留空=删除）">
              <template #title><Switch v-model="ui.text_replace.normalize"><b>收进来时还原</b></Switch></template>
              <template #hint>原帖里的变体写法 → 正常字，规则和价格识别才认得（例如 1亓 → 1元）</template>
            </KvTable>
            <KvTable v-model="ui._obf" :defaults="defaults.obfuscate_map" key-hint="原文" value-hint="替换成">
              <template #title><Switch v-model="ui.text_replace.obfuscate"><b>发出去前替换</b></Switch></template>
              <template #hint>只替换标题和正文（包括【规则名】），链接、口令所在的行不动</template>
            </KvTable>
          </div>
          <div class="hint warn" style="margin-top:12px">用变体字绕开 QQ 文字检查可能违反平台规则。机器人收到警告的话，关掉「发出去前替换」。</div>
        </el-tab-pane>
      </el-tabs>
    </div>
  </section>
</template>
