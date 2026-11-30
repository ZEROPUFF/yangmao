<script setup>
defineProps({ title: String, desc: String })
</script>

<template>
  <div class="head">
    <div>
      <h1>{{ title }}</h1>
      <p v-if="desc || $slots.desc"><slot name="desc">{{ desc }}</slot></p>
    </div>
    <div class="row" v-if="$slots.default"><slot /></div>
  </div>
</template>
