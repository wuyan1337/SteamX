<script setup>
    import { ref } from 'vue';
    import { toast } from 'vue-sonner';
    import { Button } from '@/components/ui/button';
    import { Input } from '@/components/ui/input';
    import { api } from '@/lib/api';
    import { useStore } from '@/store';

    const store = useStore();
    const target = ref('');
    const busy = ref(false);
    async function add() {
        busy.value = true;
        try {
            await api('/targets', { method: 'POST', body: { target: target.value } });
            target.value = '';
            toast.success('已添加，一两分钟后开始有数据');
            await store.refresh();
        } catch (err) {
            toast.error(err.message);
        } finally {
            busy.value = false;
        }
    }
</script>

<template>
    <form class="flex gap-2" @submit.prevent="add">
        <Input v-model="target" required placeholder="Steam 主页链接、自定义名或 SteamID" aria-label="Steam 主页链接、自定义名或 SteamID" />
        <Button type="submit" :disabled="busy">添加目标</Button>
    </form>
</template>
