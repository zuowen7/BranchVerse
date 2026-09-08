<script setup lang="ts">
import type { RouteDraft } from '../domain/dataSource'

const props = withDefaults(defineProps<{ modelValue: RouteDraft; variant?: 'local' | 'community' }>(), { variant: 'local' })
const emit = defineEmits<{ 'update:modelValue': [draft: RouteDraft] }>()
function update(field: keyof RouteDraft, event: Event) {
  const input = event.target as HTMLInputElement
  emit('update:modelValue', { ...props.modelValue, [field]: field === 'ending' ? input.checked : input.value })
}
</script>

<template>
  <label><span>路线名</span><input :value="modelValue.title" :maxlength="variant === 'local' ? 32 : 120" :placeholder="variant === 'local' ? '例如：她没有上车' : undefined" @input="update('title', $event)" /></label>
  <label><span>玩家看到的选择</span><input :value="modelValue.choiceLabel" :maxlength="variant === 'local' ? 48 : 160" :placeholder="variant === 'local' ? '例如：冲过去叫住她' : undefined" @input="update('choiceLabel', $event)" /></label>
  <label><span>{{ variant === 'local' ? '接下来发生什么？' : '正文' }}</span><textarea :value="modelValue.body" :maxlength="variant === 'local' ? 1200 : 12000" rows="8" :placeholder="variant === 'local' ? '写下这条路线的第一段剧情……' : undefined" @input="update('body', $event)"></textarea><small v-if="variant === 'local'">{{ modelValue.body.length }} / 1200</small></label>
  <label :class="variant === 'local' ? 'check' : 'ending-check'"><input :checked="modelValue.ending" type="checkbox" @change="update('ending', $event)" /><span>{{ variant === 'local' ? '这是一个结局节点' : '这是一个结局' }}</span></label>
</template>
