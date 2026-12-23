<script setup>
    import { t } from '@/lib/i18n';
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
            toast.success(t('已添加，正在读取资料和好友'));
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
            <Input v-model="target" required :autofocus="autofocus" placeholder="https://steamcommunity.com/id/…" :aria-label="t('目标的 Steam 主页链接、自定义名或 SteamID')"  />
            <Button type="submit" :disabled="busy">{{ busy ? t('查找中…') : t('添加') }}</Button>
        </div>
        <p v-if="error" role="alert" class="text-destructive mt-2">{{ error }}</p>
        <p class="text-muted-foreground mt-2">{{ t('粘贴 Steam 主页链接，也可以填自定义名或 SteamID。对方的好友会自动加入。') }}</p>
    </form>
</template>
