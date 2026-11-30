<!-- 规则页：左边规则列表（排序、开关），右边编辑选中的那条；「试一试」在右侧抽屉里 -->
<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, Plus } from '@element-plus/icons-vue'
import PageHead from '@/components/PageHead.vue'
import Switch from '@/components/Switch.vue'
import RuleEditor from './rules/RuleEditor.vue'
import { api } from '@/lib/api.js'
import { shortReason } from '@/lib/format.js'
import { fromUI, newRule, splitList } from '@/lib/settings.js'
import { allCategories, ask, ruleIndex, toast, ui } from '@/store.js'

const rules = computed(() => ui.value.rules)
const cur = computed(() => rules.value[ruleIndex.value] || null)
// 删到最后一条、或者撤销修改后条数变少时，选中项不能越界
watch(() => rules.value.length, n => { if (ruleIndex.value >= n) ruleIndex.value = Math.max(0, n - 1) }, { immediate: true })

function summary(r) {
  const parts = []
  const kw = splitList(r._kw)
  parts.push((r.match.scope === 'title' ? '标题' : '标题或正文') +
    (kw.length ? '含 ' + kw.slice(0, 3).join('/') + (kw.length > 3 ? ' 等 ' + kw.length + ' 个词' : '') : '不限关键词'))
  if (r.match.categories.length) parts.push('只要 ' + r.match.categories.join('/'))
  if (r.match.exclude_categories.length) parts.push('排除 ' + r.match.exclude_categories.join('/'))
  if (r._price !== '') parts.push('≤' + r._price + ' 元')
  if (r.ai_review.enabled) parts.push('AI 审核')
  return parts.join(' · ')
}

function add() {
  rules.value.push(newRule())
  ruleIndex.value = rules.value.length - 1
}
async function remove(i) {
  const ok = await ask({
    title: '删除规则', message: '删除规则「' + (rules.value[i].name || '未命名') + '」？点底部「保存」后才真正生效，保存前可以撤销。',
    okText: '删除', danger: true,
  })
  if (!ok) return
  rules.value.splice(i, 1)
  if (ruleIndex.value > i || ruleIndex.value >= rules.value.length) ruleIndex.value = Math.max(0, ruleIndex.value - 1)
  toast('已删除，记得保存')
}
function move(i, d) {
  const j = i + d
  const [x] = rules.value.splice(i, 1)
  rules.value.splice(j, 0, x)
  if (ruleIndex.value === i) ruleIndex.value = j
  else if (ruleIndex.value === j) ruleIndex.value = i
}

const trialOpen = ref(false)
const trial = reactive({ title: '', text: '', category: '', result: null, busy: false })
async function testRule() {
  if (!trial.title.trim()) { toast('先填标题'); return }
  trial.busy = true
  trial.result = null
  const { data } = await api('POST', '/api/test-rule', {
    title: trial.title, text: trial.text, category: trial.category, settings: fromUI(ui.value),
  })
  trial.busy = false
  trial.result = data.ok ? data : { passed: false, label: '无法测试', error: data.error }
}
</script>

<template>
  <section class="page">
    <PageHead title="规则">
      <template #desc>每条新线报从上往下逐条比对，<b>第一条命中的规则生效</b>，都不命中就不发。</template>
      <el-button @click="trialOpen = true">试一试</el-button>
      <el-button type="primary" :icon="Plus" @click="add">新增规则</el-button>
    </PageHead>

    <div class="split">
      <div class="pane list card">
        <div class="list-h">共 {{ rules.length }} 条，按顺序比对</div>
        <div class="rlist">
          <div v-for="(r, i) in rules" :key="r._id" class="ritem" :class="{ on: i === ruleIndex, off: !r.enabled }"
            @click="ruleIndex = i">
            <span class="no">{{ i + 1 }}</span>
            <div class="ri-main">
              <div class="nm">{{ r.name || '（未命名）' }}</div>
              <div class="sm" :title="summary(r)">{{ summary(r) }}</div>
            </div>
            <div class="ri-act">
              <el-button link :icon="ArrowUp" title="上移" :disabled="i === 0" @click.stop="move(i, -1)" />
              <el-button link :icon="ArrowDown" title="下移" :disabled="i === rules.length - 1" @click.stop="move(i, 1)" />
            </div>
            <Switch v-model="r.enabled" />
          </div>
          <el-empty v-if="!rules.length" description="还没有规则，所有线报都不会发送" :image-size="70" />
        </div>
      </div>

      <div class="pane edit">
        <RuleEditor v-if="cur" :key="cur._id" :rule="cur" :index="ruleIndex" @remove="remove(ruleIndex)" />
        <div v-else class="card fill"><el-empty description="点右上角「新增规则」" /></div>
      </div>
    </div>

    <el-drawer v-model="trialOpen" title="试一试" size="460px">
      <p class="hint" style="margin-top:0">手写一条线报，看会命中哪条规则、AI 怎么判断。用的是页面上还没保存的规则；不会去重、转链和发送。</p>
      <el-form label-position="top">
        <el-form-item label="标题"><el-input v-model="trial.title" placeholder="例如：云闪付20红包" @keyup.enter="testRule" /></el-form-item>
        <el-form-item label="分类">
          <el-select v-model="trial.category" placeholder="（不填）" clearable :value-on-clear="''">
            <el-option v-for="c in allCategories" :key="c" :label="c" :value="c" />
          </el-select>
        </el-form-item>
        <el-form-item label="正文"><el-input type="textarea" v-model="trial.text" :rows="6" placeholder="可以不填" /></el-form-item>
      </el-form>
      <el-button type="primary" @click="testRule" :loading="trial.busy">试一试</el-button>
      <el-alert v-if="trial.result" style="margin-top:14px" :type="trial.result.passed ? 'success' : 'warning'" :closable="false"
        :title="trial.result.label + (trial.result.rule ? '　命中规则「' + trial.result.rule + '」' : '')">
        <div v-if="trial.result.reason">{{ shortReason(trial.result.reason) }}</div>
        <div v-if="trial.result.detail">AI：{{ trial.result.detail }}</div>
        <div v-if="trial.result.error">{{ trial.result.error }}</div>
      </el-alert>
    </el-drawer>
  </section>
</template>
