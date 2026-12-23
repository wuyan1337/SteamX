<script setup>
    import { Check, ChevronsUpDown, Plus, Settings2 } from '@lucide/vue';
    import {
        DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuPortal, DropdownMenuRadioGroup, DropdownMenuRadioItem,
        DropdownMenuRoot, DropdownMenuSeparator, DropdownMenuTrigger
    } from 'reka-ui';
    import { useRouter } from 'vue-router';
    import { statusText } from '@/lib/format';
    import { useStore } from '@/store';
    import Person from './Person.vue';

    defineOptions({ inheritAttrs: false });
    const store = useStore();
    const router = useRouter();
    const item = 'data-highlighted:bg-accent flex cursor-pointer items-center gap-2.5 rounded-sm px-2 py-2 outline-none';

    function pick(steamid) {
        store.choose(steamid);
        router.push('/');
    }
</script>

<template>
    <DropdownMenuRoot v-if="store.target">
        <!-- 菜单根组件不渲染元素，外部样式要落在这一层 -->
        <div v-bind="$attrs"><DropdownMenuTrigger
            class="bg-background hover:bg-accent flex w-full items-center gap-2.5 rounded-md border p-2 text-left"
           :aria-label="t('当前目标：{name}，点击切换', { name: store.target.name })">
            <Person :person="store.target" size="size-8" />
            <span class="min-w-0 flex-1">
                <span class="text-muted-foreground block text-xs leading-4">{{ t('当前目标') }}</span>
                <span class="block truncate font-semibold">{{ store.reading ? t('读取中…') : store.target.name }}</span>
            </span>
            <ChevronsUpDown class="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
        </DropdownMenuTrigger></div>
        <DropdownMenuPortal>
            <DropdownMenuContent align="start" :side-offset="4" class="bg-popover text-popover-foreground z-50 w-64 rounded-md border p-1 shadow-md">
                <DropdownMenuLabel class="text-muted-foreground px-2 py-1.5">{{ t('切换目标') }}</DropdownMenuLabel>
                <DropdownMenuRadioGroup :model-value="store.target.steamid" @update:model-value="pick">
                    <DropdownMenuRadioItem v-for="p in store.targets" :key="p.steamid" :value="p.steamid" :class="item">
                        <Person :person="p" size="size-8" />
                        <span class="min-w-0 flex-1">
                            <span class="block truncate font-medium">{{ p.name }}</span>
                            <span class="text-muted-foreground block truncate text-xs">{{ statusText(p, store.now) }}</span>
                        </span>
                        <Check v-if="p.steamid === store.target.steamid" class="size-4 shrink-0" aria-hidden="true" />
                    </DropdownMenuRadioItem>
                </DropdownMenuRadioGroup>
                <DropdownMenuSeparator class="bg-border -mx-1 my-1 h-px" />
                <DropdownMenuItem :class="item" @select="router.push('/settings?add=1')"><Plus class="size-4" aria-hidden="true" />{{ t('添加目标') }}</DropdownMenuItem>
                <DropdownMenuItem :class="item" @select="router.push('/settings')"><Settings2 class="size-4" aria-hidden="true" />{{ t('管理目标') }}</DropdownMenuItem>
            </DropdownMenuContent>
        </DropdownMenuPortal>
    </DropdownMenuRoot>
</template>
