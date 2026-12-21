# Скилл #08 — Tessera `B4p`, `Motion_Repair 0.5`, `tile_safe` и `SAM3`

Готовый справочник и набор пресетов для получения максимальной детализации в **2K (`Tessera B4p`, `Spark OFF`)**, безопасного использования **`Motion_Repair 0.5`** (с предупреждением про сдвиг траектории камеры), защиты от дубликатов **`tile_safe`** (урок `001_robbie_dream` с лишними котами) и покадрового редактирования/рефайна **`SAM3 Floating-Mask Crop-and-Stitch`**.

- **[`SKILL.md`](SKILL.md)** — полный пайплайн, правила pre-flight сводки и пресеты.
- **[`guides/TECHNICAL_GUIDE.md`](guides/TECHNICAL_GUIDE.md)** — параметры CLI, Studio, Tela Flow (`h3.sam3_refine`, 3 шаблона), математика `crop >= src_box` и `tile_safe`.
- **[`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md)** — полная таблица всех проверенных прогонов `Tessera`, `Draft LoRA`, `X2 VAE`, `A/B Cycle`, `SAM3` и разбор `001_robbie_dream`.
- **[`examples/`](examples/README.md)** — лёгкие JPG-сравнения (видео-оригиналы на `V:`).
- **[`templates/`](templates/)** — шаблоны `tile_safe` и `SAM3`-промптов.
- **[`README_RU.pdf`](README_RU.pdf)** — печатное A4-руководство.
