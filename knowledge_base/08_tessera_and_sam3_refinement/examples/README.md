# Примеры (`08_tessera_and_sam3_refinement/examples/`)

Лёгкие JPG-превью (`<2 МБ` каждый). Полные `.mp4` находятся на `V:`:
- `01_tessera_b4p_vs_b4o_b4l_b4m_sofia.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\expB_stage2\`
- `02_x2_vae_vs_tessera_compare.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\draft_lora_compare\`
- `03_clean_v4_vs_mr05_2k_details.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\full_cycle_ab_s090\`
- `04_draft_loras_compare.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\draft_lora_compare\`
- `05_sam3_sofia_before_after.jpg` · `06_sam3_bender_before_after.jpg` · `07_sam3_mech_before_after.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\sam3_refine_checks\`
- `08_robbie_dream_cat_duplication_fix.jpg` → `V:\Tela_Output\Sessions\2026-12-20\001_robbie_dream\artifacts\renders\{C_draft,C_2K,C_bg_2K}.mp4`
- `09_sam3_union_vs_separate.jpg` · `10_sam3_remove_bender_v1_vs_v2.jpg` · `11_sam3_bender_flag.jpg` · `12_sam3_car_ferrari_v1_vs_v2.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\sam3_refine_checks\`
- `22_sam3_v5_cpp_ab_raw_halo_zoom.jpg` · `23_sam3_v5_cpp_ab_stitched_0_5_0.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\sam3_refine_checks\ab_s1_run{A,B}_*_tight_0_5_0_2688.mp4` (`_build\stage-6934-sm89\bin\tela.exe` A/B)
- `24_sam3_s2_reverse_shot_vs_fwd.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\sam3_refine_checks\ab_s2_{fwd,rev}_runB_tight_0_5_0_2688.mp4` (`bin\tela.exe` + `RUN B` дефолты + `--reverse-shot`)
- `25_sam3_lp_planner_vs_ema_0clip.jpg` → сравнение `EMA` vs детерминированный `lp_tracked` на `sofia_masks.npz` и `bender_masks_wide.npz`
- `26_sam3_v6_full_tv4_vs_base25.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\sam3_refine_checks\B_MR05_sam3_car_ferrari_v6_{turbo_v4,base_25}_2688.mp4` (`302/302`, `RUN B` + `s2 --reverse-shot`)
- `27_sam3_v6_seamfix_f115_116.jpg` → `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\outputs\sam3_refine_checks\B_MR05_sam3_car_ferrari_v6_{turbo_v4,base_25}_seamfix_2688.mp4` (9f причинное продолжение `f107..f115` `mask=0` → `f116..f230`; в плеере `16 fps`: `77→78`)
- `31_tessera_hq6_4way_anticlone_distant_car_f112.jpg` · `32_tessera_hq6_4way_grain6_200pct.jpg` → `V:\Tela_Output\Sessions\2026-12-22\tessera_draft_lms_ab\Compare_4Way_Tessera.html` (`{3_Tessera_HQ6_from_LMSDraft,4_Tessera_HQ6_TileSafe,5_Tessera_HQ6_AutoTileRefs,6_Tessera_HQ6_AutoTileRefs_MicroGrain}.mp4`)
- `33_tessera_microrelief_6way_200pct.jpg` · `34_tessera_preupscale_before_after_200pct.jpg` → `V:\Tela_Output\Sessions\2026-12-22\tessera_draft_lms_ab\Compare_MicroRelief_All.html` (`{5,6,7,8,9a,9,10a,10}_*.mp4`, архив исследования микрорельефа, `OpenJutsu Soft-Guide`, `4x-UltraSharp 2K → HQ5` и `SeedVR2-7B-Sharp ×2 → HQ5`)
