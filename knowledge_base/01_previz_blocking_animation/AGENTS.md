# `01_previz_blocking_animation` — Памятка для агента (v2.0)

Вы подключены к скиллу **3D-превиза и анимации в Tela 0.5.20 / Tela Flow** (стандарт по умолчанию: **`v4fl_marked`**, прямой `1/4` Ref-VAE + `FL2VA` + `Turbo v4`).

## Какой файл читать первым
- **Общая архитектура пайплайна:** [`SKILL.md`](SKILL.md).
- **Если вы Неон / директор сцены:** [`roles/NEON_DIRECTOR.md`](roles/NEON_DIRECTOR.md).
- **Если вы Астра 6.3 / делаете Three.js сцену:** [`roles/ASTRA_PREVIZ_3D.md`](roles/ASTRA_PREVIZ_3D.md).
- **Визуальные доказательства и видео-сравнения:** [`examples/experiment_showcase.html`](examples/experiment_showcase.html) (видео на `V:` в `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\`).
- **Актуальный опыт, таблицы `1344×576` и `2K Regenerate`:** [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md).

## Жёсткие правила работы
1. **Разделение дисков:** все тяжёлые файлы (`.mp4`, `three.js`, кэш, профили Chrome, `TEMP`/`TMP`/`TMPDIR`) — **только на `V:`** (`V:\Tela_Output\Sessions\...`, `V:\Tela_Cache\tmp`). В `M:\Neyrosety\Tela_MiniMax-H3\knowledge_base\` не кладите `.mp4`, веса моделей или `node_modules`.
2. **Ноль жёстких ссылок и симлинков:** копируйте только побайтно (`copy_file_verified`).
3. **Проверка занятости GPU перед рендером:** перед любым `tela.exe` / `tela_flow run` / 2K Regenerate проверьте `nvidia-smi` и активные процессы. Если карта занята чужой задачей пользователя — **не запускайте рендер**, выполняйте только CPU-подготовку и сообщите владельцу.
4. **Стандарт `v4fl_marked` по умолчанию, но без навязывания:** для новых превиз-воркфлоу используйте `tela_previz_v4fl_marked` (`marked` 1/4 Ref-VAE `336×144`, `FL2VA`, `Turbo v4`), но всегда держите доступными `cubes_color`, `cubes_gray`, `detailed`, `v4ref`, `base25` и ControlNet **A–D**, если задача требует другой стиль или чистую бесштриховую геометрию.
5. **Холодные факты:** никогда не придумывайте кадры, `[tela:perf]` или качество ролика — каждый результат сперва проверяется через `read_file` по раскадровкам `3×3` и `.mp4`.
6. **Обязательный апдейт базы:** после новой удачной/неудачной генерации допишите измеренные факты в [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md).
