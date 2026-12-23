<script setup>
    import { Gamepad2 } from '@lucide/vue';
    import { ref, watch } from 'vue';

    const props = defineProps({ appid: { type: [Number, String], default: null }, icon: { type: String, default: null }, size: { type: String, default: 'size-8' } });
    const failed = ref(false);
    watch(() => props.icon, () => (failed.value = false));
</script>

<template>
    <img
        v-if="icon && !failed"
        :src="`https://shared.fastly.steamstatic.com/community_assets/images/apps/${appid}/${icon}.jpg`"
        alt=""
        loading="lazy"
        :class="[size, 'shrink-0 rounded']"
        @error="failed = true" />
    <span v-else :class="[size, 'bg-muted text-muted-foreground flex shrink-0 items-center justify-center rounded']">
        <Gamepad2 class="size-1/2" aria-hidden="true" />
    </span>
</template>
