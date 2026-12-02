<!-- 微信：线报、汇总、定时推送的微信版文案（纯文字，淘宝发口令），一键复制；可选推到企业微信群机器人 -->
<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { CopyDocument, Promotion, Refresh } from '@element-plus/icons-vue'
import Card from '@/components/Card.vue'
import Hint from '@/components/Hint.vue'
import Num from '@/components/Num.vue'
import Opt from '@/components/Opt.vue'
import PageHead from '@/components/PageHead.vue'
import Switch from '@/components/Switch.vue'
import { api } from '@/lib/api.js'
import { ago } from '@/lib/format.js'
import { st, toast, ui } from '@/store.js'

const props = defineProps({ active: Boolean })
const KIND = { post: ['线报', ''], digest: ['汇总', 'success'], schedule: ['定时推送', 'warning'] }
const MEITUAN = [['1', 'H5 链接'], ['2', 'H5 链接（另一种）'], ['5', '团口令'], ['4', '小程序路径']]
const ELEME = [['ele_word', '闪购 App 口令'], ['tb_word', '淘宝口令'], ['h5', '网页短链']]

const items = ref([])
const loading = ref(false)
async function load() {
  loading.value = true
  const { data, status } = await api('GET', '/api/wechat/outbox?limit=100')
  loading.value = false
  if (status === 200) items.value = data.items
}

async function copy(it) {
  try {
    await navigator.clipboard.writeText(it.text)
  } catch {
    const ta = document.createElement('textarea')
    ta.value = it.text
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    if (!ok) { toast('复制失败，手动选中复制'); return }
  }
  toast('已复制，粘贴到微信群就行')
}

const pushing = ref(null)
async function push(it) {
  pushing.value = it ? it.id : 'test'
  const { data } = await api('POST', '/api/wechat/push', it ? { id: it.id } : {})
  pushing.value = null
  toast(data.ok ? '已推到企业微信' : '没推成：' + (data.error || ''))
  if (it) load()
}

let timer = null
watch(() => props.active, v => {
  clearInterval(timer)
  if (v) { load(); timer = setInterval(() => { if (!document.hidden) load() }, 15000) }
}, { immediate: true })
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <section class="page">
    <PageHead title="微信" desc="线报、汇总、定时推送各出一份微信版文案，复制后发到微信群；填了企业微信群机器人，会同时推到你的企业微信群">
      <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
    </PageHead>

    <div class="cols">
      <div class="col">
        <Card title="设置">
          <template #actions>
            <Hint placement="left">微信没有能直接往普通微信群发消息的官方接口，所以这里只出文案：在下面复制，或者推到企业微信内部群，在手机上长按复制再转发到微信群。<br><br>微信版是纯文字；淘宝一律发淘口令（微信拦淘宝链接和落地页）；京东、拼多多发短链；汇总每条直接带链接。转链、过滤和 QQ 共用，不会多转一遍。改完点底部保存。</Hint>
            <Switch v-model="ui.wechat.enabled" />
          </template>
          <div :class="{ dim: !ui.wechat.enabled }">
            <el-form label-position="top">
              <el-form-item label="企业微信群机器人 webhook（可选；群设置 › 群机器人 › 添加，复制地址）">
                <el-input type="password" show-password v-model="ui.wechat.webhook" autocomplete="new-password"
                  :placeholder="ui.wechat.webhook_set ? '已设置（留空不修改）' : 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…'">
                  <template #append><el-button :loading="pushing === 'test'" :disabled="!ui.wechat.webhook_set && !ui.wechat.webhook" @click="push(null)">测试</el-button></template>
                </el-input>
                <div class="hint">「测试」用已保存的地址；新填的先保存再测</div>
              </el-form-item>
            </el-form>
            <Opt title="马上发的线报" desc="实时模式下的每条、汇总模式下的急单">
              <Switch v-model="ui.wechat.posts" />
            </Opt>
            <Opt title="汇总" desc="QQ 发汇总时出一份微信版，每条直接带链接 / 口令，按价格从低到高">
              <Switch v-model="ui.wechat.digest" />
            </Opt>
            <Opt title="汇总最多列几条" desc="每条都要转链，列太多会慢，群里也看不过来" unit="条">
              <Num v-model="ui.wechat.digest_max" :min="1" :max="30" />
            </Opt>
            <Opt title="定时推送" desc="每段每天一份；在「定时推送」页点「立即发一次」也会出一份">
              <Switch v-model="ui.wechat.schedule" />
            </Opt>
            <Opt title="美团入口在微信里发什么" desc="H5 链接一般能直接点；小程序路径要实测能不能点">
              <el-select v-model="ui.wechat.meituan_link_type" style="width:170px">
                <el-option v-for="[v, n] in MEITUAN" :key="v" :value="v" :label="n" />
              </el-select>
            </Opt>
            <Opt title="饿了么入口在微信里发什么" desc="闪购 App 口令复制后打开淘宝闪购（饿了么）；也可以发淘宝口令">
              <el-select v-model="ui.wechat.eleme_link_type" style="width:170px">
                <el-option v-for="[v, n] in ELEME" :key="v" :value="v" :label="n" />
              </el-select>
            </Opt>
          </div>
        </Card>
      </div>

      <div class="col">
        <Card title="微信版文案" :sub="items.length + ' 条（保留 7 天）'">
          <el-empty v-if="!items.length" :image-size="50"
            :description="ui.wechat.enabled ? '还没有：有线报发出、发汇总或定时推送时会出现在这里' : '先打开左边的开关并保存'" />
          <div class="wx" v-for="it in items" :key="it.id">
            <div class="wx-h">
              <el-tag size="small" :type="(KIND[it.kind] || ['', ''])[1]">{{ (KIND[it.kind] || [it.kind])[0] }}</el-tag>
              <b class="wx-t" :title="it.title">{{ it.title }}</b>
              <span class="hint" style="margin:0">{{ ago(it.created_at, st.now) }}</span>
              <el-tag size="small" effect="plain" v-if="it.push" :type="it.push === 'ok' ? 'success' : 'danger'" :title="it.push">
                {{ it.push === 'ok' ? '已推企业微信' : '推送失败' }}</el-tag>
              <span class="grow"></span>
              <el-button size="small" type="primary" :icon="CopyDocument" @click="copy(it)">复制</el-button>
              <el-button size="small" :icon="Promotion" :loading="pushing === it.id" :disabled="!ui.wechat.webhook_set" @click="push(it)">推送</el-button>
            </div>
            <pre class="wx-pre">{{ it.text }}</pre>
          </div>
        </Card>
      </div>
    </div>
  </section>
</template>

<style scoped>
.wx { padding: 10px 0; border-top: 1px solid var(--line) }
.wx-h { display: flex; align-items: center; gap: 8px; margin-bottom: 6px }
.wx-t { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 260px; font-size: 13px }
.wx-pre { white-space: pre-wrap; word-break: break-all; background: var(--el-fill-color-light); padding: 8px 10px; border-radius: 6px; font-size: 12px; margin: 0; max-height: 220px; overflow: auto }
.grow { flex: 1 }
</style>
