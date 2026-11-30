<!-- 连接与账号：左边机器人和线报来源，右边推送接口和转链账号，一屏放下 -->
<script setup>
import { computed, ref } from 'vue'
import Card from '@/components/Card.vue'
import Num from '@/components/Num.vue'
import Opt from '@/components/Opt.vue'
import PageHead from '@/components/PageHead.vue'
import Switch from '@/components/Switch.vue'
import { api } from '@/lib/api.js'
import { randomKey } from '@/lib/format.js'
import { st, toast, ui } from '@/store.js'

const pushExample = computed(() =>
  `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:${ui.value.push_port}/push -Headers @{"X-Push-Key"="${ui.value.push_key || '你的密钥'}"} ` +
  `-ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes('{"text":"测试消息"}'))`)
async function copyExample() {
  try { await navigator.clipboard.writeText(pushExample.value); toast('已复制') } catch { toast('复制失败，手动选中复制') }
}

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
  <section class="page">
    <PageHead title="连接与账号" desc="机器人、线报来源、推送接口和转链账号" />

    <div class="cols">
      <div class="col">
        <Card title="QQ 机器人">
          <template #actions><el-tag :type="st.ws_online ? 'success' : 'danger'">{{ st.ws_online ? '在线' : '离线' }}</el-tag></template>
          <el-form label-position="top">
            <div class="grid">
              <el-form-item label="AppID"><el-input v-model="ui.app_id" /></el-form-item>
              <el-form-item label="AppSecret">
                <el-input type="password" show-password v-model="ui.app_secret" :placeholder="ui.app_secret_set ? '已设置（留空不修改）' : '未设置'" autocomplete="new-password" />
              </el-form-item>
            </div>
            <el-form-item label="目标群">
              <el-input readonly :model-value="st.group_openid_set ? '已自动捕获' : '未捕获：把机器人拉进群，在群里 @ 它一次'" />
            </el-form-item>
          </el-form>
          <div class="hint">改了 AppID / AppSecret 不用重启，下次刷新登录凭证时自动用新的；机器人在线状态要等重新连接后才会变。</div>
        </Card>

        <Card title="线报来源">
          <Opt title="默认拉取间隔" desc="来源没有单独设置间隔时用这个，最少 10 秒" unit="秒">
            <Num v-model="ui.xianbao_poll_seconds" :min="10" />
          </Opt>
          <Opt v-for="s in ui.sources" :key="s.id" :title="s.name || s.id">
            <template #desc><el-tag size="small" type="info">{{ s.type }}</el-tag> 进度 ID：{{ (st.cursors || {})[s.id] || '还没开始' }}</template>
            <el-input v-model="s.interval" placeholder="默认" style="width:80px" /><span class="hint">秒</span>
            <Switch v-model="s.enabled" />
          </Opt>
          <div class="hint" style="margin-top:8px">新增或删除来源需要改 config.json 并重启程序，说明见 README。</div>
        </Card>
      </div>

      <div class="col">
        <Card title="推送接口 /push" sub="外部脚本把内容推进来，原样转发到群里">
          <el-form label-position="top">
            <el-form-item label="推送密钥">
              <div class="row" style="width:100%;flex-wrap:nowrap">
                <el-input v-model="ui.push_key" placeholder="留空则拒绝所有推送" />
                <el-button @click="ui.push_key = randomKey()">随机生成</el-button>
              </div>
            </el-form-item>
            <div class="grid">
              <el-form-item label="监听地址">
                <el-input v-model="ui.push_host" />
                <div class="hint warn" v-if="ui.push_host !== '127.0.0.1'">不是 127.0.0.1 时，管理台也会暴露到外网，而且没有登录保护</div>
              </el-form-item>
              <el-form-item label="端口（改地址或端口要重启程序）">
                <Num v-model="ui.push_port" :min="1" :max="65535" width="100%" />
              </el-form-item>
            </div>
            <el-form-item>
              <template #label><span class="lbl-row">调用示例（PowerShell）<el-button link type="primary" @click="copyExample">复制</el-button></span></template>
              <el-input type="textarea" readonly :rows="3" :model-value="pushExample" class="mono" />
            </el-form-item>
          </el-form>
        </Card>

        <Card title="转链账号（折淘客）">
          <el-form label-position="top">
            <div class="grid">
              <el-form-item label="折淘客 AppKey">
                <el-input type="password" show-password v-model="ui.ztk_appkey" :placeholder="ui.ztk_appkey_set ? '已设置（留空不修改）' : '未设置'" autocomplete="new-password" />
              </el-form-item>
              <el-form-item label="淘宝 SID（导购）"><el-input v-model="ui.ztk_sid_tb" /></el-form-item>
              <el-form-item label="淘宝 PID"><el-input v-model="ui.tb_pid" /></el-form-item>
              <el-form-item label="京东 unionId"><el-input v-model="ui.jd_union_id" /></el-form-item>
            </div>
            <el-form-item label="测试转链（用已保存的账号）">
              <div class="row" style="width:100%;flex-wrap:nowrap">
                <el-input v-model="testLink" placeholder="https://u.jd.com/… 或 https://m.tb.cn/…" @keyup.enter="testConvert" />
                <el-button @click="testConvert" :loading="converting">转链</el-button>
              </div>
            </el-form-item>
          </el-form>
          <el-alert v-if="conv" :type="conv.error ? 'error' : 'info'" :closable="false" :title="convText">
            <div v-if="conv.extra">{{ conv.extra }}</div>
            <img v-if="conv.image" :src="conv.image" style="max-width:200px;border-radius:8px;margin-top:8px">
          </el-alert>
        </Card>
      </div>
    </div>
  </section>
</template>
