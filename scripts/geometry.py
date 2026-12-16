"""Layout plans with full-bleed source crops for C5 and C6."""
from collections import Counter
from dataclasses import dataclass
from math import ceil, floor

from PIL import Image, ImageChops

REFERENCE_BACKGROUND = (221, 221, 213)
ANGLES = {
    "C1": "单鞋正侧", "C2": "双鞋俯拍", "C3": "双鞋斜侧",
    "C4": "单鞋大底", "C5": "后跟特写", "C6": "前掌特写",
}
DEFAULT_COPY = "CLASSIC SILHOUETTE EVERGREEN SHOE STYLE  from  3UNBIND"

REFERENCE_SOURCES = {
    "C1": ("11.271336.jpg", (4660, 4660), 4191817),
    "C2": ("11.271417.jpg", (5483, 7310), 9753690),
    "C3": ("11.271344.jpg", (4494, 5993), 4657792),
    "C4": ("11.271355.jpg", (4250, 6375), 4164807),
}
C6_PRESETS = {
    "1ok": ("12.51884.jpg", (731, 186)),
    "2ok": ("12.51873.jpg", (800, 188)),
    "3ok": ("12.51881.jpg", (800, 188)),
    "4ok": ("12.51875.jpg", (800, 188)),
}


@dataclass(frozen=True)
class Layout:
    directory: str
    size: tuple
    logo: tuple
    copy: tuple
    boxes: tuple
    reference: tuple
    toe_y: int
    preset_index: int


LAYOUTS = (
    Layout(
        "方图", (1600, 1600), (104, 106, 377), (1462, 52, 23, 0.52),
        ((200, 564, 1196, 476), (372, 280, 812, 1000), (200, 596, 1200, 456),
         (200, 588, 1200, 436), (0, 276, 1308, 1020)),
        ((1639, 1639, -32, -19), (1386, 1848, 98, -173), (1558, 2077, 57, -259),
         (1477, 2216, 27, -302)),
        1355, 0,
    ),
    Layout(
        "长图", (1125, 1500), (68, 242, 274), (1368, 42, 19, 0.43),
        ((140, 624, 844, 336), (224, 368, 660, 808), (140, 592, 844, 324),
         (140, 604, 844, 308), (0, 348, 1008, 792)),
        ((1157, 1157, -23, 212), (1125, 1500, 0, 0), (1100, 1467, 38, -10),
         (1039, 1559, 18, -21)),
        1281, 1,
    ),
)


@dataclass(frozen=True)
class Region:
    box: tuple
    area: int


@dataclass(frozen=True)
class Composition:
    box: tuple
    background: tuple
    toe_bottom: float | None = None
    secondary: tuple | None = None


def iround(value):
    return floor(value + 0.50000001)


def clamp(value, lower, upper):
    return max(lower, min(value, upper))


