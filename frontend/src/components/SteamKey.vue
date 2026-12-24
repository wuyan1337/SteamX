<script setup>
    import KeyForm from './KeyForm.vue';
    import { t } from '@/lib/i18n';

    defineEmits(['saved']);
</script>

<template>
    <KeyForm path="/key" label="Steam API Key" :placeholder="t('32 位 Key')" @saved="$emit('saved')">
        <a href="https://steamcommunity.com/dev/apikey" target="_blank" rel="noreferrer" class="underline underline-offset-2">{{ t('打开 Steam 的 Key 申请页') }}</a><br />{{ t('登录你自己的账号，域名填 localhost 就行，然后把得到的 32 位 Key 粘贴到这里。') }}
    </KeyForm>
</template>
