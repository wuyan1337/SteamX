import { ref } from 'vue';
import en from '../locales/en.json';

// 以中文原文作键；英文在 locales/en.json，scripts/check.sh 会检查有没有漏译
export const lang = ref(localStorage.getItem('lang') ?? (navigator.language.startsWith('zh') ? 'zh' : 'en'));

export function setLang(value) {
    lang.value = value;
    localStorage.setItem('lang', value);
    document.documentElement.lang = value === 'zh' ? 'zh-CN' : 'en';
}

export function t(text, params) {
    const out = lang.value === 'zh' ? text : (en[text] ?? text);
    return params ? out.replace(/\{(\w+)\}/g, (_, k) => params[k] ?? '') : out;
}
