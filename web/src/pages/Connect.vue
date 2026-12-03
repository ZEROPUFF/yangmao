<!-- 连接与账号：左边机器人、线报来源、推送接口；右边转链（折淘客 + 每个平台单独开关和账号） -->
<script setup>
import { computed, ref } from 'vue'
import Card from '@/components/Card.vue'
import Hint from '@/components/Hint.vue'
import Num from '@/components/Num.vue'
import Opt from '@/components/Opt.vue'
import PageHead from '@/components/PageHead.vue'
import Seg from '@/components/Seg.vue'
import Switch from '@/components/Switch.vue'
import { api } from '@/lib/api.js'
import { randomKey } from '@/lib/format.js'
import { st, toast, ui } from '@/store.js'

const pushExample = computed(() =>
  `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:${ui.value.server.port}/push -Headers @{"X-Push-Key"="${ui.value.server.push_key || '你的密钥'}"} ` +
  `-ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes('{"text":"测试消息"}'))`)
async function copyExample() {
  try { await navigator.clipboard.writeText(pushExample.value); toast('已复制') } catch { toast('复制失败，手动选中复制') }
}

// 每个平台现在能不能转：关了 / 账号没填全 / 可用（密钥看「已设置」标记或本次新填的值）
const c = computed(() => ui.value.convert)
const hasZtk = computed(() => !!(c.value.zhetaoke.appkey || c.value.zhetaoke.appkey_set))
function platformState(on, filled) {
  if (!c.value.enabled) return ['总开关关了', 'info']
  if (!on) return ['已关闭，链接原样发', 'info']
  if (!hasZtk.value) return ['缺折淘客 AppKey', 'warning']
  return filled ? ['可用', 'success'] : ['账号没填全', 'warning']
}
const jdState = computed(() => platformState(c.value.jd.enabled, !!c.value.jd.union_id))
const lp = computed(() => ui.value.convert.taobao.landing)
const tbState = computed(() => platformState(c.value.taobao.enabled, !!(c.value.taobao.sid && c.value.taobao.pid)))
const pddState = computed(() => {
  const p = c.value.pdd
  return platformState(p.enabled, !!(p.app_key && (p.app_secret || p.app_secret_set) && p.pid))
})

const testLink = ref('')
const conv = ref(null)
const converting = ref(false)
async function testConvert() {
  if (!testLink.value.trim()) return
  converting.value = true
  conv.value = null
  const { data } = await api('POST', '/api/test-convert', { link: testLink.value.trim() })
  converting.value = false
  conv.value = data
}
// 整段换成我的
const bulkText = ref('')
const bulk = ref(null)
const bulkBusy = ref(false)
const bulkTab = ref('qq')
async function bulkConvert() {
  bulkBusy.value = true
  bulk.value = null
  const { data } = await api('POST', '/api/convert-text', { text: bulkText.value })
  bulkBusy.value = false
  bulk.value = data.ok === undefined ? { ok: false, error: data.error || '转换失败' } : data
}
async function copyBulk() {
  try { await navigator.clipboard.writeText(bulk.value[bulkTab.value]); toast('已复制') } catch { toast('复制失败，手动选中复制') }
}

const convText = computed(() => {
  const r = conv.value
  if (!r) return ''
  if (r.error) return r.error
  if (r.landing) return '领券落地页：' + r.landing
  if (r.converted) return '推广链接：' + r.converted
  if (r.converted === false) return '口令模式，不输出链接'
  return '没转成（平台关了、账号没填、不是单品，或接口有问题），会保留原链接'
})
</script>

