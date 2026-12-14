# 海岸画廊 · 动作文件交接

**范围**：八份原创动作，使用 [Live2D Cubism 的 motion3.json 格式](https://github.com/Live2D/CubismSpecs/blob/master/FileFormats/motion3.json.md)。画廊和正式 Web 小窗播放同一组关键帧。网页使用本项目自己的网格绘制，不需要账号、远程脚本或模型下载。设备页的巡线员使用原创 K2D 模型。三端原生窗共用同源姿态表，保留矢量回退。

**这不是一个完整的 Cubism 模型包。** 动作是时间曲线，不包含角色网格、纹理或引擎。要在官方播放器里看到同一角色，需要已授权、参数已绑定的模型及对应运行库。模型资源的关系见[官方 Web 模型说明](https://docs.live2d.com/zh-CHS/cubism-sdk-manual/model-web/)。

## 怎么体验

1. 打开动态画廊，划过四个小窗，轻触或横向拖动封面角色。按「一起打招呼」对照四款回应。屏幕较窄时可点右上角的心形图标。
2. 点「外观」切换配色、角色和布局；用「按住看原样」对照。按 Esc 撤销。点「完成」后可分别保存 A–D。紫藤专注可随时展开或收起六项读数。
3. 画廊总开关暂停所有小窗，单个小窗的暂停键只管本款。系统减少动态效果和强制颜色优先。暂停、窗口不可见或主画面离开视口时停止角色绘制；检查与回滚倒计时独立运行。
4. 控件保留原生输入行为。移动指针、按下和松开控制边缘变形与回弹。文本框和滑杆的效果较轻，不会自动提交。只有主界面响应指针所在位置，不记录按键内容或指针轨迹。

## 原生窗口与设备页

- [巡线员制作记录](ROWAN.md)列出全图和头部拆层、衣袖修正、口型及完整质检。设备页的 Canvas 播放器读取 27 层纹理、眼睑轮廓、头部参数、头发锚点和七档口型。状态复查独立于动效。
- 用浏览器从实际播放器导出 `widgets/ward-poses.png` 与 `widgets/ward-pin.png`：先把 `WNK_TEST_BROWSER` 设为受信任的 Chromium 可执行文件路径，再运行 `node tests/export_native_poses.js NEW_DIRECTORY`。只写到新目录。导出结果与分发文件分别核对后再更新，勿在仓库中放浏览器配置。
- 五种选择各 16 格：九向视线、三格眨眼、三格招呼及静止姿态。原生桌宠用岬灯猫，展开面板默认使用侧脸巡线员，左上角可切换深海猫、晴空巡线员、灯塔或星夜猫；按压装饰来自模型发饰。原生窗用平台定时器选帧和变换，并不在后台启动完整 WebGPU 播放器。
- 控件发饰图层不参与鼠标命中；隐藏窗口或减少动效时暂停。无外部网络、账号或模型安装要求。

## 文件与参数

| 动作 | 秒 | 使用位置 |
|---|---:|---|
| `idle.motion3.json` | 10.80 | 循环。双眼开合、视线、头部、呼吸、发丝。 |
| `ocean.motion3.json` | 1.12 | 深海猫：眯眼、抬头和耳尖轻动。 |
| `pilot.motion3.json` | 1.28 | 巡线员：点头、微笑，发丝随后回摆。 |
| `beacon.motion3.json` | 1.55 | 暖砂：两次灯闪，海面和草坡随风起伏。 |
| `iris.motion3.json` | 1.45 | 紫藤猫：单眼眨动、歪头。画廊另绘流星。 |
| `control-press.motion3.json` | 0.10 | 按下，从静止到压缩。 |
| `control-release.motion3.json` | 0.32 | 松手，从当前形变量回弹。 |
| `control-focus.motion3.json` | 0.32 | 键盘聚焦或选值，轻抬后复位。 |

- 角色主要使用[标准参数 ID](https://docs.live2d.com/en/cubism-editor-manual/standard-parameter-list/)，如 `ParamEyeLOpen`、`ParamEyeROpen`、`ParamEyeBallX/Y`、`ParamAngleX/Y/Z`、`ParamMouthForm`、`ParamBreath`、`ParamHairFront`。斜线表示多个独立 ID。
- 自定义参数：`ParamEar`、`ParamWind` 和 `ParamControlPress` 为 -1 至 1；`ParamBeaconLight` 和 `ParamControlLift` 为 0 至 1。接收模型应把自定义 ID 绑定到对应部件，不能靠动作文件自动生成贴图或控件。
- 仅使用线性段。时间以秒为单位，声明帧率 30。实际绘制节拍取决于可见性、交互和渲染器，角色与手势按经过时间采样，不靠累加帧数。
- 在仓库根目录运行 `node tests/export_ward_motion.js NEW_DIRECTORY`，导出与运行时相同的八份文件。目录必须不存在。首次验证用 `node --test tests/ward-mesh.test.js`。

## 实现边界

- `ui/ward-clips.js` 是关键帧唯一来源。仅采样项目自带的曲线，不执行用户上传代码。
- `ui/ward-mesh.js` 在插画坐标中定义眼睑、头部、耳尖、头发、衣料及景物的权重。边界固定，眼部网格局部加密。四个场景共用原始海岸图，不复制四份大图。
- `ui/ward-paint.js` 先用 WebGL。不可用或上下文丢失时切换到同一张网格的 Canvas 软件绘制；再不支持则显示静态图。
- `ui/ward-scene.js` 只处理角色姿态、可见性和输入。按钮、导航、折叠项、读数、表单及画廊外层控件由 `ui/ward-motion.js` 处理，不参与任何诊断或保存决策。
