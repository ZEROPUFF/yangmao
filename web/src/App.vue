<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { AlarmClock, ChatDotRound, ChatLineSquare, Coin, Connection, Cpu, DataAnalysis, Document, Expand, Filter, Fold, Odometer, Operation, Picture } from '@element-plus/icons-vue'
import { ago } from './lib/format.js'
import { errorText } from './lib/settings.js'
import { dirty, loadSettings, loadStatus, resetUI, ruleIndex, save, saveErrors, saving, st, ui, warnings } from './store.js'
import Home from './pages/Home.vue'
import Rules from './pages/Rules.vue'
import Ai from './pages/Ai.vue'
import Process from './pages/Process.vue'
import Connect from './pages/Connect.vue'
import Logs from './pages/Logs.vue'
import Data from './pages/Data.vue'
import Shots from './pages/Shots.vue'
import Stats from './pages/Stats.vue'
import Groups from './pages/Groups.vue'
import Schedule from './pages/Schedule.vue'
import Wechat from './pages/Wechat.vue'

// 菜单分三组：看运行情况的、改设置的、额外工具
const sections = [
  { name: '运行', tabs: [
    { id: 'home', name: '概览', comp: Home, icon: Odometer },
    { id: 'stats', name: '统计', comp: Stats, icon: DataAnalysis },
    { id: 'logs', name: '日志', comp: Logs, icon: Document },
    { id: 'data', name: '数据', comp: Data, icon: Coin },
  ] },
  { name: '发送', tabs: [
    { id: 'groups', name: 'QQ', comp: Groups, icon: ChatDotRound },
    { id: 'wechat', name: '微信', comp: Wechat, icon: ChatLineSquare },
  ] },
  { name: '设置', tabs: [
    { id: 'rules', name: '规则', comp: Rules, icon: Filter },
    { id: 'process', name: '消息处理', comp: Process, icon: Operation },
    { id: 'schedule', name: '定时推送', comp: Schedule, icon: AlarmClock },
    { id: 'ai', name: 'AI', comp: Ai, icon: Cpu },
    { id: 'connect', name: '连接与账号', comp: Connect, icon: Connection },
  ] },
  { name: '工具', tabs: [
    { id: 'shots', name: '找图', comp: Shots, icon: Picture },
  ] },
]
const tabs = sections.flatMap(s => s.tabs)

// 地址栏 #页面，#rules/2 表示打开规则页并选中第 2 条
const [hashTab, hashArg] = location.hash.slice(1).split('/')
const tab = ref(tabs.some(t => t.id === hashTab) ? hashTab : 'home')
if (hashTab === 'rules' && Number(hashArg) > 0) ruleIndex.value = Number(hashArg) - 1
watch(tab, v => { location.hash = v })
const loadError = ref('')

// 面包屑：当前页属于哪一组、叫什么
const crumb = computed(() => {
  const sec = sections.find(s => s.tabs.some(t => t.id === tab.value))
  const t = tabs.find(t => t.id === tab.value)
  return { sec: sec ? sec.name : '', name: t ? t.name : '' }
})

// 侧栏收起，记住选择
const collapsed = ref(localStorage.getItem('nav-collapsed') === '1')
watch(collapsed, v => localStorage.setItem('nav-collapsed', v ? '1' : '0'))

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
  timer = setInterval(() => { if (!document.hidden) loadStatus() }, 5000)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  window.removeEventListener('beforeunload', beforeUnload)
})
</script>

<template>
  <el-config-provider :locale="zhCn">
    <div class="layout">
      <aside class="side" :class="{ collapsed }">
        <div class="brand">
          <div class="logo">报</div>
          <div class="brand-t"><b>线报小助手</b><small>QQ 群转发管理台</small></div>
          <el-tooltip :content="collapsed ? '展开菜单' : '收起菜单'" placement="right">
            <button class="collapse-btn" @click="collapsed = !collapsed"><el-icon><Expand v-if="collapsed" /><Fold v-else /></el-icon></button>
          </el-tooltip>
        </div>
        <nav class="nav">
          <template v-for="sec in sections" :key="sec.name">
            <div class="nav-sec">{{ sec.name }}</div>
            <el-tooltip v-for="t in sec.tabs" :key="t.id" :content="t.name" placement="right" :disabled="!collapsed">
              <button :class="{ on: tab === t.id }" @click="tab = t.id">
                <el-icon class="nav-ico"><component :is="t.icon" /></el-icon>
                <span class="nav-name">{{ t.name }}</span>
                <span class="badge" v-if="t.id === 'home' && warnings.length">{{ warnings.length }}</span>
                <span class="tag" v-if="t.id === 'groups' && ui && ui.send.mode === 'digest'">汇总</span>
                <span class="tag" v-if="t.id === 'schedule' && ui && ui.schedule.enabled">开</span>
                <span class="tag" v-if="t.id === 'wechat' && ui && ui.wechat.enabled">开</span>
              </button>
            </el-tooltip>
          </template>
        </nav>
        <div class="side-foot" v-if="!collapsed">
          <div><span class="dot" :class="st.ws_online ? 'ok' : 'bad'"></span>机器人{{ st.ws_online ? '在线' : '离线' }}</div>
          <div><span class="dot" :class="st.group_openid_set ? 'ok' : 'bad'"></span>发线报的群{{ st.group_openid_set ? '已设' : '未捕获' }}</div>
          <div><span class="dot"></span>上次拉取 {{ ago(st.last_poll_at, st.now) }}</div>
        </div>
        <div class="side-foot dots-only" v-else>
          <span class="dot" :class="st.ws_online ? 'ok' : 'bad'" :title="'机器人' + (st.ws_online ? '在线' : '离线')"></span>
          <span class="dot" :class="st.group_openid_set ? 'ok' : 'bad'" :title="'发线报的群' + (st.group_openid_set ? '已设' : '未捕获')"></span>
        </div>
      </aside>

      <!-- 主区域占满一屏，长内容在各页面自己的区域里滚；保存条在底部，不盖住内容 -->
      <main>
        <div class="crumb-bar">
          <el-breadcrumb separator="/">
            <el-breadcrumb-item>{{ crumb.sec }}</el-breadcrumb-item>
            <el-breadcrumb-item><b>{{ crumb.name }}</b></el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="wrap">
          <el-alert v-if="loadError" type="error" :title="loadError" :closable="false" show-icon />
          <div v-else-if="!ui" class="loading">加载中…</div>
          <template v-else>
            <!-- 所有页面都保持挂载（v-show），切换页面时编辑中的内容和选中状态都在 -->
            <component v-for="t in tabs" :key="t.id" :is="t.comp" v-show="tab === t.id" :active="tab === t.id" />
          </template>
        </div>

        <div class="savebar" v-if="ui && (dirty || saveErrors.length)">
          <div class="msg">
            <span class="dot" :class="saveErrors.length ? 'bad' : 'warn'"></span>
            <template v-if="saveErrors.length">
              <b style="color:var(--bad)">保存失败：</b>
              <span v-for="e in saveErrors" :key="e.loc + e.msg">{{ errorText(e) }}；</span>
            </template>
            <template v-else>有未保存的修改</template>
          </div>
          <el-button @click="resetUI">撤销修改</el-button>
          <el-button type="primary" @click="onSave" :loading="saving" :disabled="!dirty">保存</el-button>
        </div>
      </main>
    </div>
  </el-config-provider>
</template>