<template>
  <section class="page">
    <PageHead title="连接与账号" desc="机器人、线报来源、推送接口和转链账号" />

    <div class="cols">
      <div class="col">
        <Card title="QQ 机器人">
          <template #actions><el-tag :type="st.ws_online ? 'success' : 'danger'">{{ st.ws_online ? '在线' : '离线' }}</el-tag></template>
          <el-form label-position="top">
            <div class="grid">
              <el-form-item label="AppID"><el-input v-model="ui.qq.app_id" /></el-form-item>
              <el-form-item label="AppSecret">
                <el-input type="password" show-password v-model="ui.qq.app_secret" :placeholder="ui.qq.app_secret_set ? '已设置（留空不修改）' : '未设置'" autocomplete="new-password" />
              </el-form-item>
            </div>
            <el-form-item label="目标群">
              <el-input readonly :model-value="st.group_openid_set ? '已设好，在「群和汇总」页查看和更换' : '未捕获：把机器人拉进群，在群里 @ 它一次'" />
              <div class="hint">改了 AppID / AppSecret 不用重启，下次刷新登录凭证时自动用新的。</div>
            </el-form-item>
          </el-form>
        </Card>

        <Card title="线报来源">
          <Opt title="默认拉取间隔" desc="来源没有单独设置间隔时用这个，最少 10 秒" unit="秒">
            <Num v-model="ui.sources.poll_seconds" :min="10" />
          </Opt>
          <Opt v-for="s in ui.sources.items" :key="s.id" :title="s.name || s.id">
            <template #desc><el-tag size="small" type="info">{{ s.type }}</el-tag> 进度 ID：{{ (st.cursors || {})[s.id] || '还没开始' }}</template>
            <el-input v-model="s.interval" placeholder="默认" style="width:80px" /><span class="hint">秒</span>
            <Switch v-model="s.enabled" />
          </Opt>
        </Card>

        <Card title="推送接口 /push" sub="外部脚本把内容推进来，原样转发到群里">
          <el-form label-position="top">
            <div class="grid three">
              <el-form-item label="推送密钥">
                <el-input v-model="ui.server.push_key" placeholder="留空则拒绝所有推送">
                  <template #append><el-button @click="ui.server.push_key = randomKey()">随机</el-button></template>
                </el-input>
              </el-form-item>
              <el-form-item label="监听地址（改了要重启）">
                <el-input v-model="ui.server.host" />
              </el-form-item>
              <el-form-item label="端口（改了要重启）">
                <Num v-model="ui.server.port" :min="1" :max="65535" width="100%" />
              </el-form-item>
            </div>
            <div class="hint warn" v-if="ui.server.host !== '127.0.0.1'" style="margin:-10px 0 10px">不是 127.0.0.1 时，管理台也会暴露到外网，而且没有登录保护</div>
            <el-form-item style="margin-bottom:0">
              <template #label><span class="lbl-row">调用示例（PowerShell）<el-button link type="primary" @click="copyExample">复制</el-button></span></template>
              <el-input type="textarea" readonly :rows="2" :model-value="pushExample" class="mono" />
            </el-form-item>
          </el-form>
        </Card>
      </div>

      <div class="col">
        <Card title="转链" sub="都走折淘客；每个平台单独开关，关掉的平台链接原样发">
          <template #actions><Switch v-model="ui.convert.enabled" label="总开关" /></template>
          <el-form label-position="top" :disabled="!ui.convert.enabled">
            <el-form-item label="折淘客 AppKey（三个平台共用）">
              <el-input type="password" show-password v-model="ui.convert.zhetaoke.appkey"
                :placeholder="ui.convert.zhetaoke.appkey_set ? '已设置（留空不修改）' : '未设置'" autocomplete="new-password" />
            </el-form-item>
          </el-form>

          <div class="lbl">测试转链（用已保存的账号）</div>
          <div class="row" style="flex-wrap:nowrap;margin:6px 0 12px">
            <el-input v-model="testLink" placeholder="京东 / 淘宝 / 拼多多链接" @keyup.enter="testConvert" />
            <el-button @click="testConvert" :loading="converting">转链</el-button>
          </div>
          <el-alert v-if="conv" :type="conv.error ? 'error' : 'info'" :closable="false" :title="convText" style="margin-bottom:12px">
            <div v-if="conv.extra">{{ conv.extra }}</div>
            <div v-if="conv.commission"><b>佣金 {{ conv.commission }}</b>（只在这里看，不会发到群里）</div>
            <img v-if="conv.image" :src="conv.image" style="max-width:160px;border-radius:8px;margin-top:8px">
          </el-alert>

          <div class="lbl">整段换成我的（贴别人的整条线报，第一行当标题）</div>
          <el-input v-model="bulkText" type="textarea" :rows="5" style="margin:6px 0"
            placeholder="中转短链（1.mlj94.com 这类）会先还原再转；淘宝优先落地页，没有就口令；换不了的链接去掉" />
          <div class="row" style="margin-bottom:10px">
            <el-button type="primary" :loading="bulkBusy" :disabled="!bulkText.trim()" @click="bulkConvert">一键换成我的</el-button>
            <span class="hint" style="margin:0" v-if="bulk && bulk.ok">去掉了 {{ bulk.removed }} 个换不成的链接 / 口令</span>
          </div>
          <template v-if="bulk">
            <el-alert v-if="!bulk.ok" type="warning" :closable="false" :title="bulk.error" style="margin-bottom:10px" />
            <template v-else>
              <el-tabs v-model="bulkTab">
                <el-tab-pane label="QQ 版" name="qq" />
                <el-tab-pane label="微信版" name="wechat" />
              </el-tabs>
              <pre class="bulk-pre">{{ bulk[bulkTab] }}</pre>
              <div class="row" style="margin:6px 0 4px">
                <el-button size="small" @click="copyBulk">复制{{ bulkTab === 'qq' ? ' QQ 版' : '微信版' }}</el-button>
              </div>
              <div class="hint" v-for="l in bulk.links.filter(x => x.commission)" :key="l.original">佣金 {{ l.commission }} · {{ l.url || l.original }}</div>
            </template>
            <details class="hint" v-if="bulk.events && bulk.events.length" style="margin-top:6px">
              <summary>处理过程（{{ bulk.events.length }} 行）</summary>
              <div v-for="(e, i) in bulk.events" :key="i">{{ e }}</div>
            </details>
          </template>

          <el-form label-position="top" :disabled="!ui.convert.enabled">

            <div class="plat">
              <div class="plat-h">
                <b>京东</b><el-tag size="small" :type="jdState[1]">{{ jdState[0] }}</el-tag>
                <span class="grow"></span><Switch v-model="ui.convert.jd.enabled" />
              </div>
              <div class="grid">
                <el-form-item label="京东联盟 unionId"><el-input v-model="ui.convert.jd.union_id" :disabled="!ui.convert.jd.enabled" /></el-form-item>
                <el-form-item label="发送形式">
                  <el-select v-model="ui.convert.jd.with_jkl" :disabled="!ui.convert.jd.enabled">
                    <el-option :value="false" label="只发链接" />
                    <el-option :value="true" label="链接 + 京口令" />
                  </el-select>
                </el-form-item>
              </div>
            </div>

            <div class="plat">
              <div class="plat-h">
                <b>淘宝</b><el-tag size="small" :type="tbState[1]">{{ tbState[0] }}</el-tag>
                <span class="grow"></span><Switch v-model="ui.convert.taobao.enabled" />
              </div>
              <div class="grid three">
                <el-form-item label="SID（导购）"><el-input v-model="ui.convert.taobao.sid" :disabled="!ui.convert.taobao.enabled" /></el-form-item>
                <el-form-item label="PID"><el-input v-model="ui.convert.taobao.pid" :disabled="!ui.convert.taobao.enabled" placeholder="mm_xxx_xxx_xxx" /></el-form-item>
                <el-form-item label="发送形式">
                  <el-select v-model="ui.convert.taobao.link_mode" :disabled="!ui.convert.taobao.enabled">
                    <el-option value="tpwd" label="只发淘口令" />
                    <el-option value="link" label="链接 + 淘口令" />
                  </el-select>
                </el-form-item>
              </div>
              <div class="plat-h" style="margin-top:4px">
                <b style="font-size:13px">领券落地页（可选）</b>
                <Hint placement="left">转链成功后在自己的 Cloudflare Worker 上生成短链接，打开是券面额、券后价、倒计时和「一键复制淘口令」。<br><br>Worker 代码和部署步骤在 <code>tools/landing/</code>。</Hint>
                <span class="grow"></span><Switch v-model="lp.enabled" />
              </div>
              <template v-if="lp.enabled">
                <div class="grid">
                  <el-form-item label="Worker 地址">
                    <el-input v-model="lp.base_url" placeholder="https://quan.你的域名" />
                  </el-form-item>
                  <el-form-item label="密钥（和 Worker 里的 TOKEN 一样）">
                    <el-input type="password" show-password v-model="lp.api_token" autocomplete="new-password"
                      :placeholder="lp.api_token_set ? '已设置（留空不修改）' : '未设置'">
                      <template #append><el-button @click="lp.api_token = randomKey()">随机</el-button></template>
                    </el-input>
                  </el-form-item>
                </div>
                <div class="hint warn" v-if="lp.base_url && !lp.base_url.startsWith('https://')" style="margin:-10px 0 10px">地址要以 https:// 开头</div>
                <Opt title="用在哪" desc="淘宝链接和原帖淘口令优先换成落地页，生成不了再发淘口令。「所有消息」包括线报、汇总取链接、定时推送和选品">
                  <Seg v-model="lp.where" :options="[['reply', '只在 @ 回复'], ['all', '所有消息']]" />
                </Opt>
                <Opt title="落地页下面再附淘口令" desc="默认不附：有落地页就只发链接；打开后链接下面多一行口令，链接被 QQ 拦了也能复制">
                  <Switch v-model="lp.keep_tpwd" />
                </Opt>
              </template>
            </div>

            <div class="plat">
              <div class="plat-h">
                <b>拼多多</b><el-tag size="small" :type="pddState[1]">{{ pddState[0] }}</el-tag>
                <Hint placement="left">PID 要先在多多进宝备案，而且只在一台机器上用；换机器跑要重新备案。<br><br>拼多多没有口令，消息里只有短链。</Hint>
                <span class="grow"></span><Switch v-model="ui.convert.pdd.enabled" />
              </div>
              <div class="grid three">
                <el-form-item label="App Key（client_id）"><el-input v-model="ui.convert.pdd.app_key" :disabled="!ui.convert.pdd.enabled" /></el-form-item>
                <el-form-item label="App Secret">
                  <el-input type="password" show-password v-model="ui.convert.pdd.app_secret" :disabled="!ui.convert.pdd.enabled"
                    :placeholder="ui.convert.pdd.app_secret_set ? '已设置（留空不修改）' : '未设置'" autocomplete="new-password" />
                </el-form-item>
                <el-form-item label="推广位 PID"><el-input v-model="ui.convert.pdd.pid" :disabled="!ui.convert.pdd.enabled" placeholder="12345678_123456789" /></el-form-item>
              </div>
            </div>
          </el-form>
        </Card>
      </div>
    </div>
  </section>
</template>

<style scoped>
.bulk-pre { white-space: pre-wrap; word-break: break-all; background: var(--el-fill-color-light); padding: 8px 10px; border-radius: 6px; font-size: 12px; margin: 0; max-height: 320px; overflow: auto }
</style>
