# Unreleased

## 简体中文

- 画布宿主样式不再作用到演示帧 `.phone` 和便签内部。帧里只靠 `width` / `height` 属性声明的 SVG 图标按属性尺寸显示，裸 `button` / `label` / `textarea` 也不再套用宿主按钮和表单外观。

## English

- Host canvas styles no longer apply inside demo frames (`.phone`) or board notes. An SVG that only sets `width` / `height` attributes keeps that size, and bare `button` / `label` / `textarea` controls no longer pick up the host button and form look.
