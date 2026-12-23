<script setup>
    import { ref } from 'vue';
    import { Button } from '@/components/ui/button';
    import { Input } from '@/components/ui/input';
    import { api } from '@/lib/api';
    import { useStore } from '@/store';

    const emit = defineEmits(['saved']);
    const store = useStore();
    const key = ref('');
    const error = ref('');
    const busy = ref(false);

    async function save() {
        busy.value = true;
        error.value = '';
        try {
            await api('/key', { method: 'POST', body: { key: key.value } });
            key.value = '';
            await store.refresh();
            emit('saved');
        } catch (err) {
            error.value = err.message;
        } finally {
            busy.value = false;
        }
    }
</script>

<template>
    <form @submit.prevent="save">
        <p class="mb-3">
            打开 <a href="https://steamcommunity.com/dev/apikey" target="_blank" rel="noreferrer" class="underline underline-offset-2">Steam 的 Key 申请页</a>，登录你自己的账号。域名随便填，比如 localhost，然后把得到的 32 位 Key 粘贴到这里。
        </p>
        <div class="flex gap-2">
            <Input v-model="key" type="password" autocomplete="off" required placeholder="32 位 Key" aria-label="Steam API Key" />
            <Button type="submit" :disabled="busy">{{ busy ? '验证中…' : '验证并保存' }}</Button>
        </div>
        <p v-if="error" role="alert" class="text-destructive mt-2">{{ error }}</p>
        <p class="text-muted-foreground mt-2">Key 只保存在你的服务器上，保存后不再显示。</p>
    </form>
</template>
