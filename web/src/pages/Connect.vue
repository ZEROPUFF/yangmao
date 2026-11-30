<script setup>
import { computed, ref } from 'vue'
import Card from '@/components/Card.vue'
import Opt from '@/components/Opt.vue'
import PageHead from '@/components/PageHead.vue'
import Switch from '@/components/Switch.vue'
import { api } from '@/lib/api.js'
import { randomKey } from '@/lib/format.js'
import { st, ui } from '@/store.js'

const pushExample = computed(() =>
  `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:${ui.value.push_port}/push -Headers @{"X-Push-Key"="${ui.value.push_key || '你的密钥'}"} ` +
  `-ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes('{"text":"测试消息"}'))`)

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
const convText = computed(() => {
  const c = conv.value
  if (!c) return ''
  if (c.error) return c.error
  if (c.converted) return '推广链接：' + c.converted
  if (c.converted === false) return '口令模式，不输出链接'
  return '没转成（不是单品，或账号/接口有问题），会保留原链接'
})
</script>

<template>
  <section>
    <PageHead title="连接与账号" desc="机器人、线报来源、推送接口和转链账号" />

    <Card title="QQ 机器人">
      <template #actions><span class="tag" :class="st.ws_online ? 'ok' : 'bad'">{{ st.ws_online ? '在线' : '离线' }}</span></template>
      <div class="grid">
        <div class="field"><label>AppID</label><input type="text" v-model="ui.app_id"></div>
        <div class="field">
          <label>AppSecret</label>
          <input type="password" v-model="ui.app_secret" :placeholder="ui.app_secret_set ? '已设置（留空不修改）' : '未设置'" autocomplete="new-password">
        </div>
        <div class="field">
          <label>目标群</label>
          <input type="text" readonly :value="st.group_openid_set ? '已自动捕获' : '未捕获：把机器人拉进群，在群里 @ 它一次'">
        </div>
      </div>
      <div class="hint">改了 AppID / AppSecret 不用重启，下次刷新登录凭证时自动用新的；机器人在线状态要等重新连接后才会变。</div>
    </Card>

    <Card title="线报来源">
      <Opt title="默认拉取间隔" desc="来源没有单独设置间隔时用这个，最少 10 秒" unit="秒">
        <input type="number" min="10" v-model.number="ui.xianbao_poll_seconds">
      </Opt>
      <Opt v-for="s in ui.sources" :key="s.id" :title="s.name || s.id">
        <template #desc><span class="tag">{{ s.type }}</span> 进度 ID：{{ (st.cursors || {})[s.id] || '还没开始' }}</template>
        <input type="number" min="10" v-model="s.interval" placeholder="默认" style="width:90px"><span class="hint">秒</span>
        <Switch v-model="s.enabled" />
      </Opt>
      <div class="hint">新增或删除来源需要改 config.json 并重启程序，说明见 README。</div>
    </Card>

    <Card title="推送接口 /push" sub="外部脚本把内容推进来，原样转发到群里">
      <div class="grid">
        <div class="field">
          <label>推送密钥</label>
          <div class="row">
            <input type="text" class="grow" v-model="ui.push_key" placeholder="留空则拒绝所有推送">
            <button class="btn ghost sm" @click="ui.push_key = randomKey()">随机生成</button>
          </div>
        </div>
        <div class="field">
          <label>监听地址</label>
          <input type="text" v-model="ui.push_host">
          <div class="hint warn" v-if="ui.push_host !== '127.0.0.1'">不是 127.0.0.1 时，管理台也会暴露到外网，而且没有登录保护</div>
        </div>
        <div class="field">
          <label>端口</label>
          <input type="number" v-model.number="ui.push_port">
          <div class="hint">改地址或端口要重启程序</div>
        </div>
      </div>
      <div class="field">
        <label>调用示例（PowerShell）</label>
        <textarea readonly rows="2" :value="pushExample"></textarea>
      </div>
    </Card>

    <Card title="转链账号（折淘客）">
      <div class="grid">
        <div class="field">
          <label>折淘客 AppKey</label>
          <input type="password" v-model="ui.ztk_appkey" :placeholder="ui.ztk_appkey_set ? '已设置（留空不修改）' : '未设置'" autocomplete="new-password">
        </div>
        <div class="field"><label>淘宝 SID（导购）</label><input type="text" v-model="ui.ztk_sid_tb"></div>
        <div class="field"><label>淘宝 PID</label><input type="text" v-model="ui.tb_pid"></div>
        <div class="field"><label>京东 unionId</label><input type="text" v-model="ui.jd_union_id"></div>
      </div>
      <div class="sep"></div>
      <label class="lbl">测试转链（用已保存的账号）</label>
      <div class="row">
        <input type="text" class="grow" v-model="testLink" placeholder="https://u.jd.com/… 或 https://m.tb.cn/…" @keyup.enter="testConvert">
        <button class="btn ghost" @click="testConvert" :disabled="converting">{{ converting ? '转链中…' : '转链' }}</button>
      </div>
      <div v-if="conv" class="alert info tight">
        <div>{{ convText }}</div>
        <div v-if="conv.extra">{{ conv.extra }}</div>
        <img v-if="conv.image" :src="conv.image" style="max-width:220px;border-radius:8px;margin-top:8px">
      </div>
    </Card>
  </section>
</template>
