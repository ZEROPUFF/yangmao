<!-- 编辑一条规则，分两个标签页。直接修改传进来的 rule 对象（它就是 store 里 ui.rules 的一项） -->
<script setup>
import { ref } from 'vue'
import { Delete } from '@element-plus/icons-vue'
import Chips from '@/components/Chips.vue'
import Hint from '@/components/Hint.vue'
import Seg from '@/components/Seg.vue'
import Switch from '@/components/Switch.vue'
import { splitList } from '@/lib/settings.js'
import { allCategories, ui } from '@/store.js'

const props = defineProps({ rule: Object, index: Number })
defineEmits(['remove'])
const r = props.rule
const tab = ref('match')
</script>

<template>
  <div class="card fill">
    <div class="card-h">
      <h2>第 {{ index + 1 }} 条：{{ r.name || '（未命名）' }}</h2>
      <div class="card-act">
        <Switch v-model="r.enabled" :label="true" />
        <el-button type="danger" plain size="small" :icon="Delete" @click="$emit('remove')">删除</el-button>
      </div>
    </div>
    <el-tabs v-model="tab" class="fill-tabs">
      <el-tab-pane label="匹配条件" name="match">
        <el-form label-position="top">
          <div class="grid">
            <el-form-item label="规则名称"><el-input v-model="r.name" /></el-form-item>
            <el-form-item label="消息标签">
              <el-input v-model="r.label" :placeholder="'留空用规则名：【' + (r.name || '…') + '】'" />
              <div class="hint">消息开头【】里的文字</div>
            </el-form-item>
          </div>
          <el-form-item label="关键词在哪里找">
            <Seg v-model="r.match.scope" :options="[['title', '只看标题'], ['all', '标题 + 正文']]" />
            <div class="hint">正文里常顺带写「领红包」「免费送」，只看标题误命中少很多</div>
          </el-form-item>
          <div class="grid">
            <el-form-item :label="'包含任意一个关键词（' + splitList(r._kw).length + ' 个）'">
              <el-input type="textarea" v-model="r._kw" :rows="4" placeholder="用逗号或换行分隔；留空表示不按关键词筛" />
            </el-form-item>
            <el-form-item :label="'排除词（' + splitList(r._nkw).length + ' 个）'">
              <el-input type="textarea" v-model="r._nkw" :rows="4" placeholder="出现任意一个就不命中" />
            </el-form-item>
          </div>
          <div class="grid">
            <el-form-item label="只要这些分类（一个都不选 = 不限）">
              <Chips v-model="r.match.categories" :options="allCategories" />
            </el-form-item>
            <el-form-item label="排除这些分类">
              <Chips v-model="r.match.exclude_categories" :options="allCategories" danger />
            </el-form-item>
          </div>
          <el-form-item label="标题价格不超过（元）">
            <el-input v-model="r._price" placeholder="留空 = 不限价格" style="width:200px" />
            <div class="hint" v-if="r._price !== ''">标题里没写价格的线报不会命中</div>
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <el-tab-pane name="content">
        <template #label>内容要求和 AI 审核<span class="dot" :class="{ ok: r.ai_review.enabled }" style="margin:0 0 0 6px"></span></template>
        <el-form label-position="top">
          <el-form-item label="没有链接、口令的纯文字帖">
            <Seg v-model="r._text" :options="[['inherit', '跟随全局（' + (ui.filter.skip_no_action ? '不发' : '发') + '）'], ['yes', '发'], ['no', '不发']]" />
            <div class="hint">羊毛帖常常只有文字说明，建议选「发」</div>
          </el-form-item>
          <el-alert v-if="r.ai_review.enabled && !ui.ai.review.enabled" type="warning" :closable="false" show-icon
            title="AI 审核总开关是关的，这条规则目前不会审核。去「AI」页打开。" style="margin-bottom:14px" />
          <el-form-item label="AI 审核">
            <Switch v-model="r.ai_review.enabled" label="命中后交给 AI 判断值不值得发" />
          </el-form-item>
          <template v-if="r.ai_review.enabled">
            <el-form-item label="用哪套 AI 接口">
              <!-- 空字符串表示「用默认接口」，要当成正常选项显示，不能当成没选 -->
              <el-select v-model="r.ai_review.profile" style="width:260px" :empty-values="[null, undefined]">
                <el-option value="" :label="'默认（' + ui.ai.review.profile + '）'" />
                <el-option v-for="p in ui._profiles" :key="p._id" :value="p.name" :label="p.name" />
              </el-select>
            </el-form-item>
            <el-form-item>
              <template #label><span class="lbl-row">审核标准<Hint>写清楚什么样的通过、什么样的不通过。程序会自动要求 AI 按固定格式回答，不用写格式要求。</Hint></span></template>
              <el-input type="textarea" v-model="r.ai_review.prompt" :rows="9" :placeholder="'留空用默认审核标准：' + ui.ai.review.prompt" />
            </el-form-item>
          </template>
        </el-form>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>
