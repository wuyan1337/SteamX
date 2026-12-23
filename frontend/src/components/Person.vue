<script setup>
    import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';

    defineProps({ person: { type: Object, required: true }, size: { type: String, default: 'size-9' }, dot: { type: Boolean, default: true } });
    const DOTS = { game: 'bg-game', online: 'bg-online', offline: 'bg-muted-foreground/50', unknown: 'border-2 border-muted-foreground/60' };
</script>

<template>
    <span class="relative inline-flex shrink-0">
        <Avatar :class="[size, 'rounded-md']">
            <AvatarImage v-if="person.avatar" :src="person.avatar" alt="" />
            <AvatarFallback class="rounded-md">{{ (person.name ?? '?').slice(0, 1) }}</AvatarFallback>
        </Avatar>
        <span
            v-if="dot && person.status"
            aria-hidden="true"
            :class="['ring-background absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full bg-background ring-2', DOTS[person.status]]" />
    </span>
</template>
