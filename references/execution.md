# 执行说明

以技能目录为 `SKILL_DIR`。脚本使用 Python 3.10+ 和 [依赖清单](../scripts/requirements.txt)。如果 Python 已能导入 Pillow，直接使用 `python3`。本机有 uv 时也可以用 `uv run --no-project --with-requirements "$SKILL_DIR/scripts/requirements.txt" python` 作为运行前缀。中间文件放任务的临时工作目录。

## 1. 生成原片预览

```bash
python3 "$SKILL_DIR/scripts/shoe_layout.py" inspect "/原片目录" --work "/临时目录/inspect"
```

脚本读取 EXIF 方向。打开清单里各款的 `sheets`，将照片与对应款色的 `photos` 中的编号关联。编号仅在各自款色内有效，按实际画面分配。用户明确指定同批替换 Logo 时，可以在此步传 `--logo "/透明Logo.png"` 以从原片候选中排除该文件。

映射文件示例。下列编号只示意数据结构，由本批联系表重新决定实际编号。

```json
{
  "styles": [
    {
      "source": "素材子目录名",
      "name": "用户给的款号_色号",
      "slots": {"C1": 1, "C2": 6, "C3": 2, "C4": 3, "C5": 4, "C6": 5}
    }
  ]
}
```

`source` 使用清单中的原样值。`name` 可省略。先省略尚未确认的图位，继续处理其余照片。保持清单与原片一致。

## 2. 复核视角

```bash
python3 "$SKILL_DIR/scripts/shoe_layout.py" angle-review \
  --inventory "/临时目录/inspect/inventory.json" \
  --mapping "/临时目录/mapping.json" \
  --work "/临时目录/angles"
```

逐款查看 `angle-review.json` 的 C1/C3 和 C5/C6 大图对照，再打开其中 C5、C6 的原片路径确认鞋跟或鞋尖。C4 缺少真正的大底视角时，从映射里省略 C4。C6 无合适前掌原片而使用替代视角时，在该款对象里填写 `"c6_note": "原片限制及实际采用的视角"`。

`side-review` 使用相同参数，单独输出 C1/C3 的裁切放大对照及 `side-review.json`。

## 3. 生成 JPG

```bash
python3 "$SKILL_DIR/scripts/shoe_layout.py" render \
  --inventory "/临时目录/inspect/inventory.json" \
  --mapping "/临时目录/mapping.json" \
  --output "/成品父目录"
```

脚本在成品父目录下建立独立批次目录，写入两种画幅的成品和 `处理记录.json`，并复读每张 JPG 的尺寸、色彩配置和采样。方图 C1 在叠加 Logo 前的底图自动另存为 `方图/y.jpg`。

- 默认使用包内的 `assets/logo.png` 和两个标语图层。替换时传 `--logo "/透明Logo.png"` 或 `--copy "新标语"`。渲染新标语自动查找本机 DIN Condensed Bold，也可传 `--font "/字体文件"`。
- macOS 14+ 且本机可运行 Swift 时，渲染在本地调用 Vision 前景蒙版，识别鞋体轮廓并排除地面投影。原片的自然投影保留在成品中。蒙版定位异常或不可用时，使用已核实的 `"bboxes": {"C1": [左, 上, 右, 下]}`。坐标对应 EXIF 校正后的原片，只框鞋体，右、下为排他边界。若只能按色差估算，成品记录会提示人工复核。
- C5、C6 两种画幅均为原片满版裁切。处理记录会列出实际缩放尺寸及裁切起点。需要微调时，在该款映射里加入 `c5_crop` 或 `c6_crop`，值为如 `{"方图": [0, 731], "长图": [0, 186]}` 的坐标表。根据对应图位的缩放尺寸选择坐标，裁切框须完整落在缩放后的原片内。
- 背景特征不够明确、Logo 不可读、文案放不下，或 C5/C6 裁切区包含透明像素、超出原片时，脚本记录受影响的图位和理由，其余图位继续。缺图款不计为完成。

## 4. 复核成品

```bash
python3 "$SKILL_DIR/scripts/shoe_layout.py" review "/实际批次目录" --work "/临时目录/review"
```

打开 `review.json` 中的图片看实际交付内容。方图联系表中对照 C1 和 Y 图，检查 Logo 去除区域及鞋身细节。C5、C6 先核对四边均由原片盖满，再核对后跟或前掌及标语间距。若画布内出现拼接缝或补色带，以原片改裁切位置。需要再次检查定位时直接打开对应原片和成品。款色齐全并通过画面核对以后，按用户要求交付成品目录或 ZIP。

`处理记录.json` 在定位有独立鞋体轮廓时列出 C1–C4 水平中心偏移、C5 可见宽度占比与后跟出界检查、C5/C6 到首行文案的垂直距离。若鞋体外框和文案区域相交，查看实际字形与鞋身是否重叠。C6 在有效满版裁切范围内仍无法避让文字时，记录原片限制和实际处理。汇报缺图、替代视角和其他未通过的项目。

```bash
python3 "$SKILL_DIR/scripts/shoe_layout.py" pack "/已验收批次目录"
```

ZIP 仅包含该批次的成品图，根目录直接按款色组织。脚本读取 JPEG 并检查文件清单和压缩包完整性。

## 5. 已有套图补 Y 图

1. 逐款检查 `方图/C1.jpg` 是 1600 × 1600，并确认左上角 Logo 的边界。每款的输出为同目录的小写 `y.jpg`。已有合格 Y 图可直接沿用。
2. 有可编辑底图时，关闭左上角 Logo 图层后另存。只有 JPG 时，按原图背景局部修复 Logo。已核实为均匀纯色的背景可取同一张 C1 的干净背景补齐，覆盖字边及 JPEG 压缩痕迹。逐款取色并核对边界，再决定能否复用同一补丁。
3. 复读输出，核对尺寸、色彩配置和 Logo 区域。对比 C1，确认构图、阴影、鞋面和鞋底标识及其他画面内容与原图一致。保留原始 C1 和成品目录里的其余文件，只新增 Y 图。找不到方图 C1 或不能无痕修复时，在回报中列明对应款色。
