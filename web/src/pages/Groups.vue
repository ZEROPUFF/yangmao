<!-- 群和汇总：机器人见过的群各自做什么（发线报 / 聊天群 / 不用），以及汇总模式的设置 -->
<script setup>
import { reactive, ref, watch } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import Card from '@/components/Card.vue'
import Num from '@/components/Num.vue'
import Opt from '@/components/Opt.vue'
import PageHead from '@/components/PageHead.vue'
import Seg from '@/components/Seg.vue'
import { api } from '@/lib/api.js'
import { ago } from '@/lib/format.js'
import { ask, loadStatus, st, toast, ui } from '@/store.js'

const props = defineProps({ active: Boolean })

// ---- 群 ----
const groups = ref([])
const ROLE = { target: '发报群', full: '直发群', chat: '聊天群', none: '不用' }
async function loadGroups() {
  const { data, status } = await api('GET', '/api/groups')
  if (status === 200) groups.value = data.groups
}
async function setRole(g, role) {
  if (role === g.role) return
  if (role === 'target' && !(await ask({
    title: '换发报群', okText: '换',
    message: '以后汇总、急单和定时推送都发到这个群。原来的发报群会变成「不用」，需要的话再把它设成聊天群或直发群。',
  }))) { loadGroups(); return }
  if (role === 'full' && !(await ask({
    title: '设成直发群', okText: '设成直发群',
    message: '以后每条通过过滤的线报都会马上单条发到这个群（带链接和口令），不进汇总；汇总、急单、定时推送不发这里。' +
      '群主要先在 QQ 群设置 › 机器人 里打开主动推送消息，不然会发送失败。',
  }))) { loadGroups(); return }
  const { data } = await api('POST', '/api/groups/role', { openid: g.openid, role })
  toast(data.ok ? '已设为' + ROLE[role] : '没改成：' + (data.error || ''))
  loadGroups()   // 保存整份配置时后端不动群的设置，所以不用重新读配置（页面上没保存的修改也不会丢）
  loadStatus()
}

// ---- 汇总 ----
const dg = reactive({ pending: 0, preview: '', recent: [] })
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

const reload = () => { loadGroups(); loadDigest() }
watch(() => props.active, v => { if (v) reload() }, { immediate: true })
</script>

