<script setup>
    import { ExternalLink } from '@lucide/vue';

    defineProps({ href: { type: String, required: true } });
</script>

<template>
    <div class="mb-2 flex items-center justify-between gap-3">
        <h2 class="font-semibold"><slot /></h2>
        <a :href="href" target="_blank" rel="noreferrer" class="flex items-center gap-1 underline underline-offset-2">{{ t('在 Steam 上看') }}<ExternalLink class="size-3.5" aria-hidden="true" /></a>
    </div>
</template>
