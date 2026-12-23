import { ref } from 'vue';

const media = matchMedia('(prefers-color-scheme: dark)');
export const theme = ref(localStorage.getItem('theme') ?? 'system');

export function applyTheme(value = theme.value) {
    theme.value = value;
    localStorage.setItem('theme', value);
    document.documentElement.classList.toggle('dark', value === 'dark' || (value === 'system' && media.matches));
}
media.addEventListener('change', () => applyTheme());
