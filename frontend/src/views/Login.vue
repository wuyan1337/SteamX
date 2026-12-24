<script setup>
    import icon from '@/assets/icon.png';
    import { ref } from 'vue';
    import { useRouter } from 'vue-router';
    import { Button } from '@/components/ui/button';
    import { Input } from '@/components/ui/input';
    import { api } from '@/lib/api';
    import { useStore } from '@/store';

    const store = useStore();
    const router = useRouter();
    const password = ref('');
    const error = ref('');
    const busy = ref(false);

    async function submit() {
        busy.value = true;
        error.value = '';
        try {
            await api('/login', { method: 'POST', body: { password: password.value } });
            store.typedPassword = password.value;
            await store.check();
            router.replace('/');
        } catch (err) {
            error.value = err.message;
        } finally {
            busy.value = false;
        }
    }
</script>

<template>
    <main class="flex min-h-dvh items-center justify-center p-6">
        <form class="w-full max-w-xs" @submit.prevent="submit">
            <img :src="icon" alt="" class="mb-4 size-10" />
            <h1 class="mb-6 text-xl font-semibold">{{ t('登录 SteamX') }}</h1>
            <label for="password" class="mb-1.5 block font-medium">{{ t('密码') }}</label>
            <Input id="password" v-model="password" type="password" autocomplete="current-password" autofocus required />
            <p v-if="error" role="alert" class="text-destructive mt-2">{{ error }}</p>
            <Button type="submit" class="mt-4 w-full" :disabled="busy">{{ t('登录') }}</Button>
            <p class="text-muted-foreground mt-4"><span>{{ t('第一次登录用安装完成时显示的随机密码。忘记密码时，在服务器的 steamx 目录运行：') }}</span><code class="mt-1 block break-all">docker compose exec steamx steamx reset-password</code></p>
        </form>
    </main>
</template>