<template>
  <section class="page">
    <PageHead title="群和汇总" desc="机器人在哪个群发线报、在哪个群回复 @；以及汇总模式怎么发">
      <el-button :icon="Refresh" @click="reload">刷新</el-button>
    </PageHead>

    <div class="cols">
      <div class="col">
        <Card title="群" sub="QQ 只给一串编号，看不出群名；靠「最近 @ 机器人的内容」认是哪个群">
          <div class="hint" style="margin:0 0 10px">
            发报群：线报（实时或汇总）、急单、定时推送都发到这里，同一时间只有一个。
            直发群：每条通过过滤的线报马上单条发（带链接、口令），不进汇总，急单和定时推送不发这里；可以有好几个，群主要开主动推送消息。
            聊天群：群友 @机器人 发编号取链接，线报不往这里发。不用：既不发也不回复。
            新拉进的群会自动记成聊天群，要发东西得在这里设好。
          </div>
          <el-empty v-if="!groups.length" description="还没见过任何群：把机器人拉进群，在群里 @ 它一次" :image-size="50" />
          <div class="grp" v-for="g in groups" :key="g.openid">
            <div class="grp-h">
              <Seg :model-value="g.role" :options="[['target', '发报群'], ['full', '直发群'], ['chat', '聊天群'], ['none', '不用']]"
                @update:model-value="r => setRole(g, r)" />
              <code class="gid" :title="g.openid">{{ g.openid.slice(0, 12) }}…</code>
              <el-tag size="small" type="info" v-if="g.role === 'target' || g.role === 'full'">今天直接发了 {{ g.sent_today }} 条线报</el-tag>
            </div>
            <div class="hint">
              <template v-if="g.last_text_at">最近有人 @：「{{ g.last_text || '（空）' }}」{{ ago(g.last_text_at, st.now) }}；</template>
              <template v-if="g.last_at">最近事件 {{ g.last_event }} {{ ago(g.last_at, st.now) }}，共 {{ g.events }} 次</template>
              <template v-else>升级前捕获的，还没记录过事件；在这个群 @ 一次机器人就能看到</template>
            </div>
          </div>
          <div class="hint warn" style="margin-top:10px">
            发线报的群报「主动消息失败，无权限」：先在这里确认发线报的是不是那个群（在那个群 @ 一次机器人，看上面哪一行的内容变了）；
            群没错的话，可能是 QQ 开放平台限制了这个机器人的主动消息；被动回复（群友 @ 后回复）不受影响。
          </div>
        </Card>
      </div>

      <div class="col">
        <Card title="汇总模式">
          <template #actions><Seg v-model="ui.send.mode" :options="[['realtime', '实时'], ['digest', '汇总']]" /></template>
          <div class="hint" style="margin:0 0 6px">
            <template v-if="ui.send.mode === 'digest'">不急的线报先攒着，定时发一条汇总（编号、标题、价格，按类别分组）；群友在聊天群 @机器人 发编号，这时才转链并回复步骤和链接。时效性强的照样马上发。改完点底部保存</template>
            <template v-else>现在是实时：每条线报单独发、马上转链。切到「汇总」再保存就生效</template>
          </div>
          <div :class="{ dim: ui.send.mode !== 'digest' }">
            <Opt title="多久发一次" desc="按整点对齐，30 分钟就是每个 :00 和 :30；没新线报就不发" unit="分钟">
              <Num v-model="ui.send.digest.interval_minutes" :min="5" :max="240" />
            </Opt>
            <Opt title="一条最多列几条" desc="多出来的写「还有 N 条」，编号照样能取" unit="条">
              <Num v-model="ui.send.digest.max_lines" :min="5" :max="200" />
            </Opt>
            <Opt title="编号有效时间" desc="编号每天 0 点从 A01 重新开始" unit="小时">
              <Num v-model="ui.send.digest.keep_hours" :min="1" :max="72" />
            </Opt>
            <el-form label-position="top" style="margin-top:8px">
              <el-form-item label="这些类别直接实时发（商品大类，逗号分隔）">
                <el-input v-model="ui._urgentCats" placeholder="羊毛福利" />
              </el-form-item>
              <el-form-item label="标题里有这些词也直接实时发（逗号分隔）">
                <el-input v-model="ui._urgentKw" />
              </el-form-item>
              <el-form-item label="汇总最后一行（{code} 换成这一批的第一个编号）">
                <el-input v-model="ui.send.digest.footer" />
              </el-form-item>
            </el-form>
          </div>
        </Card>

        <Card title="攒着还没发的" :sub="dg.pending + ' 条'">
          <template #actions>
            <el-button size="small" type="primary" :disabled="!dg.pending" :loading="sendingDigest" @click="sendDigestNow">立即发一次汇总</el-button>
          </template>
          <pre class="d-pre" v-if="dg.preview">{{ dg.preview }}</pre>
          <div class="hint" v-else>现在没有攒着的线报</div>
          <el-table v-if="dg.recent.length" :data="dg.recent" size="small" stripe max-height="280px" style="margin-top:8px">
            <el-table-column prop="code" label="编号" width="64" />
            <el-table-column prop="title" label="标题" min-width="200" show-overflow-tooltip />
            <el-table-column label="类别" width="120" show-overflow-tooltip>
              <template #default="{ row }">{{ row.goods_sub || row.goods_main }}</template>
            </el-table-column>
            <el-table-column label="汇总" width="64">
              <template #default="{ row }">{{ row.digest_at ? new Date(row.digest_at * 1000).toLocaleTimeString().slice(0, 5) : '待发' }}</template>
            </el-table-column>
            <el-table-column prop="requests" label="被要" width="52" />
          </el-table>
        </Card>
      </div>
    </div>
  </section>
</template>

<style scoped>
.grp { padding: 10px 0; border-top: 1px solid var(--line) }
.grp-h { display: flex; align-items: center; gap: 10px; margin-bottom: 4px }
.gid { font-size: 12px; color: var(--muted) }
.d-pre { white-space: pre-wrap; word-break: break-all; background: var(--el-fill-color-light); padding: 8px 10px; border-radius: 6px; font-size: 12px; margin: 0; max-height: 260px; overflow: auto }
</style>
