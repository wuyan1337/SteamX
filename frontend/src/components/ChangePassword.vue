<script setup>
    import { ref } from 'vue';
    import { Button } from '@/components/ui/button';
    import { Input } from '@/components/ui/input';
    import { api } from '@/lib/api';
    import { useStore } from '@/store';

    const emit = defineEmits(['changed']);
    const store = useStore();
    const known = store.typedPassword; // 刚登录过就不必再输当前密码
    const old = ref(known);
    const next = ref('');
    const error = ref('');

    async function change() {
        error.value = '';
        try {
            await api('/password', { method: 'POST', body: { old: old.value, new: next.value } });
            old.value = next.value = store.typedPassword = '';
            store.initialPassword = false;
            emit('changed');
        } catch (err) {
            error.value = err.message;
        }
    }
</script>

<template>
    <form class="grid max-w-sm gap-3" @submit.prevent="change">
        <label v-if="!known" class="grid gap-1.5">{{ t('当前密码') }}<Input v-model="old" type="password" autocomplete="current-password" required /></label>
        <label class="grid gap-1.5">{{ t('新密码（至少 10 位）') }}<Input v-model="next" type="password" autocomplete="new-password" minlength="10" required /></label>
        <p v-if="error" role="alert" class="text-destructive">{{ error }}</p>
        <div class="flex gap-2"><Button type="submit">{{ t('修改密码') }}</Button><slot /></div>
    </form>
</template>
