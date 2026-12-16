# 淘宝橱窗图自动套图

按《淘宝橱窗图 Agent 制作标准 v1.2》制作鞋款商品图。每个款色使用六张原片，输出七张方图和六张长图。

## 快速使用

1. 解压技能包，把完整的 `taobao-shoe-window-images` 文件夹交给 Agent，并让它读取其中的 `SKILL.md`。
2. 提供原片目录。单款直接选原片文件夹，多款可把每个款色放进一个子文件夹。照片可沿用原文件名。
3. 发一句话即可开始。输出位置可省略，Agent 会使用当前任务的输出目录。

> 用 `taobao-shoe-window-images` 处理这个鞋图目录。

Agent 按画面分配 C1–C6，逐款打开 C5、C6 原片确认后跟和前掌，再渲染两种画幅。运行环境使用 Python 3.10+ 和 Pillow。macOS 14 及以上可通过 Swift 调用本机前景蒙版，排版以排除投影后的鞋体为准。缺图和视角限制写入处理记录。

## Logo 和标语

- 首图自动使用包内的透明 Logo PNG。
- 其余五张自动使用对应画幅的默认标语图层。
- 方图额外输出一张 `y.jpg`，与方图 C1 共用底图，省去左上角 Logo。
- 换 Logo 时把新的透明 PNG 交给 Agent。换标语时直接发文字，环境需要可用的 DIN Condensed Bold 字体。

默认标语

```text
CLASSIC SILHOUETTE EVERGREEN SHOE STYLE  from  3UNBIND
```

## 输出内容

```text
鞋款套图_日期时间/
├── 款号_色号/
│   ├── 方图/    C1.jpg 至 C6.jpg，加 y.jpg（1600 × 1600）
│   └── 长图/    C1.jpg 至 C6.jpg（1125 × 1500）
└── 处理记录.json
```

C5、C6 的方图和长图都由原片等比缩放后裁切，四边满版，禁止留边或补边。C5 保留后跟，C6 保留主鞋前掌。缺图和失败原因写入处理记录。需要 ZIP 时，在给 Agent 的指令里加一句“验收后打包 ZIP”，压缩包会保留款色和两种画幅的目录结构。

包内的 `references/production-standard.md` 是制作规范，`references/execution.md` 是 Agent 的执行说明。
