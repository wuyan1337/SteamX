<script setup>
    import { Button } from '@/components/ui/button';
    import { Skeleton } from '@/components/ui/skeleton';

    defineProps({ error: { type: String, default: '' } });
    defineEmits(['retry']);
</script>

<template>
    <div v-if="error" role="alert" class="flex flex-wrap items-center gap-3 py-6">
        <span class="text-destructive">{{ error }}</span><Button variant="outline" size="sm" @click="$emit('retry')">{{ t('重试') }}</Button>
    </div>
    <div v-else class="space-y-3 py-3" role="status" :aria-label="t('读取中…')"><Skeleton v-for="i in 5" :key="i" class="h-12 w-full" /></div>
</template>
