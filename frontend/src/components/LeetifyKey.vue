<script setup>
    import KeyForm from './KeyForm.vue';
    import { t } from '@/lib/i18n';

    defineEmits(['saved']);
</script>

<template>
    <KeyForm path="/leetify_key" label="Leetify API Key" placeholder="Leetify API Key" @saved="$emit('saved')">
        <a href="https://leetify.com/app/developer" target="_blank" rel="noreferrer" class="underline underline-offset-2">{{ t('打开 Leetify 的 Key 申请页') }}</a><br />{{ t('可以不填。填了就能看 CS2 每场比赛、段位和队友。') }}
    </KeyForm>
</template>
