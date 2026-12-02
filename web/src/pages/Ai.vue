<!-- AI 页：审核、排版、接口三个标签页 -->
<script setup>
import { computed, ref } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import Hint from '@/components/Hint.vue'
import Num from '@/components/Num.vue'
import PageHead from '@/components/PageHead.vue'
import Switch from '@/components/Switch.vue'
import ProfileEditor from './ai/ProfileEditor.vue'
import { newProfile } from '@/lib/settings.js'
import { ask, defaults, profileUsage, toast, ui } from '@/store.js'

const tab = ref('review')
const reviewRules = computed(() => ui.value.rules.filter(r => r.ai_review.enabled).map(r => r.name))
const profileNames = computed(() => ui.value._profiles.map(p => p.name))

function addProfile() {
  ui.value._profiles.push(newProfile(ui.value._profiles))
  tab.value = 'profiles'
}
async function remove(i) {
  const p = ui.value._profiles[i]
  const used = profileUsage(p.name)
  const ok = await ask({
    title: '删除接口',
    message: '删除接口「' + p.name + '」？' + (used.length ? '它正被这些地方使用：' + used.join('、') + '。' : '') + '点底部「保存」后才真正生效。',
    okText: '删除', danger: true,
  })
  if (!ok) return
  ui.value._profiles.splice(i, 1)
  toast('已删除，记得保存')
}
</script>

<template>
  <section class="page">
    <PageHead title="AI" desc="先在「接口」里配好一套或几套 AI，再分别指定审核和排版用哪套">
      <el-button :icon="Plus" @click="addProfile">新增接口</el-button>
    </PageHead>

    <div class="card fill">
      <el-tabs v-model="tab" class="fill-tabs">
        <el-tab-pane name="review">
          <template #label>AI 审核<span class="dot" :class="{ ok: ui.ai.review.enabled }" style="margin:0 0 0 6px"></span></template>
          <div class="pane-h">
            <span class="hint" style="margin:0">规则命中后，让 AI 判断这条值不值得发</span>
            <Switch v-model="ui.ai.review.enabled" :label="true" />
          </div>
          <el-form label-position="top" :disabled="!ui.ai.review.enabled">
            <el-form-item label="开启审核的规则">
              <span v-if="!reviewRules.length" class="hint">没有。在「规则」页里给规则打开 AI 审核。</span>
              <el-tag v-for="n in reviewRules" :key="n" style="margin-right:6px">{{ n }}</el-tag>
            </el-form-item>
            <div class="grid four">
              <el-form-item label="默认接口">
                <el-select v-model="ui.ai.review.profile">
                  <el-option v-for="n in profileNames" :key="n" :label="n" :value="n" />
                </el-select>
              </el-form-item>
              <el-form-item label="AI 出错、超时、回答格式不对时">
                <el-select v-model="ui.ai.review.on_error">
                  <el-option value="pass" label="放行（照常发送）" />
                  <el-option value="skip" label="不发" />
                </el-select>
              </el-form-item>
              <el-form-item label="出错后重试次数"><Num v-model="ui.ai.review.retries" :min="0" :max="5" width="100%" /></el-form-item>
              <el-form-item label="送给 AI 的正文最多字数"><Num v-model="ui.ai.review.max_chars" :min="100" :step="100" width="100%" /></el-form-item>
            </div>
            <el-form-item>
              <template #label>
                <span class="lbl-row">默认审核标准（规则没写自己的标准时用这个）
                  <el-button link type="primary" @click="ui.ai.review.prompt = defaults.review_prompt">恢复默认</el-button></span>
              </template>
              <el-input type="textarea" v-model="ui.ai.review.prompt" :rows="8" />
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane name="layout">
          <template #label>AI 排版<span class="dot" :class="{ ok: ui.ai.layout.enabled }" style="margin:0 0 0 6px"></span></template>
          <div class="pane-h">
            <span class="hint" style="margin:0">原文全文交给 AI 整理、分商品排版；链接和口令换成占位符，最后由程序放回去，AI 改不了</span>
            <Switch v-model="ui.ai.layout.enabled" :label="true" />
          </div>
          <el-form label-position="top" :disabled="!ui.ai.layout.enabled">
            <div class="grid">
              <el-form-item label="使用接口">
                <el-select v-model="ui.ai.layout.profile">
                  <el-option v-for="n in profileNames" :key="n" :label="n" :value="n" />
                </el-select>
              </el-form-item>
              <el-form-item>
                <template #label><span class="lbl-row">兜底接口<Hint>主接口出错、超时或结果不合格时，用这套再排一次；都不行才按原文顺序排。</Hint></span></template>
                <el-select v-model="ui.ai.layout.fallback_profile" placeholder="不兜底" clearable :value-on-clear="''">
                  <el-option v-for="n in profileNames" :key="n" :label="n" :value="n" :disabled="n === ui.ai.layout.profile" />
                </el-select>
              </el-form-item>
            </div>
            <el-form-item>
              <template #label>
                <span class="lbl-row">排版要求
                  <el-button link type="primary" @click="ui.ai.layout.prompt = defaults.layout_prompt">恢复默认</el-button>
                  <Hint placement="top">AI 看到的原文里，链接是〔链接1〕、口令是〔口令1〕，要求里请保留这个说法。结果里出现网址、口令、原文没有的数字、编造的占位符，或者把链接全删了，都不采用。</Hint>
                </span>
              </template>
              <el-input type="textarea" v-model="ui.ai.layout.prompt" :rows="10" />
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane :label="'接口（' + ui._profiles.length + '）'" name="profiles">
          <p class="hint" style="margin-top:0">OpenAI 兼容接口，可以配多套。温度只影响排版，审核固定用 0。</p>
          <el-empty v-if="!ui._profiles.length" description="还没有接口，点右上角「新增接口」" :image-size="70" />
          <ProfileEditor v-for="(p, i) in ui._profiles" :key="p._id" :profile="p" @remove="remove(i)" />
        </el-tab-pane>
      </el-tabs>
    </div>
  </section>
</template>
