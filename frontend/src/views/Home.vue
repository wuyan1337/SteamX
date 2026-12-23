<script setup>
    import { useStore } from '@/store';
    import Profile from './Profile.vue';

    const store = useStore();
</script>

<template>
    <p v-if="store.reading">{{ t('正在读取资料…') }}</p>
    <Profile v-else-if="store.target" :id="store.target.steamid" />
</template>
