<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ago } from './lib/format.js'
import { errorText } from './lib/settings.js'
import { dirty, loadSettings, loadStatus, resetUI, save, saveErrors, saving, st, toastMsg, ui, warnings } from './store.js'
import Home from './pages/Home.vue'
import Rules from './pages/Rules.vue'
import Ai from './pages/Ai.vue'
import Process from './pages/Process.vue'
import Connect from './pages/Connect.vue'
import Logs from './pages/Logs.vue'

const tabs = [
  { id: 'home', name: '概览', comp: Home },
  { id: 'rules', name: '规则', comp: Rules },
  { id: 'ai', name: 'AI', comp: Ai },
  { id: 'process', name: '消息处理', comp: Process },
  { id: 'connect', name: '连接与账号', comp: Connect },
  { id: 'logs', name: '日志', comp: Logs },
]

// 地址栏 #页面，#rules/2 表示打开规则页并展开第 2 条
const [hashTab, hashArg] = location.hash.slice(1).split('/')
const tab = ref(tabs.some(t => t.id === hashTab) ? hashTab : 'home')
watch(tab, v => { location.hash = v })
const loadError = ref('')

async function onSave() {
  const goto = await save()
  if (goto) tab.value = goto
}

function beforeUnload(e) {
  if (dirty.value) { e.preventDefault(); e.returnValue = '' }
}

let timer = null
onMounted(async () => {
  window.addEventListener('beforeunload', beforeUnload)
  const [ok] = await Promise.all([loadSettings(), loadStatus()])
  if (!ok) loadError.value = '读取配置失败，检查转发程序是否在运行'
  if (ok && tab.value === 'rules' && hashArg && ui.value.rules[Number(hashArg) - 1]) ui.value.rules[Number(hashArg) - 1]._open = true
  timer = setInterval(() => { if (!document.hidden) loadStatus() }, 5000)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  window.removeEventListener('beforeunload', beforeUnload)
})
</script>

<template>
  <div class="layout">
    <aside class="side">
      <div class="brand">
        <div class="logo">报</div>
        <div><b>线报小助手</b><small>QQ 群转发管理台</small></div>
      </div>
      <nav class="nav">
        <button v-for="t in tabs" :key="t.id" :class="{ on: tab === t.id }" @click="tab = t.id">
          <span>{{ t.name }}</span>
          <span class="badge" v-if="t.id === 'home' && warnings.length">{{ warnings.length }}</span>
        </button>
      </nav>
      <div class="side-foot">
        <div><span class="dot" :class="st.ws_online ? 'ok' : 'bad'"></span>机器人{{ st.ws_online ? '在线' : '离线' }}</div>
        <div><span class="dot" :class="st.group_openid_set ? 'ok' : 'bad'"></span>目标群{{ st.group_openid_set ? '已捕获' : '未捕获' }}</div>
        <div><span class="dot"></span>上次拉取 {{ ago(st.last_poll_at, st.now) }}</div>
      </div>
    </aside>

    <main>
      <div class="wrap">
        <div v-if="loadError" class="alert bad">{{ loadError }}</div>
        <div v-else-if="!ui" class="loading">加载中…</div>
        <template v-else>
          <!-- 所有页面都保持挂载（v-show），切换页面时编辑中的内容和展开状态都在 -->
          <component v-for="t in tabs" :key="t.id" :is="t.comp" v-show="tab === t.id" :active="tab === t.id" />
        </template>
      </div>
    </main>
  </div>

  <div class="savebar" v-if="ui && (dirty || saveErrors.length)">
    <div class="msg">
      <template v-if="saveErrors.length">
        <b style="color:var(--bad)">保存失败：</b>
        <span v-for="e in saveErrors" :key="e.loc + e.msg">{{ errorText(e) }}；</span>
      </template>
      <template v-else>有未保存的修改</template>
    </div>
    <button class="btn ghost" @click="resetUI">撤销修改</button>
    <button class="btn" @click="onSave" :disabled="saving || !dirty">{{ saving ? '保存中…' : '保存' }}</button>
  </div>

  <Transition name="fade">
    <div class="toast" v-if="toastMsg">{{ toastMsg }}</div>
  </Transition>
</template>