def dominant_background(proxy):
    width, height = proxy.size
    colors = proxy.load()
    rim = (
        [colors[x, y] for x in range(0, width, 3) for y in (0, height - 1)]
        + [colors[x, y] for y in range(0, height, 3) for x in (0, width - 1)]
    )
    buckets = Counter(tuple(c // 12 for c in p) for p in rim)
    key, _ = buckets.most_common(1)[0]
    peak = tuple(iround(sum(p[i] for p in rim if tuple(c // 12 for c in p) == key)
                        / buckets[key]) for i in range(3))
    nearby = [p for p in rim if max(abs(a - b) for a, b in zip(p, peak)) <= 9]
    if len(nearby) < len(rim) * 0.32:
        raise ValueError("边缘未识别到稳定纯色，需要原片定位点或人工复核构图")
    return Counter(nearby).most_common(1)[0][0]


def foreground_regions(proxy, background):
    width, height = proxy.size
    delta = ImageChops.difference(proxy, Image.new("RGB", proxy.size, background)).split()
    distances = ImageChops.lighter(ImageChops.lighter(delta[0], delta[1]), delta[2])
    pending = bytearray(distances.point([int(v >= 8) for v in range(256)]).tobytes())
    regions = []
    for index, exists in enumerate(pending):
        if not exists:
            continue
        pending[index] = 0
        queue = [index]
        left, top, right, bottom, area = width, height, 0, 0, 0
        while queue:
            y, x = divmod(queue.pop(), width)
            left = min(x, left)
            top = min(y, top)
            right = max(x + 1, right)
            bottom = max(y + 1, bottom)
            area += 1
            for near_y in range(max(0, y - 1), min(height, y + 2)):
                start = near_y * width + max(0, x - 1)
                for cell in range(start, near_y * width + min(width, x + 2)):
                    if pending[cell]:
                        pending[cell] = 0
                        queue.append(cell)
        if area >= 12:
            regions.append(Region((left, top, right, bottom), area))
    return sorted(regions, key=lambda region: region.area, reverse=True)


def toe_edge(proxy, box):
    # Locate the sole-to-shadow edge near the bottom of the main shoe.
    colors = proxy.convert("L").load()
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    edges = []
    for x in range(iround(left + width * 0.10), iround(left + width * 0.58), 3):
        strongest, edge = 8, None
        for y in range(max(4, iround(bottom - height * 0.21)), min(proxy.height - 4, bottom - 1)):
            contrast = abs(colors[x, y - 3] + colors[x, y - 2] - colors[x, y + 1] - colors[x, y + 2]) / 2
            if contrast > strongest:
                strongest, edge = contrast, y
        if edge is not None:
            edges.append(edge)
    return sorted(edges)[int((len(edges) - 1) * 0.8)] if len(edges) >= 3 else bottom


def composition(image, slot, subject_box=None):
    proxy = image.convert("RGB")
    if "A" in image.getbands():
        proxy.paste(REFERENCE_BACKGROUND, (0, 0, *proxy.size), ImageChops.invert(image.getchannel("A")))
    proxy.thumbnail((360, 360), Image.Resampling.BICUBIC)
    background = dominant_background(proxy)
    if subject_box and slot != "C6":
        return Composition(subject_box, background)
    regions = foreground_regions(proxy, background)
    if not regions or regions[0].area < max(12, proxy.width * proxy.height * 0.003):
        raise ValueError("无法辨认鞋体轮廓，需要更清晰的原片")
    sx, sy = image.width / proxy.width, image.height / proxy.height

    def to_source(box):
        return tuple(coord * (sy if i % 2 else sx) for i, coord in enumerate(box))

    if slot == "C6":
        largest = regions[0].area
        main = next((p for p in regions if p.box[2] >= proxy.width * 0.72
                     and p.box[3] >= proxy.height * 0.46 and p.area >= largest * 0.30), regions[0])
        secondary = next((p for p in regions if p is not main and p.box[0] <= proxy.width * 0.32
                          and p.box[1] <= proxy.height * 0.35 and p.box[3] < main.box[3]
                          and p.area >= main.area * 0.045), None)
        toe = subject_box[3] if subject_box else toe_edge(proxy, main.box) * sy
        return Composition(to_source(main.box), background, toe,
                           to_source(secondary.box) if secondary else None)

    ratio = {"C2": 0.16, "C5": 0.25}.get(slot, 1)
    boxes = [p.box for p in regions if p.area >= regions[0].area * ratio]
    box = (min(p[0] for p in boxes), min(p[1] for p in boxes),
           max(p[2] for p in boxes), max(p[3] for p in boxes))
    return Composition(to_source(box), background)


def resize_photo(image, size):
    method = Image.Resampling.LANCZOS if size[0] < image.width else Image.Resampling.BICUBIC
    return image.resize(size, method)


def regular_photo(image, layout, slot, comp):
    index = int(slot[1]) - 1
    width, height = layout.size
    if comp is None:
        sw, sh, x, y = layout.reference[index]
        background = REFERENCE_BACKGROUND
    else:
        left, top, right, bottom = comp.box
        w, h = right - left, bottom - top
        _, by, bw, bh = layout.boxes[index]
        x, y = width / 2, by + bh / 2
        ax, ay = (left + right) / 2, (top + bottom) / 2
        base = bh / h if slot == "C2" else bw / w
        min_y = layout.logo[1] + layout.logo[2] * 0.17 + 26 if slot == "C1" else 18
        max_y = height - 18 if slot == "C1" else layout.copy[0] - 26
        scale = min(base, 2 * min(x - 18, width - x - 18) / w,
                    2 * min(y - min_y, max_y - y) / h)
        sw, sh = max(1, iround(image.width * scale)), max(1, iround(image.height * scale))
        x, y = iround(x - ax * sw / image.width), iround(y - ay * sh / image.height)
        background = comp.background
    scaled = resize_photo(image, (sw, sh))
    result = Image.new("RGB", layout.size, background)
    result.paste(scaled, (x, y), scaled.getchannel("A") if "A" in scaled.getbands() else None)
    return result, {"scaled": [sw, sh], "offset": [x, y], "background": list(background)}


def cover_size(image, layout, scale=0):
    width, height = layout.size
    scale = max(scale, width / image.width, height / image.height)
    return max(width, iround(image.width * scale)), max(height, iround(image.height * scale))


def explicit_crop(override, slot):
    if not isinstance(override, list) or len(override) != 2 or any(type(value) is not int for value in override):
        raise ValueError(f"{slot} 裁切起点须为两个整像素坐标")
    return tuple(override)


def crop_source(image, layout, slot, scaled_size, origin, warnings):
    width, height = layout.size
    sw, sh = scaled_size
    x, y = origin
    max_x, max_y = sw - width, sh - height
    if not (0 <= x <= max_x and 0 <= y <= max_y):
        raise ValueError(f"{slot} 裁切起点 {(x, y)} 超出原片内可移动范围 {(max_x, max_y)}")
    crop = resize_photo(image, scaled_size).crop((x, y, x + width, y + height))
    if "A" in crop.getbands() and crop.getchannel("A").getextrema() != (255, 255):
        raise ValueError(f"{slot} 裁切区包含透明像素，需使用能覆盖整个画幅的原片或调整裁切")
    return crop.convert("RGB"), {"scaled": [sw, sh], "crop": [x, y], "warnings": warnings}


def heel_photo(image, layout, comp, override=None):
    if comp is None:
        if override is None:
            raise ValueError("无法自动定位 C5，需查看原片并提供裁切起点")
        return crop_source(image, layout, "C5", cover_size(image, layout),
                           explicit_crop(override, "C5"), [])

    left, top, right, bottom = comp.box
    heel_width, heel_height = right - left, bottom - top
    _, target_top, target_right, target_height = layout.boxes[4]
    target_bottom = layout.copy[0] - 26
    min_scale = max(layout.size[0] / image.width, layout.size[1] / image.height)
    scale = min(target_height, target_bottom - target_top) / heel_height

    # Start from the reference composition and protect the heel and footer space
    # while keeping the crop entirely inside the resized source.
    target_y, anchor_y = target_top, top
    fit_width = target_right / heel_width
    if fit_width > scale or min_scale > scale:
        target_y, anchor_y = target_top + target_height / 2, (top + bottom) / 2
        safe_height = 2 * min(target_y, target_bottom - target_y)
        scale = min(max(scale, fit_width), safe_height / heel_height)

    sw, sh = cover_size(image, layout, scale)
    sx, sy = sw / image.width, sh / image.height
    max_x, max_y = sw - layout.size[0], sh - layout.size[1]
    min_y = clamp(ceil(bottom * sy - target_bottom), 0, max_y)
    if override is None:
        x = clamp(max(iround(right * sx - target_right), ceil(left * sx)), 0, max_x)
        y = clamp(iround(anchor_y * sy - target_y), min_y, max_y)
    else:
        x, y = explicit_crop(override, "C5")

    warnings = []
    if left * sx > x + 2:
        warnings.append("受原片范围限制，检查鞋身是否从画布左边裁入")
    if right * sx > x + layout.size[0] or top * sy < y or bottom * sy - y >= layout.copy[0] - 12:
        warnings.append("后跟接近成品边缘或标语，需复核裁切位置")
    return crop_source(image, layout, "C5", (sw, sh), (x, y), warnings)


def cover_photo(image, layout, style, source, comp, override=None):
    width, height = layout.size
    sw, sh = cover_size(image, layout)
    sx, sy = sw / image.width, sh / image.height
    max_x, max_y = sw - width, sh - height
    toe = comp.toe_bottom * sy if comp and comp.toe_bottom else None
    warnings = []
    if override is not None:
        x, y = explicit_crop(override, "C6")
    elif (preset := C6_PRESETS.get(style)) and source.name.lower() == preset[0] and image.width * 3 == image.height * 2:
        x, y = 0, preset[1][layout.preset_index]
    else:
        if comp is None:
            raise ValueError("无法自动定位 C6，需查看原片并提供裁切起点")
        left = comp.box[0] * sx
        toe = toe if toe is not None else comp.box[3] * sy
        min_y = clamp(ceil(toe - layout.copy[0] + 18), 0, max_y)
        x = clamp(iround(left - width * 0.15), 0, max_x)
        y = clamp(iround(toe - layout.toe_y), min_y, max_y)
        if comp.secondary:
            a, b, c, d = comp.secondary
            keep_x = min((c - a) * sx * 0.35, width * 0.10)
            keep_y = min((d - b) * sy * 0.35, height * 0.10)
            x = clamp(x, 0, max(0, floor(c * sx - keep_x)))
            y = clamp(y, min_y, max(min_y, floor(d * sy - keep_y)))
    if toe is not None and toe - y > layout.copy[0] - 12:
        warnings.append("主鞋最低点接近页脚，检查鞋尖与文字之间的距离")
    secondary = comp.secondary if comp else None
    if not secondary or secondary[2] * sx <= x or secondary[3] * sy <= y:
        warnings.append("自动分析未确认左上副鞋，请根据原片核对")
    return crop_source(image, layout, "C6", (sw, sh), (x, y), warnings)


def assess_geometry(slot, layout, source_size, plan, subject_box, footer):
    if subject_box is None:
        plan.setdefault("warnings", []).append("未取得独立鞋体轮廓，需核对鞋体定位和文案间距")
        return
    width, height = layout.size
    sw, sh = plan["scaled"]
    dx, dy = plan["offset"] if "offset" in plan else [-v for v in plan["crop"]]
    left, top, right, bottom = subject_box
    left, right = left * sw / source_size[0] + dx, right * sw / source_size[0] + dx
    top, bottom = top * sh / source_size[1] + dy, bottom * sh / source_size[1] + dy
    checks = {"subject_box": [round(v, 1) for v in (left, top, right, bottom)]}
    plan["checks"] = checks
    warnings = plan.setdefault("warnings", [])
    if slot in ("C1", "C2", "C3", "C4"):
        offset = (left + right - width) / 2
        checks["horizontal_offset_px"] = round(offset, 1)
        if abs(offset) > width * 0.01:
            warnings.append("鞋体中心偏离画布水平中心超过画宽 1%")
    elif slot == "C5":
        visible = max(0, min(width, right) - max(0, left))
        checks["visible_width_ratio"] = round(visible / width, 4)
        checks["heel_within_canvas"] = 0 < right < width and 0 <= top < bottom <= height
        if not checks["heel_within_canvas"]:
            warnings.append("后跟轮廓触及右侧边缘或超出画布，请核对完整性")
        if abs(visible - layout.boxes[4][2]) > width * 0.03:
            warnings.append("后跟鞋体宽度偏离参考占比超过 3 个百分点，请复核裁切")

    if slot in ("C5", "C6"):
        mask, (x, y) = footer
        if glyphs := mask.getbbox():
            glyph_left, glyph_top, glyph_right, glyph_bottom = glyphs
            checks["footer_clearance_px"] = round(y + glyph_top - bottom, 1)
            if (left < x + glyph_right and right > x + glyph_left
                    and top < y + glyph_bottom and bottom > y + glyph_top):
                warnings.append("鞋体外框与文案范围相交，需检查文字是否压到鞋身")
