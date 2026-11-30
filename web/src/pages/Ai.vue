<script setup>
import { computed } from 'vue'
import Card from '@/components/Card.vue'
import PageHead from '@/components/PageHead.vue'
import ProfileEditor from './ai/ProfileEditor.vue'
import { newProfile } from '@/lib/settings.js'
import { defaults, profileUsage, ui } from '@/store.js'

const reviewRules = computed(() => ui.value.rules.filter(r => r.ai_review.enabled).map(r => r.name))

function remove(i) {
  const p = ui.value._profiles[i]
  const used = profileUsage(p.name)
  if (!confirm('删除接口「' + p.name + '」？' + (used.length ? '\n它正被这些地方使用：' + used.join('、') : ''))) return
  ui.value._profiles.splice(i, 1)
}
</script>

<template>
  <section>
    <PageHead title="AI" desc="先在「接口」里配好一套或几套 AI，再分别指定审核和排版用哪套" />

    <Card title="AI 审核" sub="规则命中后，让 AI 判断这条值不值得发" v-model:toggle="ui.ai_review.enabled">
      <div class="hint" style="margin:0 0 12px">开启审核的规则：
        <span v-if="!reviewRules.length">没有。在「规则」页里给规则打开 AI 审核。</span>
        <span v-for="n in reviewRules" :key="n" class="tag acc" style="margin-right:4px">{{ n }}</span>
      </div>
      <div class="grid">
        <div class="field">
          <label>默认接口</label>
          <select v-model="ui.ai_review.profile">
            <option v-for="p in ui._profiles" :key="p._id" :value="p.name">{{ p.name }}</option>
          </select>
        </div>
        <div class="field">
          <label>AI 出错、超时、回答格式不对时</label>
          <select v-model="ui.ai_review.on_error">
            <option value="pass">放行（照常发送）</option>
            <option value="skip">不发</option>
          </select>
        </div>
        <div class="field"><label>出错后重试次数</label><input type="number" min="0" max="5" v-model.number="ui.ai_review.retries"></div>
        <div class="field"><label>送给 AI 的正文最多字数</label><input type="number" min="100" step="100" v-model.number="ui.ai_review.max_chars"></div>
      </div>
      <div class="field">
        <div class="row between">
          <label>默认审核标准<span class="hint inline">规则没写自己的标准时用这个</span></label>
          <button class="icon-btn" @click="ui.ai_review.prompt = defaults.review_prompt">恢复默认</button>
        </div>
        <textarea v-model="ui.ai_review.prompt" rows="4"></textarea>
      </div>
    </Card>

    <Card title="AI 排版" sub="原文全文交给 AI 整理、分商品排版；链接和口令换成占位符，最后由程序放回去，AI 改不了" v-model:toggle="ui.enable_ai_layout">
      <div class="grid">
        <div class="field">
          <label>使用接口</label>
          <select v-model="ui.ai_layout.profile">
            <option v-for="p in ui._profiles" :key="p._id" :value="p.name">{{ p.name }}</option>
          </select>
        </div>
      </div>
      <div class="field">
        <div class="row between">
          <label>排版要求</label>
          <button class="icon-btn" @click="ui.ai_layout.prompt = defaults.layout_prompt">恢复默认</button>
        </div>
        <textarea v-model="ui.ai_layout.prompt" rows="8"></textarea>
        <div class="hint">AI 看到的原文里，链接是〔链接1〕、口令是〔口令1〕，要求里请保留这个说法。结果里出现网址、口令、原文没有的数字、编造的占位符，或者把链接全删了，都不采用，退回按原文顺序排版。</div>
      </div>
    </Card>

    <Card title="接口" sub="OpenAI 兼容接口，可以配多套">
      <template #actions>
        <button class="btn ghost sm" @click="ui._profiles.push(newProfile(ui._profiles))">新增接口</button>
      </template>
      <div v-if="!ui._profiles.length" class="empty">还没有接口</div>
      <template v-for="(p, i) in ui._profiles" :key="p._id">
        <div class="sep" v-if="i"></div>
        <ProfileEditor :profile="p" @remove="remove(i)" />
      </template>
    </Card>
  </section>
</template>
