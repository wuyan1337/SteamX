<script setup>
    import { computed } from 'vue';
    import { itemImage, LOOK, SHOWCASES } from '@/lib/events';
    import { t } from '@/lib/i18n';

    const props = defineProps({ look: { type: Object, required: true } });
    const worn = computed(() => Object.keys(LOOK).filter((k) => props.look[k]?.name).map((k) => ({ slot: t(LOOK[k]), ...props.look[k] })));
    const showcases = computed(() => props.look.showcases.map((s) => t(SHOWCASES[s.type] ?? '其他')).join(' · '));
</script>

<template>
    <p v-if="!worn.length && !showcases" class="text-muted-foreground">{{ t('没有装扮。') }}</p>
    <ul class="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <li v-for="w in worn" :key="w.slot"><img v-if="w.image" :src="itemImage(w.image)" alt="" loading="lazy" class="bg-muted aspect-video w-full rounded object-contain" /><span class="text-muted-foreground mt-1 block">{{ w.slot }}</span><span class="block truncate" :title="w.name">{{ w.name }}</span></li>
    </ul>
    <p v-if="showcases" class="mt-3"><span class="text-muted-foreground">{{ t('展示柜') }}</span> {{ showcases }}</p>
</template>
