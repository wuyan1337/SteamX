<script setup>
    import { Gamepad2 } from '@lucide/vue';
    import { computed, ref, watch } from 'vue';

    const props = defineProps({
        appid: { type: [Number, String], default: null }, icon: { type: String, default: null },
        name: { type: String, default: null }, size: { type: String, default: 'size-8' }
    });
    const failed = ref(false);
    watch(() => props.icon, () => (failed.value = false));
    /** 玩家自己加进 Steam 的非 Steam 游戏编号超大，没有商店页。 */
    const link = computed(() => (Number(props.appid) > 0 && Number(props.appid) < 2 ** 31 ? `https://store.steampowered.com/app/${props.appid}/` : undefined));
</script>

<template>
    <component
        :is="link ? 'a' : 'span'" :href="link" :target="link && '_blank'" :rel="link && 'noreferrer'" :title="name ?? undefined"
        :aria-label="link && t('在 Steam 上打开 {name}', { name: name ?? t('这款游戏') })"
        :class="[size, 'inline-flex shrink-0 overflow-hidden rounded', link ? 'hover:ring-ring hover:ring-2' : '']">
        <img v-if="icon && !failed" :src="`https://shared.fastly.steamstatic.com/community_assets/images/apps/${appid}/${icon}.jpg`" alt="" loading="lazy" class="size-full" @error="failed = true" />
        <span v-else class="bg-muted text-muted-foreground flex size-full items-center justify-center"><Gamepad2 class="size-1/2" aria-hidden="true" /></span>
    </component>
</template>
