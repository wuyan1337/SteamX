<script setup>
    defineProps({ rank: { type: Object, required: true } });
</script>

<template>
    <img v-if="rank.src" :src="rank.src" :alt="rank.title" :title="rank.title" loading="lazy" class="inline-block h-6 w-auto max-w-14 align-middle" />
    <span v-else :title="rank.title" class="inline-block -skew-x-12 rounded-sm px-2 py-0.5 align-middle text-sm font-bold tabular-nums" :style="rank.style">{{ rank.text }}</span>
</template>
