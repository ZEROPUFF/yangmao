<!-- 一条规则：折叠时显示摘要，展开编辑。直接修改传进来的 rule 对象（它就是 store 里 ui.rules 的一项） -->
<script setup>
import { computed } from 'vue'
import Chips from '@/components/Chips.vue'
import Seg from '@/components/Seg.vue'
import Switch from '@/components/Switch.vue'
import { splitList } from '@/lib/settings.js'
import { allCategories, ui } from '@/store.js'

const props = defineProps({ rule: Object, index: Number, count: Number })
defineEmits(['move', 'remove'])
const r = props.rule

const summary = computed(() => {
  const parts = []
  const kw = splitList(r._kw)
  parts.push((r.match.scope === 'title' ? '标题' : '标题或正文') +
    (kw.length ? '含 ' + kw.slice(0, 3).join('/') + (kw.length > 3 ? ' 等 ' + kw.length + ' 个词' : '') : '不限关键词'))
  if (r.match.categories.length) parts.push('只要 ' + r.match.categories.join('/'))
  if (r.match.exclude_categories.length) parts.push('排除 ' + r.match.exclude_categories.join('/'))
  if (r._price !== '') parts.push('≤' + r._price + ' 元')
  if (r._text === 'yes') parts.push('纯文字也发')
  if (r.ai_review.enabled) parts.push('AI 审核')
  return parts.join(' · ')
})
</script>

<template>
  <div class="rule" :class="{ off: !r.enabled }">
    <div class="rule-h" @click="r._open = !r._open">
      <span class="no">{{ index + 1 }}</span>
      <Switch v-model="r.enabled" />
      <span class="nm">{{ r.name || '（未命名）' }}</span>
      <span class="sm">{{ summary }}</span>
      <button class="icon-btn" title="上移" :disabled="index === 0" @click.stop="$emit('move', -1)">▲</button>
      <button class="icon-btn" title="下移" :disabled="index === count - 1" @click.stop="$emit('move', 1)">▼</button>
      <span class="icon-btn">{{ r._open ? '收起' : '编辑' }}</span>
    </div>

    <div class="rule-b" v-if="r._open">
      <div class="grid" style="margin-top:12px">
        <div class="field"><label>规则名称</label><input type="text" v-model="r.name"></div>
        <div class="field">
          <label>消息标签</label>
          <input type="text" v-model="r.label" :placeholder="'留空用规则名：【' + (r.name || '…') + '】'">
          <div class="hint">消息开头【】里的文字</div>
        </div>
      </div>

      <h4>① 匹配条件<span class="hint inline">下面的条件要同时满足</span></h4>
      <div class="field">
        <label>关键词在哪里找</label>
        <Seg v-model="r.match.scope" :options="[['title', '只看标题'], ['all', '标题 + 正文']]" />
        <div class="hint">正文里常顺带写「领红包」「免费送」，只看标题误命中少很多</div>
      </div>
      <div class="grid">
        <div class="field">
          <label>包含任意一个关键词（{{ splitList(r._kw).length }} 个）</label>
          <textarea v-model="r._kw" placeholder="用逗号或换行分隔；留空表示不按关键词筛"></textarea>
        </div>
        <div class="field">
          <label>排除词（{{ splitList(r._nkw).length }} 个）</label>
          <textarea v-model="r._nkw" placeholder="出现任意一个就不命中"></textarea>
        </div>
      </div>
      <div class="field">
        <label>只要这些分类<span class="hint inline">一个都不选 = 不限</span></label>
        <Chips v-model="r.match.categories" :options="allCategories" />
      </div>
      <div class="field">
        <label>排除这些分类</label>
        <Chips v-model="r.match.exclude_categories" :options="allCategories" danger />
        <div class="hint">分类是线报酷自己的分类，列表来自最近拉到的线报</div>
      </div>
      <div class="grid">
        <div class="field">
          <label>标题价格不超过（元）</label>
          <input type="number" min="0" step="0.1" v-model="r._price" placeholder="留空 = 不限价格">
          <div class="hint" v-if="r._price !== ''">标题里没写价格的线报不会命中</div>
        </div>
      </div>

      <h4>② 内容要求</h4>
      <div class="field">
        <label>没有链接、口令的纯文字帖</label>
        <Seg v-model="r._text" :options="[['inherit', '跟随全局（' + (ui.skip_no_action ? '不发' : '发') + '）'], ['yes', '发'], ['no', '不发']]" />
        <div class="hint">羊毛帖常常只有文字说明，建议选「发」</div>
      </div>

      <h4>③ AI 审核</h4>
      <div class="alert warn" v-if="r.ai_review.enabled && !ui.ai_review.enabled" style="margin-bottom:10px">
        AI 审核总开关是关的，这条规则目前不会审核。去「AI」页打开。
      </div>
      <Switch v-model="r.ai_review.enabled" label="命中后交给 AI 判断值不值得发" />
      <div v-if="r.ai_review.enabled" style="margin-top:12px">
        <div class="grid">
          <div class="field">
            <label>用哪套 AI 接口</label>
            <select v-model="r.ai_review.profile">
              <option value="">默认（{{ ui.ai_review.profile }}）</option>
              <option v-for="p in ui._profiles" :key="p._id" :value="p.name">{{ p.name }}</option>
            </select>
          </div>
        </div>
        <div class="field">
          <label>审核标准</label>
          <textarea v-model="r.ai_review.prompt" rows="4" :placeholder="'留空用默认审核标准：' + ui.ai_review.prompt"></textarea>
          <div class="hint">写清楚什么样的通过、什么样的不通过。程序会自动要求 AI 按固定格式回答，不用写格式要求。</div>
        </div>
      </div>

      <div class="sep"></div>
      <div class="row between">
        <span class="hint">规则改完记得点底部「保存」</span>
        <button class="btn danger sm" @click="$emit('remove')">删除这条规则</button>
      </div>
    </div>
  </div>
</template>
