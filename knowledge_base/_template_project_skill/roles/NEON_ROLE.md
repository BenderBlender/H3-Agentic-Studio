# Роль Неона / директора конвейера

1. Проверьте, что GPU не занят сторонним рендером (`nvidia-smi` + процессы `tela.exe`).
2. Создайте датированную сессию в `V:\Tela_Output\Sessions\YYYY-MM-DD\NNN_slug\` через `tela_flow.sessions.create_session`.
3. Скопируйте входные референсы побайтно (`copy_file_verified`, без жёстких ссылок).
4. При необходимости поставьте задачу Астре 6.3 (`roles/ASTRA_ROLE.md`).
5. Провалидируйте граф `workflow.json` через `compile_graph` до запуска GPU.
6. Запускайте генерации последовательно (`TELA_FLOW_CLI_THERMAL=1`), проверяйте `[tela:perf]` и `ffprobe`.
7. Визуально просмотрите раскадровки и `.mp4`, обновите [`../guides/EXPERIMENTS_LOG.md`](../guides/EXPERIMENTS_LOG.md).
