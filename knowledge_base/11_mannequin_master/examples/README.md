# Примеры и видео-витрина — `11_mannequin_master`

Лёгкие JPEG-превью (`< 1 MB` каждое, хранятся на `M:`):

- `00_clean_refs_collage.jpg` — 4 одиночных референса с цветовой привязкой (`BLUE`, `WHITE`, `RED`, `GREEN`).
- `01_mannequin_compare.jpg` — контакт-лист Pass 1 (`Исходник` vs `Mannequin Master`).
- `02_fix_red_preview.jpg` — сравнение кадра `2.0s` до/после BT.709 `fix_red (hue=-12, sat=0.25)`.
- `03_qa_full_4col.jpg` — 4-колоночный лист (`SRC | MANNEQUIN | DRAFT v4fl | FINAL LMS 1×`).
- `04_qa_draft_vs_lms.jpg` — крупное сравнение резкости `Draft v4fl` vs `LMS 1×` (`lap_var 413.2 → 407.2`).
- `05_cuts_drift_sheet.jpg` — карта `2 fps` склеек манекена (`f138, f202, f266`).
- `06_gaze_audit_crop.jpg` — кроп-аудит лиц `Pass 1` (`1.5s, 2.5s, 4.5s, 6.0s`): отсутствие зрачков/взгляда (`RED` — белые овалы, `WHITE` — чёрные глазницы) и потерянный крупный план `Shot 2`.
- `07_a1_mannequin_15s_strip.jpg` — полный 15s эталон `A1` (`1344×768`, 5 планов, `0f` дрейфа) vs `SRC`.
- `08_cartoons_7row_compare.jpg` — сводный лист по 7 моментам: `SRC | MANNEQ | OLD 336 | C1 FL 1344 | C2 FL 896 | C3 FL 672 | C4 R2V 1344`.
- `09_c1_vs_c4_closeup.jpg` — крупное сравнение стиля и композиции `SRC | MM | C1 FL2VA 1344 | C4 Ref2VA base_25 1344`.
- `10_shot2_lipsync_c1_vs_c4.jpg` — покадровый аудит взгляда и липсинка на крупном плане `Shot 2` (`f100..f160`).
- `11_all_11row_strict_vs_weak.jpg` — 11-рядное сравнение `strict` vs `weak_reference` (`SRC | MM A1 | OLD | C1 | C1w | C2 | C2w | C3 | C3w | C4 | C4w`).
- `12_shots_345_weak_vs_strict.jpg` — крупно планы 3–5 (возврат боевой стойки Девушки и паучьего приседа на `C1w/C4w/C2w/C3w`).
- `13_direct_vs_old_4row.jpg` — прямой живой исходник без манекенов (`SRC | OLD MM336 | D1 SRC672 | D2 SRC336`).
- `14_mouth_draft_vs_lms_audit.jpg` — доказательный аудит рта `D1_draft` vs `D1_lms` и `C1_draft` vs `C1_lms` (`f110`, `f128` раскрытие в «О»).
- `15_master_13row_all_variants.jpg` — общий мастер-лист всех 13 строк (`SRC + MM A1 + OLD + D1 + D2 + C1/C1w + C4/C4w + C2/C2w + C3/C3w`).
- `16_d1_lms_audio_prompt_zoom_ab.jpg` — зум-аудит `D1 draft` vs старый `LMS` (`audio=none`, фотопромпт) vs новый `LMS` (`audio=input`, 2D-промпт): исправлены `f110`, `f128` и `f290`.
- `17_fight_2d_3row_sheet.jpg` — боевая 2D-сцена `127–142s` (`SRC | 2D DRAFT | 2D LMS+audio`).
- `18_fight_2d_detail_2row.jpg` — крупные кадры драки `1.4s..14.4s` (прыжок Босса, пинок над столом, вспышки, обрушение коробок).
- `19_fight_lock_master_9row.jpg` — 9-рядное сравнение `005_fight_motion_lock_ab` (`SRC | 004_LMS | 1A | 1B_DRF | 1B_LMS | V2_CNET | V3_A1 | V3_C1 | V3_C4_LMS`), включая баги `V3_C4` на `f20` и `f296/f355`.
- `20_fight_lock_closeup_6pt.jpg` — крупные планы ударов `005_fight_motion_lock_ab` (`f128, f215, f255, f296, f330, f355`).

Тяжёлые видеоролики (**только на `V:`**, без hardlink):

- **Интерактивные галереи (`v2.3`):** [`Compare_Mannequin_Master.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/11_mannequin_master/Compare_Mannequin_Master.html) · [`Compare_Fight_Motion_Lock.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/11_mannequin_master/Compare_Fight_Motion_Lock.html)
- **Папка:** `V:\Tela_Output\Knowledge_Base_Demos\11_mannequin_master\` (`videos/` — `001`, `videos_v2/` — `005` `A1+C1..C4`, `videos_v3_weak/` — `C1w..C4w`, `videos_v4_direct/` — `D1/D2` с `LMS` и без, `videos_v5_lms_audio/` — A/B `003_lms_audio_prompt_ab`, `videos_v6_fight_2d/` — боевая 2D-сцена `004`, `videos_v7_fight_lock/` — все 11 MP4 + `00_compare_grid_3x2_all_variants.mp4` из `005_fight_motion_lock_ab`, `guides/`, `refs/`, `sheets/`, `logs/`).
