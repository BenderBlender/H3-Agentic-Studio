# Оптимизация тяжёлой модели и паттерны Web-страницы

## 1. Команды пайплайна `blender-to-web`

```powershell
# 1. Замер секций исходного .blend
blender -b SOURCE.blend --factory-startup -P scripts/measure_sections.py -- measure.json

# 2. Тяжёлый GLB (для главного экрана, где объект один)
blender -b SOURCE.blend --factory-startup -P scripts/build_web_glb.py -- web.json --tag heavy

# 3. Лёгкий GLB (где объектов несколько)
blender -b SOURCE.blend --factory-startup -P scripts/build_web_glb.py -- web.json --tag light --scale 0.3 --px 1024 --normals 0

# 4. Финализация (meshopt, WebP, manifest.json, compare_*.jpg)
python scripts/finish.py web.json --source SOURCE.blend
```

> **Важно:** всегда читайте предупреждения сборки и проверяйте `web_out/compare_*.jpg`. Скрипт запекает только `Principled BSDF` (`Base Color`, `Roughness`, `Metallic`) — сложные процедурные эффекты, не попавшие в эти каналы, будут отмечены в логе.

## 2. Паттерны интерактивной страницы (Three.js)

- **Hero «видео -> живое 3D»:** старт с видео/стилла из той же камеры (`camera_at_frame.py`), плавный переход в интерактивный WebGL без ожидания загрузки.
- **4 режима просмотра:** `metal` (PBR), `by section` (по узлам), `blueprint` (чертёж/сетка), `by part` (через вершинный атрибут `_PARTCOLOR`).
- **Осевой разбор (Teardown):** раздвижение секций строго вдоль оси объекта от края к краю.
- **Мобильные устройства и `reduced-motion`:** на телефонах 3D не грузится — показываются только видео и стиллы.
- **Разделение ввода:** hover подсвечивает локально, drag вращает после порога смещения, click переключает только без drag.
