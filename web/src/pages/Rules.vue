<script setup>
import { reactive } from 'vue'
import Card from '@/components/Card.vue'
import PageHead from '@/components/PageHead.vue'
import RuleCard from './rules/RuleCard.vue'
import { api } from '@/lib/api.js'
import { shortReason } from '@/lib/format.js'
import { fromUI, newRule } from '@/lib/settings.js'
import { allCategories, toast, ui } from '@/store.js'

function remove(i) {
  if (confirm('删除规则「' + ui.value.rules[i].name + '」？保存后生效。')) ui.value.rules.splice(i, 1)
}
function move(i, d) {
  const a = ui.value.rules
  const [x] = a.splice(i, 1)
  a.splice(i + d, 0, x)
}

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
  <section>
    <PageHead title="规则">
      <template #desc>每条新线报从上往下逐条比对，<b>第一条命中的规则生效</b>，都不命中就不发。</template>
      <button class="btn" @click="ui.rules.push(newRule())">新增规则</button>
    </PageHead>

    <div v-if="!ui.rules.length" class="card"><div class="empty">还没有规则，所有线报都不会发送。</div></div>

    <RuleCard v-for="(r, i) in ui.rules" :key="r._id" :rule="r" :index="i" :count="ui.rules.length"
      @move="d => move(i, d)" @remove="remove(i)" />

    <Card title="试一试" sub="手写一条线报，看会命中哪条规则、AI 怎么判断（用的是页面上还没保存的规则）" style="margin-top:18px">
      <div class="grid">
        <div class="field"><label>标题</label><input type="text" v-model="trial.title" placeholder="例如：云闪付20红包"></div>
        <div class="field">
          <label>分类</label>
          <select v-model="trial.category">
            <option value="">（不填）</option>
            <option v-for="c in allCategories" :key="c" :value="c">{{ c }}</option>
          </select>
        </div>
      </div>
      <div class="field"><label>正文</label><textarea v-model="trial.text" rows="3" placeholder="可以不填"></textarea></div>
      <div class="row" style="margin-top:12px">
        <button class="btn" @click="testRule" :disabled="trial.busy">{{ trial.busy ? '判断中…' : '试一试' }}</button>
        <span class="hint">不会去重、转链和发送，只跑：变体还原 → 规则匹配 → 邀请链接 → 内容要求 → AI 审核</span>
      </div>
      <div v-if="trial.result" class="alert tight" :class="trial.result.passed ? 'info' : 'warn'">
        <div><b>{{ trial.result.label }}</b><span v-if="trial.result.rule">　命中规则「{{ trial.result.rule }}」</span></div>
        <div v-if="trial.result.reason">{{ shortReason(trial.result.reason) }}</div>
        <div v-if="trial.result.detail">AI：{{ trial.result.detail }}</div>
        <div v-if="trial.result.error">{{ trial.result.error }}</div>
      </div>
    </Card>
  </section>
</template>
