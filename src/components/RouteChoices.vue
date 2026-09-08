<script setup lang="ts">
import type { StoryNode } from '../types'

withDefaults(defineProps<{ nodes: StoryNode[]; variant?: 'local' | 'community' }>(), { variant: 'local' })
defineEmits<{ visit: [node: StoryNode] }>()
</script>

<template>
  <button v-for="node in nodes" :key="node.id" :class="variant === 'local' ? ['choice', node.kind] : 'remote-choice'" type="button" @click="$emit('visit', node)">
    <span :class="{ arrow: variant === 'local' }">{{ node.kind === 'canon' ? '→' : '↗' }}</span>
    <component :is="variant === 'local' ? 'span' : 'div'">
      <b>{{ node.choiceLabel }}</b>
      <small><slot name="metadata" :node="node">{{ node.title }} · {{ node.author }} · ♥ {{ node.likes }} · ▶ {{ node.plays ?? 0 }}</slot></small>
    </component>
    <component :is="variant === 'local' ? 'i' : 'em'">›</component>
  </button>
</template>
