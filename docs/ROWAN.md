# Rowan · interactive artwork

This is an original, AI-assisted coastal navigator drawn for this project. No personal reference model, PSD cache, trained weights or cloud player is bundled. The existing four illustrations in `ui/coast.webp` have separate local mesh rigs. The two cats, navigator and lighthouse retain their original compositions.

## Production receipt

- Art direction: adult navigator in a three-quarter side view, watching the controls rather than the viewer, copper bob, star hairpin, teal lapels. A second illustration supplies the open mouth. The first costume was rejected: layering lost part of the scarf and left bright hair fringes.
- [BiRefNet HR](https://huggingface.co/ZhengPeng7/BiRefNet_HR-matting) matte → [Live2D Forge](https://github.com/pengx17/live2d-forge) prep → 1024 × 1024 RGBA. Source artwork SHA-256 `6a007e1eb4c0ce1638106c742a9ebf979cec60bff051c166759d4757b3b2f414`.
- [See-Through](https://github.com/shitagaki-lab/see-through) at `fc4440db`: [LayerDiff3D](https://huggingface.co/layerdifforg/seethroughv0.0.2_layerdiff3d), seed 42, 18 full and 14 head steps. The first tight crop cut the outer hair. The final head pass covers (136, 0)–(896, 760), 1.347×. The registered full-scale lash layer keeps the foreshortened eye clear. [Marigold depth](https://huggingface.co/24yearsold/seethroughv0.0.1_marigold) fast mode. Inference used cached weights offline.
- The original split left gaps around the shoulder. A separately drawn, registered jacket guide includes both sleeves, without a duplicate handwear layer. The original art, guide and mouth reference were created for this release.
- Forge built a 2048 × 2048 PSD (24 art layers) and a 27-texture K2D1 model with 15 hair strands, one rigid pin and four registered mouth meshes. Body physics are disabled. [The complete 28-check report](../assets/rowan-integrity.json) passed with the original quality thresholds; no external visual verifier ran.
- Side-view model SHA-256: `f5c1758380c7ec7050c5ebc1f79c6d03d758cbd06af553b254e27a2326f2e102`. The [bundle test](../tests/test_rowan.py) checks the digest, header, layers, mouth, texture bounds and report.

## Motion

The compact Canvas player uses the actual embedded textures and rig coordinates. It projects head planes at different depths, clips the pupils to their authored outlines, follows pointer and keyboard focus, and samples the lip meshes at their authored opening keys. The small yaw and pupil movement never return to a frontal pose. The same hairpin is drawn at the active control edge. It is not a generic replacement for the Forge WebGPU stage, and does not load third-party models, audio or scripts. The format is not a Cubism `.moc3` export.

The control layer listens for intent (hover, focus, press) separately from an operation result. Animation cannot authorize a write. A lost or disabled renderer must leave ordinary buttons and status text usable. The global pause, reduced-motion preference and hidden-document state stop motion.

Use `node tests/export_ward_motion.js NEW_DIRECTORY` to inspect the original Motion3 tracks. See the [Forge license](../assets/LICENSE-live2d-forge.txt) for the upstream format and runtime reference.

## Live control surfaces

The desktop [surface renderer](../widgets/surface/ward_surface.c) raycasts the button shapes and highlights in response to tilt, hover and pressure. The [shoreline](../widgets/surface/ward_coast.inc) receives one state byte per device, a selection index, the chosen accent and a pose. No names, addresses, credentials or actions are inputs. The order follows the list. Height is decorative, not a latency chart.

Native buttons own text, focus and confirmation. Without the optical library the labels still work. In the same-window settings view the existing motion clips drive the projection of actual HTML controls. No second style prompt or browser is needed.

## Original gallery artwork

The separate web gallery retains its illustrated links, spanner and palette. The object's authored alpha goes through Forge prep, then the See-Through Marigold object-depth pass (offline, seed 42, 768, one step). The registered RGBA and depth maps in `assets/ward-charms*.png` are the reproducible inputs; no model weights are needed to render the controls.

Run `node tests/export_native_poses.js NEW_DIRECTORY` with `WNK_TEST_BROWSER` pointing to a trusted Chromium. The exporter projects the props by depth, lights them, adds the navigator's pin on hover and samples rest, hover, press and unavailable states. `widgets/ward-actions.png` uses 256 × 96 cells and carries no labels. The gallery uses pre-rendered states rather than an always-on 3D graphics engine. The actual native or HTML button remains the hit target, keyboard focus and source of the accessible label. Removing artwork must never make an action executable.

## 中文摘要

巡线员是本项目新绘的角色，使用本地制作工具完成去背、全身和头部拆层、深度提取、PSD 合成与 K2D 绑定。角色始终侧身：面板左上角朝右看向内容区，网页右侧朝左。扩大头部拆层范围并单独补绘包含双袖的服装图层，最终 27 个纹理层，工具质检 28 项全部通过。浏览器小窗用轻量播放器驱动眼神、头部、发束和口型，按下控件时出现的星芒来自模型发饰。停用动效或模型不可用不影响设备操作。四幅原有场景保留各自的网格动画。
