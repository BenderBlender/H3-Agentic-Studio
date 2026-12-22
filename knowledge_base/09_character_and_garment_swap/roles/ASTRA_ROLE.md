# Роль Астры 6.3 / субагента — `09_character_and_garment_swap`

1. Подготовить чистые поплановые маски (`SAM3` без протечек через монтажные склейки; для `s5` крупного плана объединять `black jacket` + `hand` + `strap`, исключая оружие и дым).
2. Сгенерировать проверочный гид (`grey_mannequin_*.mp4` для OpenJutsu или `guide_normal_map_*.mp4` с точной формулой `hybrid_tint` для `Preprocessor Map`) и обязательное превью маски `*_mask_preview.mp4/.jpg`.
3. Выполнить рендер с жёстким пиннингом `TEMP/TMP/TMPDIR=V:\Tela_Cache\tmp`, `TELA_VRAM_BUDGET=18gb`, `TELA_GPU_LIMIT=80`, `Spark=off`, `CodecOPSD=full`, `:max` референсами и без `-shortest` при муксе AAC.
4. Собрать сравнительную раскадровку (`f000..f352`) и вынести честный вердикт по каждому кадру, не скрывая дрейф склеек, ореолы или подмену не того персонажа.
