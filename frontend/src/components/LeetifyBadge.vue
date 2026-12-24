<script setup>
    import { t } from '@/lib/i18n';
    import dark from '@/assets/leetify-badge-dark.png';
    import light from '@/assets/leetify-badge-light.png';

    defineProps({ steamid: { type: String, required: true } });
</script>

<template>
    <span class="flex shrink-0 items-center gap-3">
        <a :href="`https://leetify.com/app/profile/${steamid}`" target="_blank" rel="noreferrer" class="underline underline-offset-2">{{ t('在 Leetify 查看') }}</a>
        <a href="https://leetify.com/" target="_blank" rel="noreferrer">
            <img :src="light" alt="Data provided by Leetify" class="h-9 w-auto dark:hidden" /><img :src="dark" alt="Data provided by Leetify" class="hidden h-9 w-auto dark:block" />
        </a>
    </span>
</template>
