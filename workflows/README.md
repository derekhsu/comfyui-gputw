# Bundled Workflows

隨 image 出貨的現成 workflow，bake 進 base image 的 `/opt/comfyui/user/default/workflows/`。

## 前提：user-directory 行為（2026-08-22 實測）

- ComfyUI 預設 user dir = `/opt/comfyui/user`（`folder_paths.py:72`），啟動時動態建立
- UI Workflow 面板實際讀取 `<user-dir>/default/workflows/`（`default` 是單人模式的固定 username）
- 啟動帶 `--user-directory <path>` 時改讀 `<path>/default/workflows/`，**baked 的不會出現**

因此：

| 平台 | 啟動方式 | baked workflow 可見性 |
|---|---|---|
| vast.ai | 無 volume → **不要帶 `--user-directory`** | ✅ 開箱即用 |
| GPUtw | 有 `/vault` persistent volume → 帶 `--user-directory /vault/comfyui-user` | ❌ 需要時手動 cp |

## 檔案

| 檔案 | 格式 | 模型組合 | 用途 |
|---|---|---|---|
| `krea2_identity_edit_turbo.json` | editor（UI） | Turbo int8 + TE bf16 + wan VAE | 一般編輯（8 steps, CFG 1） |
| `api/krea2_identity_edit_turbo_api.json` | API | 同上 | 程式化執行（POST /api/prompt） |
| `api/krea2_identity_edit_raw_api.json` | API | Raw int8 + TE int8 + wan VAE | 移除類編輯（20 steps, CFG 3） |
| `qwen_image_2.1_t2i.json` | editor（UI） | Qwen-Image-2.1 int8 + TE int8 + bf16 VAE | 文生圖（native 2K, alpha） |
| `qwen_image_2.1_image_edit.json` | editor（UI） | 同上 | 指令式編輯（多圖參考 `<image1>`…`<image16>`） |
| `MiniMax H3/Minimax H3 Cinematic Version.json` | editor（UI） | H3 fl2va+ref2va hybrid int8 + qwen3vl_32b NVFP4-AWQ TE + video VAE int8_convrot + audio VAE fp32 + latent upscaler | 文生/圖生/首尾幀/多參考影片一條 workflow（兩段式 latent upscale → ~1080p，UniBlockSwap 8GB 低 VRAM 模式） |
| `MiniMax H3/H3 Continuum/MiniMax_H3_Continuum_V39.json` | editor（UI） | H3 fl2va int8 convrot + qwen3vl_32b NVFP4-AWQ TE + video VAE int8 + audio VAE fp32 | H3 長片分段導演台 V3.9 標準（chunk 逐段採樣＋審片/Take 重試＋指定段重生，破 15s 上限） |
| `MiniMax H3/H3 Continuum/MiniMax_H3_Continuum_V39_Reference_Inline.json` | editor（UI） | 同上 | V3.9 + Reference Images V3.9 inline 版（Image 1–9 槽＋單一 Sampler 連線，`@R1` 恆指 Image 1） |
| `MiniMax H3/H3 Continuum/MiniMax_H3_Continuum_V39_Turbo_Sample.json` | editor（UI） | 同上＋一個 LightX2V Turbo LoRA | V3.9 Turbo 示範（2×8s，啟用一個 LoRA 槽；標準版 LoRA 全關） |
| `MiniMax H3/H3 Continuum/MiniMax_H3_Continuum_V38X2.json` | editor（UI） | 同上 | V3.8X2 舊版線，Reference 走舊 sockets，不會自動轉 V3.9 |

Qwen-Image-2.1 workflow 來源：官方 `Comfy-Org/workflow_templates`（`image_qwen_image_2_1_t2i` / `image_qwen_image_2_1_image_edit`）。需要 ComfyUI ≥ commit `6bfaacc`（PR #16400）；模型見 `presets/qwen-image-2.1-3090.yaml` / `qwen-image-2.1-5090.yaml`。5090 使用者可在 loader 把 diffusion 換成 `qwen_image_2.1_bf16.safetensors`。

Editor 版來源：節點包 `comfyui-krea2edit/workflows/krea2_identity_edit.json`。API 版已於 2026-08-22 在 instance 48375544 冒煙測試通過（turbo 版）。

需要 Identity Edit LoRA + Krea2Edit 節點包：見 `presets/krea2-identity-edit-*.yaml` 與 skill reference。

MiniMax H3 workflow 來源：Civitai `luckyboy2026`「MiniMax H3 All-In-One Uncensored Workflow (NSFW)」Cinematic Version（model 2906001 / version 3343002, 2026-09-20）。內建 LoRA 疊：lightx2v hybrid 4–8step Turbo（0.7）＋電影感/Cinema 風格（0.7/1.0）＋MysticXXX_MMH3-V1 uncensored（0.5）。需要 custom nodes：KJNodes、VideoHelperSuite（兩者已在 `custom-nodes.txt`）、`smthemex/ComfyUI_UniBlockSwap`、`LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler`（後兩者**尚未收錄**，要跑此 workflow 需先補進 `custom-nodes.txt` 重建 image）。

H3 Continuum workflow 來源：`ukr8b3g-cmyk/ComfyUI-H3-Continuum` `examples/workflows/`（V3.9.10，2026-10-26 拉取，收在 `MiniMax H3/H3 Continuum/` 子目錄）。需要 custom nodes：Continuum 本體（`ukr8b3g-cmyk/ComfyUI-H3-Continuum`）、Spectrum-MiniMax-H3（`xmarre/ComfyUI-Spectrum-MiniMax-H3`，可選加速；已於 2026-10-26 一起收進 `custom-nodes.txt`，workflow 裡關掉 Spectrum group 也能跑）、rgthree-comfy、KJNodes（後兩者原先已在）。模型：diffusion `minimax_h3_fl2va_pruned_int8_convrot`、TE `qwen3vl_32b_minimax_h3_nvfp4_awq`（type `minimax`）、video VAE int8、audio VAE fp32；Turbo Sample 另需一個 LightX2V Turbo LoRA。
