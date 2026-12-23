<script setup>
    import { UndirectedGraph } from 'graphology';
    import forceAtlas2 from 'graphology-layout-forceatlas2';
    import noverlap from 'graphology-layout-noverlap';
    import { Minus, Plus, RotateCcw } from '@lucide/vue';
    import { computed, onBeforeUnmount, onMounted, ref, useTemplateRef } from 'vue';
    import { useRouter } from 'vue-router';
    import { Button } from '@/components/ui/button';
    import { duration } from '@/lib/format';
    import { t } from '@/lib/i18n';
    import Tip from './Tip.vue';

    const props = defineProps({ data: { type: Object, required: true }, people: { type: Object, required: true }, titles: { type: Object, required: true } });
    const router = useRouter();
    const svg = useTemplateRef('svg');
    const view = ref({ x: 0, y: 0, k: 1 });
    const box = useTemplateRef('box');
    const W = ref(800);
    const H = computed(() => Math.round(Math.min(W.value * 1.3, 640)));
    const watcher = new ResizeObserver(([e]) => (W.value = Math.round(e.contentRect.width) || W.value));
    onMounted(() => watcher.observe(box.value));
    onBeforeUnmount(() => watcher.disconnect());
    const active = ref(null);
    const tip = ref(null);

    const home = computed(() => {
        const out = {};
        props.data.circles.forEach((c, i) => c.members.forEach((m) => (out[m] = i)));
        return out;
    });
    const color = (i) => (i !== undefined && i < 7 ? `var(--series-${i + 1})` : 'var(--series-other)');

    /** 初始位置按圈子摆成环再做力导向，同样的数据每次画出来一样。没有连线的人不画。 */
    const layout = computed(() => {
        const graph = new UndirectedGraph();
        const linked = new Set(props.data.edges.flat());
        const list = [...linked].sort();
        list.forEach((id, i) => {
            const around = ((home.value[id] ?? 0) / Math.max(1, props.data.circles.length)) * Math.PI * 2;
            graph.addNode(id, { x: Math.cos(around) * 100 + Math.cos(i * 2.4) * 20, y: Math.sin(around) * 100 + Math.sin(i * 2.4) * 20, size: 12 });
        });
        for (const [a, b] of props.data.edges) graph.mergeEdge(a, b, { weight: home.value[a] === home.value[b] ? 2 : 0.5 });
        if (!graph.order) return { nodes: [], edges: [], labels: [] };
        forceAtlas2.assign(graph, { iterations: 400, settings: { ...forceAtlas2.inferSettings(graph), gravity: 1.2, scalingRatio: 14, adjustSizes: true } });
        const xs = list.map((n) => graph.getNodeAttribute(n, 'x'));
        const ys = list.map((n) => graph.getNodeAttribute(n, 'y'));
        const [x0, y0] = [Math.min(...xs), Math.min(...ys)];
        const radius = list.length > 120 ? 9 : list.length > 50 ? 13 : 18;
        const fit = (v, low, high, room, pad) => (high > low ? ((v - low) / (high - low)) * (room - pad * 2) + pad : room / 2);
        const [x1, y1] = [Math.max(...xs), Math.max(...ys)];
        list.forEach((n, i) => graph.mergeNodeAttributes(n, { x: fit(xs[i], x0, x1, W.value, 48), y: fit(ys[i], y0, y1, H.value, 56), size: radius }));
        noverlap.assign(graph, { maxIterations: 200, settings: { margin: 10, ratio: 1 } });
        const inside = (v, room) => Math.min(room - 40, Math.max(40, v));
        const at = Object.fromEntries(list.map((n) => [n, { x: inside(graph.getNodeAttribute(n, 'x'), W.value), y: inside(graph.getNodeAttribute(n, 'y'), H.value) }]));
        const labels = props.data.circles.map((c, i) => {
            const pts = c.members.filter((m) => at[m]).map((m) => at[m]);
            return pts.length && { id: c.id, color: color(i), text: props.titles[c.id], x: pts.reduce((n, p) => n + p.x, 0) / pts.length, y: Math.min(...pts.map((p) => p.y)) - radius - 12 };
        }).filter(Boolean);
        return { nodes: list.map((id) => ({ id, ...at[id], r: radius, color: color(home.value[id]) })), edges: props.data.edges.map(([a, b]) => ({ a, b, ...{ x1: at[a].x, y1: at[a].y, x2: at[b].x, y2: at[b].y } })), labels };
    });
    const near = computed(() => new Set(active.value ? props.data.edges.filter((e) => e.includes(active.value)).flat() : []));

    const short = (name) => ([...(name ?? '')].length > 10 ? `${[...name].slice(0, 9).join('')}…` : name);

    function zoom(factor, cx = W.value / 2, cy = H.value / 2) {
        const v = view.value;
        const k = Math.min(6, Math.max(0.6, v.k * factor));
        view.value = { k, x: cx - ((cx - v.x) / v.k) * k, y: cy - ((cy - v.y) / v.k) * k };
    }
    function toView(e) {
        const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.value.getScreenCTM().inverse());
        return [p.x, p.y];
    }
    let drag = null;
    function down(e) {
        drag = { at: toView(e), from: { ...view.value }, moved: false };
    }
    function move(e) {
        if (!drag || !(e.buttons & 1)) return (drag = null);
        const [x, y] = toView(e);
        const [dx, dy] = [x - drag.at[0], y - drag.at[1]];
        if (Math.hypot(dx, dy) > 6) {
            if (!drag.moved) svg.value.setPointerCapture(e.pointerId);
            drag.moved = true;
        }
        if (drag.moved) view.value = { ...drag.from, x: drag.from.x + dx, y: drag.from.y + dy };
    }
    function open(id) {
        if (!drag?.moved) router.push(`/u/${id}`);
    }
    function enter(e, id) {
        const box = e.currentTarget.getBoundingClientRect();
        active.value = id;
        tip.value = { id, x: Math.min(Math.max(box.left + box.width / 2, 120), innerWidth - 120), y: box.top };
    }
    function leave() {
        active.value = tip.value = null;
    }
