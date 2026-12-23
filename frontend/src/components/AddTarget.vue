<script setup>
    import { ref } from 'vue';
    import { useRouter } from 'vue-router';
    import { toast } from 'vue-sonner';
    import { Button } from '@/components/ui/button';
    import { Input } from '@/components/ui/input';
    import { useStore } from '@/store';

    defineProps({ autofocus: Boolean });
    const store = useStore();
    const router = useRouter();
    const target = ref('');
    const error = ref('');
    const busy = ref(false);

    async function add() {
        busy.value = true;
        error.value = '';
        try {
            await store.addTarget(target.value);
            target.value = '';
            toast.success('已添加并切换到他，正在读取资料和好友');
            router.push('/');
        } catch (err) {
            error.value = err.message;
        } finally {
            busy.value = false;
        }
    }
</script>

<template>
    <form @submit.prevent="add">
        <div class="flex gap-2">
            <Input v-model="target" required :autofocus="autofocus" placeholder="https://steamcommunity.com/id/…" aria-label="目标的 Steam 主页链接、自定义名或 SteamID" />
            <Button type="submit" :disabled="busy">{{ busy ? '查找中…' : '添加' }}</Button>
        </div>
        <p v-if="error" role="alert" class="text-destructive mt-2">{{ error }}</p>
        <p class="text-muted-foreground mt-2">粘贴他的 Steam 主页链接，也可以填自定义名或 SteamID。他的好友会自动加入。</p>
    </form>
</template>
