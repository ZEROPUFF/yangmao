<!-- 消息处理页：按处理顺序分成几个标签页，一次只看一块 -->
<script setup>
import { reactive, ref, watch } from 'vue'
import KvTable from '@/components/KvTable.vue'
import Num from '@/components/Num.vue'
import Opt from '@/components/Opt.vue'
import PageHead from '@/components/PageHead.vue'
import Seg from '@/components/Seg.vue'
import Switch from '@/components/Switch.vue'
import { splitList } from '@/lib/settings.js'
import { api } from '@/lib/api.js'
import { defaults, toast, ui } from '@/store.js'

const props = defineProps({ active: Boolean })
const tab = ref('filter')

// 汇总模式：攒着的条数、下一次汇总预览、最近的编号
const dg = reactive({ pending: 0, preview: '', recent: [], chat_groups: [], group_openid: '' })
const sendingDigest = ref(false)
async function loadDigest() {
  const { data, status } = await api('GET', '/api/digest')
  if (status === 200) Object.assign(dg, data)
}
async function sendDigestNow() {
  sendingDigest.value = true
  const { data } = await api('POST', '/api/digest/send-now')
  sendingDigest.value = false
  toast(data.ok ? '已发出 ' + data.count + ' 条的汇总' : '没发出去：' + (data.error || ''))
  loadDigest()
}
watch(() => props.active && tab.value === 'digest', v => { if (v) loadDigest() })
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
        </el-tab-pane>

        <el-tab-pane name="aff">
          <template #label>别人的邀请链接<span class="dot" :class="{ ok: ui.filter.aff.enabled }" style="margin:0 0 0 6px"></span></template>
          <div class="pane-h">
            <span class="hint" style="margin:0">原帖带着别人的邀请码、推广链接时整条不发。只介绍「邀请好友各得一杯」玩法、没贴别人链接的不在这里拦；京东淘宝链接会换成自己的，不检查</span>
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
              <div class="hint">只作用于正文，不动标题和链接。普通文字直接写就行；<code>.</code> <code>(</code> <code>)</code> <code>?</code> 这类符号要在前面加 <code>\</code>。写错了保存时会提示是第几条。</div>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane name="digest">
          <template #label>汇总模式<span class="dot" :class="{ ok: ui.send.mode === 'digest' }" style="margin:0 0 0 6px"></span></template>
          <Opt title="发送方式">
            <template #desc>
              <template v-if="ui.send.mode === 'digest'">不急的线报先攒着，定时发一条汇总（编号、标题、价格，按类别分组）；群友在聊天群 @机器人 发编号，机器人回复步骤和链接，这时才转链。时效性强的照样马上发</template>
              <template v-else>每条线报单独发，马上转链</template>
            </template>
            <Seg v-model="ui.send.mode" :options="[['realtime', '实时'], ['digest', '汇总']]" />
          </Opt>
          <div :class="{ dim: ui.send.mode !== 'digest' }">
            <Opt title="多久发一次汇总" desc="按整点对齐，例如 30 分钟就是每个 :00 和 :30 发；这段时间没新线报就不发" unit="分钟">
              <Num v-model="ui.send.digest.interval_minutes" :min="5" :max="240" />
            </Opt>
            <Opt title="一条汇总最多列几条" desc="多出来的只写「还有 N 条」，编号照样能取" unit="条">
              <Num v-model="ui.send.digest.max_lines" :min="5" :max="200" />
            </Opt>
            <Opt title="编号有效时间" desc="超过这个时间再来要，回复「已过期」。编号每天 0 点从 A01 重新开始" unit="小时">
              <Num v-model="ui.send.digest.keep_hours" :min="1" :max="72" />
            </Opt>
            <el-form label-position="top" style="margin-top:8px">
              <div class="grid">
                <el-form-item label="这些类别直接实时发（商品大类，逗号分隔）">
                  <el-input v-model="ui._urgentCats" placeholder="羊毛福利" />
                </el-form-item>
                <el-form-item label="标题里有这些词也直接实时发（逗号分隔）">
                  <el-input v-model="ui._urgentKw" />
                </el-form-item>
              </div>
              <el-form-item label="汇总最后一行（{code} 会换成这一批的第一个编号）">
                <el-input v-model="ui.send.digest.footer" />
              </el-form-item>
            </el-form>
          </div>

          <div class="digest-box">
            <div class="row" style="margin-bottom:8px">
              <b>攒着还没发的：{{ dg.pending }} 条</b>
              <span class="grow"></span>
              <el-button size="small" @click="loadDigest">刷新</el-button>
              <el-button size="small" type="primary" :disabled="!dg.pending" :loading="sendingDigest" @click="sendDigestNow">立即发一次汇总</el-button>
            </div>
            <pre class="d-pre" v-if="dg.preview">{{ dg.preview }}</pre>
            <div class="hint">
              发线报的群：<code>{{ dg.group_openid || '未捕获' }}</code>；
              聊天群：<template v-if="dg.chat_groups.length"><code v-for="g in dg.chat_groups" :key="g" style="margin-right:6px">{{ g }}</code></template>
              <template v-else>还没有（把机器人拉进聊天群，在群里 @ 它一次就会记下）</template>
            </div>
            <el-table v-if="dg.recent.length" :data="dg.recent" size="small" stripe height="260px" style="margin-top:8px">
              <el-table-column prop="code" label="编号" width="64" />
              <el-table-column prop="title" label="标题" min-width="240" show-overflow-tooltip />
              <el-table-column label="类别" width="140">
                <template #default="{ row }">{{ row.goods_main }}<span class="hint" v-if="row.goods_sub && row.goods_sub !== row.goods_main"> / {{ row.goods_sub }}</span></template>
              </el-table-column>
              <el-table-column label="进汇总" width="80">
                <template #default="{ row }">{{ row.digest_at ? new Date(row.digest_at * 1000).toLocaleTimeString().slice(0, 5) : '待发' }}</template>
              </el-table-column>
              <el-table-column prop="requests" label="被要" width="56" />
            </el-table>
          </div>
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

<style scoped>
.digest-box { margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--line) }
.d-pre { white-space: pre-wrap; word-break: break-all; background: var(--el-fill-color-light); padding: 8px 10px; border-radius: 6px; font-size: 12px; margin: 0 0 8px; max-height: 260px; overflow: auto }
</style>
