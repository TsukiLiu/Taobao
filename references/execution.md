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

## 2. 复核单鞋与双鞋

```bash
python3 "$SKILL_DIR/scripts/shoe_layout.py" side-review \
  --inventory "/临时目录/inspect/inventory.json" \
  --mapping "/临时目录/mapping.json" \
  --work "/临时目录/side-review"
```

打开 `side-review.json` 列出的放大对照，逐款确认左列 C1 为单鞋正侧，右列 C3 为双鞋斜侧。同一行的两张原片用款色编号关联，款色和文件路径记录在 JSON 里。发现对调时修改当前款色的图位表，再看改好的配对。

## 3. 生成 JPG

```bash
python3 "$SKILL_DIR/scripts/shoe_layout.py" render \
  --inventory "/临时目录/inspect/inventory.json" \
  --mapping "/临时目录/mapping.json" \
  --output "/成品父目录"
```

脚本在成品父目录下建立独立批次目录，写入两套成品和 `处理记录.json`，并复读每张 JPG 的尺寸、色彩配置和采样。

- 默认使用包内的 `assets/logo.png` 和两个标语图层。替换时传 `--logo "/透明Logo.png"` 或 `--copy "新标语"`。渲染新标语自动查找本机 DIN Condensed Bold，也可传 `--font "/字体文件"`。
- C5、C6 两种画幅均为原片满版裁切。处理记录会列出实际缩放尺寸及裁切起点。需要微调时，在该款映射里加入 `c5_crop` 或 `c6_crop`，值为如 `{"方图": [0, 731], "长图": [0, 186]}` 的坐标表。根据对应图位的缩放尺寸选择坐标，裁切框须完整落在缩放后的原片内。
- 背景特征不够明确、Logo 不可读、文案放不下，或 C5/C6 裁切区包含透明像素、超出原片时，脚本记录受影响的图位和理由，其余图位继续。缺图款不计为完成。

## 4. 复核成品

```bash
python3 "$SKILL_DIR/scripts/shoe_layout.py" review "/实际批次目录" --work "/临时目录/review"
```

打开 `review.json` 中的图片看实际交付内容。C5、C6 先核对四边均由原片盖满，再核对后跟或前掌及标语间距。若画布内出现拼接缝或补色带，以原片改裁切位置。需要再次检查定位时直接打开对应原片和成品。款色齐全并通过画面核对以后，按用户要求交付成品目录或 ZIP。

```bash
python3 "$SKILL_DIR/scripts/shoe_layout.py" pack "/已验收批次目录"
```

ZIP 仅包含该批次的成品图，根目录直接按款色组织。脚本读取 JPEG 并检查文件清单和压缩包完整性。