</script>

<template>
    <div>
        <p class="text-muted-foreground mb-3">{{ t('连线表示两人彼此也是好友，颜色表示圈子。滚轮缩放，拖动平移，点头像打开资料。') }}</p>
        <p v-if="!layout.nodes.length" class="py-8 text-center">{{ t('好友之间没有互相认识的，或者他们的好友列表没有公开。') }}</p>
        <div v-show="layout.nodes.length" ref="box" class="bg-sidebar relative overflow-hidden rounded-md border">
            <svg
                ref="svg" :viewBox="`0 0 ${W} ${H}`" class="block w-full cursor-grab touch-pan-y select-none active:cursor-grabbing"
                role="group" :aria-label="t('好友关系图')"
                @wheel.prevent="zoom($event.deltaY < 0 ? 1.15 : 1 / 1.15, ...toView($event))" @pointerdown="down" @pointermove="move">
                <defs><clipPath id="round" clipPathUnits="objectBoundingBox"><circle cx=".5" cy=".5" r=".5" /></clipPath></defs>
                <g :transform="`translate(${view.x} ${view.y}) scale(${view.k})`">
                    <line
                        v-for="e in layout.edges" :key="e.a + e.b" :x1="e.x1" :y1="e.y1" :x2="e.x2" :y2="e.y2"
                       :stroke="active && (e.a === active || e.b === active) ? 'var(--foreground)' : 'var(--idle)'" :stroke-width="1.5 / view.k"
                       :opacity="active && e.a !== active && e.b !== active ? 0.15 : 0.6" />
                    <a
                        v-for="n in layout.nodes" :key="n.id" :href="`/u/${n.id}`" :aria-label="people[n.id]?.name"
                       :opacity="active && active !== n.id && !near.has(n.id) ? 0.25 : 1" draggable="false"
                        @click.prevent="open(n.id)" @dragstart.prevent @pointerenter="enter($event, n.id)" @pointerleave="leave" @focus="enter($event, n.id)" @blur="leave">
                        <circle :cx="n.x" :cy="n.y" :r="n.r + 3" :fill="n.color" />
                        <circle :cx="n.x" :cy="n.y" :r="n.r" fill="var(--muted)" />
                        <image v-if="people[n.id]?.avatar" :href="people[n.id].avatar" :x="n.x - n.r" :y="n.y - n.r" :width="n.r * 2" :height="n.r * 2" clip-path="url(#round)" />
                        <text v-else :x="n.x" :y="n.y" :font-size="n.r" text-anchor="middle" dominant-baseline="central" fill="var(--foreground)">{{ [...(people[n.id]?.name ?? '?')][0] }}</text>
                        <text
                            v-if="layout.nodes.length <= 50 || view.k > 1.8 || active === n.id" :x="n.x" :y="n.y + n.r + 14 / view.k" :font-size="12 / view.k" text-anchor="middle"
                            fill="var(--foreground)" stroke="var(--sidebar)" :stroke-width="3 / view.k" paint-order="stroke">{{ short(people[n.id]?.name) }}</text>
                    </a>
                    <text
                        v-for="l in layout.labels" :key="l.id" :x="l.x" :y="l.y" text-anchor="middle" :font-size="15 / view.k" font-weight="600"
                        fill="var(--foreground)" stroke="var(--sidebar)" :stroke-width="5 / view.k" paint-order="stroke" class="pointer-events-none">{{ l.text }}</text>
                </g>
            </svg>
            <div class="absolute right-3 bottom-3 flex flex-col gap-1.5">
                <Button variant="outline" size="icon-sm" :aria-label="t('放大')" @click="zoom(1.4)"><Plus /></Button>
                <Button variant="outline" size="icon-sm" :aria-label="t('缩小')" @click="zoom(1 / 1.4)"><Minus /></Button>
                <Button variant="outline" size="icon-sm" :aria-label="t('还原')" @click="view = { x: 0, y: 0, k: 1 }"><RotateCcw /></Button>
            </div>
        </div>
        <Tip :at="tip">
            <p class="font-semibold">{{ people[tip.id]?.name }}</p>
            <p class="text-muted-foreground">{{ t('认识其中 {n} 位好友', { n: near.size - 1 }) }}</p>
            <p v-if="data.together[tip.id]" class="text-muted-foreground">{{ t('30 天内可能一起玩了 {d}', { d: duration(data.together[tip.id]) }) }}</p>
        </Tip>
    </div>
</template>
