<script setup>
    import icon from '@/assets/icon.png';
    import { t } from '@/lib/i18n';
    import { Check } from '@lucide/vue';
    import { computed, ref } from 'vue';
    import AddTarget from '@/components/AddTarget.vue';
    import ChangePassword from '@/components/ChangePassword.vue';
    import SteamKey from '@/components/SteamKey.vue';
    import { Button } from '@/components/ui/button';
    import { useStore } from '@/store';

    const store = useStore();
    const skipped = ref(false);
    const steps = computed(() => [
        { title: t('换成你自己的密码'), done: !store.initialPassword, passed: skipped.value },
        { title: t('填 Steam API Key'), done: !!store.status?.key },
        { title: t('添加要看的人'), done: !!store.targets.length }
    ]);
    const current = computed(() => steps.value.findIndex((s) => !s.done && !s.passed));
</script>

<template>
    <main class="mx-auto min-h-dvh max-w-lg px-5 py-12">
        <img :src="icon" alt="" class="mb-4 size-10" />
        <h1 class="mb-8 text-xl font-semibold">{{ t('开始使用 SteamX') }}</h1>
        <ol v-if="store.loaded" class="space-y-8">
            <li v-for="(s, i) in steps" :key="s.title" class="flex gap-4" :aria-current="i === current ? 'step' : undefined">
                <span :class="['flex size-7 shrink-0 items-center justify-center rounded-full border font-medium', i === current || s.done ? 'bg-primary text-primary-foreground border-primary' : 'text-muted-foreground']">
                    <Check v-if="s.done" class="size-4" :aria-label="t('已完成')"  /><template v-else>{{ i + 1 }}</template>
                </span>
                <div class="min-w-0 flex-1 pt-0.5">
                    <h2 :class="['text-base', i === current ? 'font-semibold' : 'text-muted-foreground']">{{ t(s.title) }}</h2>
                    <div v-if="i === current" class="mt-3">
                        <ChangePassword v-if="i === 0"><Button type="button" variant="ghost" @click="skipped = true">{{ t('以后再改') }}</Button></ChangePassword>
                        <SteamKey v-else-if="i === 1" />
                        <AddTarget v-else />
                    </div>
                </div>
            </li>
        </ol>
        <p v-else-if="store.error" role="alert" class="text-destructive">{{ store.error }}</p>
    </main>
</template>
