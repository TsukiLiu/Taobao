#!/usr/bin/env python3
"""Prepare contact sheets, render an Agent-confirmed mapping, and verify JPGs."""
import argparse
from datetime import datetime
from io import BytesIO
import json
from math import ceil
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps, JpegImagePlugin

from geometry import (
    ANGLES, DEFAULT_COPY, LAYOUTS, REFERENCE_SOURCES, assess_geometry, composition, cover_photo,
    heel_photo, iround, regular_photo,
)

ASSETS = Path(__file__).resolve().parents[1] / "assets"
FOOTER_FILES = {"方图": "footer-square.png", "长图": "footer-portrait.png"}
OUTPUT_SLOTS = {"方图": (*ANGLES, "y"), "长图": tuple(ANGLES)}
FILES_PER_STYLE = sum(len(slots) for slots in OUTPUT_SLOTS.values())
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
JPEG_OPTIONS = {"format": "JPEG", "quality": 95, "subsampling": 0, "icc_profile": SRGB.tobytes()}
PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png"}
FONT_NAMES = (
    "DIN Condensed Bold.ttf", "DINCondensed-Bold.ttf", "DINCondensed-Bold.otf",
    "DINCond-Bold.otf", "DIN Condensed Bold.otf",
)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def open_photo(path):
    with Image.open(path) as original:
        embedded = original.info.get("icc_profile")
        image = ImageOps.exif_transpose(original)
        alpha = image.convert("RGBA").getchannel("A") if "A" in image.getbands() or "transparency" in image.info else None
        color = image if image.mode in {"RGB", "CMYK", "LAB", "L"} else image.convert("RGB")
        if embedded:
            color = ImageCms.profileToProfile(color, ImageCms.ImageCmsProfile(BytesIO(embedded)), SRGB,
                                              renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
                                              outputMode="RGB")
        else:
            color = color.convert("RGB")
        if alpha is not None and alpha.getextrema() != (255, 255):
            color.putalpha(alpha)
        return color


def contact_sheets(items, directory, prefix, columns=3, load_image=open_photo, *, tile_size=(335, 333)):
    paths = []
    page_size = columns * 3
    for page, offset in enumerate(range(0, len(items), page_size), 1):
        cells = items[offset:offset + page_size]
        tile_w, tile_h = tile_size
        rows = (len(cells) + columns - 1) // columns
        board = Image.new("RGB", (columns * tile_w, rows * tile_h), "#f0f0ec")
        draw = ImageDraw.Draw(board)
        label_font = ImageFont.load_default(size=18)
        for index, (label, path) in enumerate(cells):
            x, y = index % columns * tile_w, index // columns * tile_h
            if path is not None:
                try:
                    photo = load_image(path)
                    photo.thumbnail((tile_w - 18, tile_h - 42), Image.Resampling.LANCZOS)
                    location = (x + (tile_w - photo.width) // 2, y + (tile_h - 38 - photo.height) // 2)
                    board.paste(photo, location, photo.getchannel("A") if photo.mode == "RGBA" else None)
                except (OSError, ValueError, ImageCms.PyCMSError):
                    draw.text((x + 16, y + 26), "Image could not be opened", fill="#323232", font=label_font)
            draw.text((x + tile_w // 2, y + tile_h - 23), label, anchor="mm", fill="#222222", font=label_font)
        target = directory / f"{prefix}-{page:02}.jpg"
        board.save(target, format="JPEG", quality=90)
        paths.append(str(target))
    return paths


def is_original(path, logo):
    return (path.is_file() and path.suffix.lower() in PHOTO_EXTENSIONS and not path.name.startswith(".")
            and path.name.casefold() != "logo.png" and path.resolve() != logo)


def inspect(args):
    parent = args.input.resolve(strict=True)
    if not parent.is_dir():
        raise ValueError("原片路径须为文件夹")
    scratch = args.work.resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    logo = args.logo.resolve() if args.logo else None

    def originals(folder):
        return sorted((file for file in folder.iterdir() if is_original(file, logo)),
                      key=lambda path: path.name.casefold())

    photos = originals(parent)
    if photos:
        groups = [(parent, photos)]
    else:
        folders = sorted(p for p in parent.iterdir() if p.is_dir() and not p.name.startswith((".", "鞋款套图_")))
        groups = [(folder, photos) for folder in folders if (photos := originals(folder))]
    if not groups:
        raise ValueError("没有找到 JPG 或 PNG 原片")
    styles = []
    for number, (folder, files) in enumerate(groups, 1):
        candidates = [{"id": index, "path": str(path)} for index, path in enumerate(files, 1)]
        sheets = contact_sheets([(f"#{i:02}", path) for i, path in enumerate(files, 1)], scratch, f"input-{number:03}")
        styles.append({"source": folder.name, "suggested_name": folder.name.strip(),
                       "photos": candidates, "sheets": sheets})
    inventory = scratch / "inventory.json"
    write_json(inventory, {"root": str(parent), "styles": styles})
    print(inventory)


def find_font(explicit):
    candidates = [explicit] if explicit else [
        Path("/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"),
        *(root / name for root in (Path.home() / "Library/Fonts", Path("/Library/Fonts"),
                                    Path.home() / ".local/share/fonts", Path("C:/Windows/Fonts"))
          for name in FONT_NAMES),
    ]
    for path in candidates:
        if not path or not path.is_file():
            continue
        font = ImageFont.truetype(str(path), 32)
        family, weight = (part.casefold() for part in font.getname())
        if ("din" in family and ("cond" in family or "cond" in weight) and "bold" in weight):
            return path
    raise ValueError("缺少可用的 DIN Condensed Bold 字体，请提供本机字体文件路径")


def open_logo(path):
    if not path:
        raise ValueError("缺少透明 Logo PNG")
    with Image.open(path) as file:
        if file.format != "PNG":
            raise ValueError("Logo 需要 PNG 文件")
    logo = open_photo(path)
    if logo.mode != "RGBA":
        raise ValueError("Logo PNG 需要透明通道")
    box = logo.getchannel("A").getbbox()
    if box is None:
        raise ValueError("Logo PNG 没有可见像素")
    return logo.crop(box)


def draw_logo(canvas, layout, logo):
    left, top, width = layout.logo
    height = max(1, iround(logo.height * width / logo.width))
    scaled = logo.resize((width, height), Image.Resampling.LANCZOS)
    canvas.paste(scaled, (left, top), scaled.getchannel("A"))


def text_mask(layout, font_path, message):
    top, size, gap, tracking = layout.copy
    supersampling = 4
    font = ImageFont.truetype(str(font_path), size * supersampling)
    missing = bytes(font.getmask("\U0010ffff"))
    absent = sorted({c for c in message if not c.isspace() and bytes(font.getmask(c)) == missing})
    if absent:
        raise ValueError("DIN Condensed Bold 无法显示文案中的字符 " + "".join(absent))
    standard = message == DEFAULT_COPY
    groups = ["CLASSIC SILHOUETTE EVERGREEN SHOE STYLE", "from", "3UNBIND"] if standard else [message]
    masks = []
    for index, group in enumerate(groups):
        space = tracking * supersampling if standard and not index else 0
        pad = size * supersampling
        advance = font.getlength(group) + max(0, len(group) - 1) * space
        if advance > layout.size[0] * supersampling + pad:
            raise ValueError(f"指定文案以 {size} px 无法完整放入一行")
        mask = Image.new("L", (ceil(advance) + pad * 2, pad * 3), 0)
        draw = ImageDraw.Draw(mask)
        if space:
            for char_index, char in enumerate(group):
                position = font.getlength(group[:char_index + 1]) - font.getlength(char)
                draw.text((pad + position + char_index * space, pad * 2), char,
                          font=font, fill=255, anchor="ls")
        else:
            draw.text((pad, pad * 2), group, font=font, fill=255, anchor="ls")
        box = mask.getbbox()
        if not box:
            raise ValueError("文案没有可见字形")
        masks.append((mask.crop(box), box[1]))
    row_top = min(y for _, y in masks)
    row_end = max(y + image.height for image, y in masks)
    line_width = sum(image.width for image, _ in masks) + (len(masks) - 1) * gap * supersampling
    if line_width > layout.size[0] * supersampling:
        raise ValueError(f"指定文案以 {size} px 无法完整放入一行")
    line = Image.new("L", (line_width, row_end - row_top), 0)
    x = 0
    for image, y in masks:
        line.paste(image, (x, y - row_top))
        x += image.width + gap * supersampling
    small = line.resize((max(1, iround(line.width / supersampling)),
                         max(1, iround(line.height / supersampling))), Image.Resampling.LANCZOS)
    if top + small.height > layout.size[1]:
        raise ValueError("文案超过画布高度")
    return small, ((layout.size[0] - small.width) // 2, top)


def verify_photo(path, layout):
    with Image.open(path) as image:
        image.load()
        if image.format != "JPEG" or image.mode != "RGB" or image.size != layout.size:
            raise ValueError("成品格式、尺寸或 RGB 模式错误")
        embedded = image.info.get("icc_profile")
        if not embedded or "srgb" not in ImageCms.getProfileDescription(
                ImageCms.ImageCmsProfile(BytesIO(embedded))).lower():
            raise ValueError("成品缺少 sRGB 色彩配置")
        if JpegImagePlugin.get_sampling(image) != 0:
            raise ValueError("成品 JPEG 色度采样不是 4:4:4")


def validate_name(name):
    if not name or name in {".", ".."} or any(char in name for char in "/\\\x00"):
        raise ValueError(f"无效款色名 {name!r}")
    return name


def build_jobs(inventory, mapping):
    records = {style["source"]: style for style in inventory["styles"]}
    used, jobs = set(), []
    for requested in mapping["styles"]:
        source_key = requested["source"]
        record = records[source_key]
        style = validate_name(requested.get("name", record["suggested_name"]).strip())
        if style.casefold() in used:
            raise ValueError(f"款色名重复 {style}")
        used.add(style.casefold())
        candidates = {item["id"]: Path(item["path"]) for item in record["photos"]}
        slots = requested.get("slots", {})
        if set(slots) - ANGLES.keys():
            raise ValueError(f"{style} 有无效图位编号")
        ids = [value for value in slots.values() if value is not None]
        if any(type(number) is not int or number not in candidates for number in ids):
            raise ValueError(f"{style} 有不在原片清单中的编号")
        if len(ids) != len(set(ids)):
            raise ValueError(f"{style} 同一张原片被分配到多个图位")
        files = {slot: candidates[number] for slot, number in slots.items() if number is not None}
        crops = {slot: requested.get(slot.lower() + "_crop", {}) for slot in ("C5", "C6")}
        if any(not isinstance(crop, dict) for crop in crops.values()):
            raise ValueError(f"{style} 的裁切参数须按方图、长图填写")
        bboxes = requested.get("bboxes", {})
        if not isinstance(bboxes, dict):
            raise ValueError(f"{style} 的 bboxes 须按图位填写")
        for slot, box in bboxes.items():
            if slot not in files:
                raise ValueError(f"{style} 的 {slot} 包围盒缺少对应原片")
            if not isinstance(box, list) or len(box) != 4 or any(type(value) is not int for value in box):
                raise ValueError(f"{style} 的 {slot} 包围盒须为四个整像素坐标")
        note = requested.get("c6_note", "")
        if not isinstance(note, str) or (note.strip() and "C6" not in files):
            raise ValueError(f"{style} 的 c6_note 须说明已分配的 C6 原片")
        jobs.append((style, files, crops, bboxes, note.strip()))
    if not jobs:
        raise ValueError("图位表没有款色")
    return jobs


def side_review(args):
    jobs = build_jobs(read_json(args.inventory), read_json(args.mapping))
    destination = args.work.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    records, cells = [], []
    slots = ("C1", "C3")

    def load_side(path):
        image = open_photo(path)
        try:
            left, top, right, bottom = composition(image, "C3").box
        except ValueError:
            return image
        pad_x, pad_y = ceil((right - left) * 0.08), ceil((bottom - top) * 0.2)
        return image.crop((max(0, int(left) - pad_x), max(0, int(top) - pad_y),
                           min(image.width, ceil(right) + pad_x), min(image.height, ceil(bottom) + pad_y)))

    for index, (style, files, *_options) in enumerate(jobs, 1):
        record = {"number": index, "style": style, "sources": {slot: str(files[slot]) for slot in slots if slot in files}}
        records.append(record)
        if all(slot in files for slot in slots):
            cells.extend((f"#{index:02}  {slot}  {files[slot].name}", files[slot]) for slot in slots)

    sheets = contact_sheets(cells, destination, "side-review", columns=2, load_image=load_side)
    result = destination / "side-review.json"
    write_json(result, {"sheets": sheets, "styles": records})
    print(result)


def angle_review(args):
    jobs = build_jobs(read_json(args.inventory), read_json(args.mapping))
    scratch = args.work.resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    records = []
    for index, (style, files, *_options) in enumerate(jobs, 1):
        slots = ("C1", "C3", "C5", "C6")
        paths = {slot: files[slot] for slot in slots if slot in files}
        pairs = [(f"{slot}  {paths[slot].name}" if slot in paths else slot, paths.get(slot)) for slot in slots]
        sheets = contact_sheets(pairs, scratch, f"angles-{index:03}", columns=2, tile_size=(520, 520))
        records.append({"name": style, "sources": {slot: str(path) for slot, path in paths.items()},
                        "sheets": sheets})
    path = scratch / "angle-review.json"
    write_json(path, records)
    print(path)


def foreground_bounds(paths):
    swift = shutil.which("swift") if sys.platform == "darwin" else None
    if not swift or not paths:
        return {}
    try:
        process = subprocess.run(
            [swift, "-O", str(Path(__file__).with_name("subject_bounds.swift"))],
            input=json.dumps(sorted(map(str, paths))), text=True, capture_output=True, check=True,
        )
        return json.loads(process.stdout)
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError):
        return {}


def reference_match(source, image, slot):
    expected = REFERENCE_SOURCES.get(slot)
    return expected is not None and (source.name.lower(), image.size, source.stat().st_size) == expected


def new_run(parent):
    parent.mkdir(parents=True, exist_ok=True)
    stem = datetime.now().strftime("鞋款套图_%Y%m%d_%H%M%S")
    folder = parent / stem
    for suffix in range(2, 1000):
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            folder = parent / f"{stem}_{suffix}"
    raise ValueError("无法创建独立输出目录")


def render(args):
    jobs = build_jobs(read_json(args.inventory), read_json(args.mapping))
    run = new_run(args.output.resolve())
    message = args.copy or DEFAULT_COPY
    message = " ".join(message.split()) if message.strip() != DEFAULT_COPY else DEFAULT_COPY
    if not message:
        message = DEFAULT_COPY
    logo, logo_error = None, ""
    try:
        logo = open_logo(args.logo)
    except (OSError, ValueError, ImageCms.PyCMSError) as error:
        logo_error = str(error)
    font, font_error = None, ""
    if message != DEFAULT_COPY:
        try:
            font = find_font(args.font)
        except (OSError, ValueError) as error:
            font_error = str(error)
    footers = {}
    for layout in LAYOUTS:
        try:
            if message == DEFAULT_COPY:
                with Image.open(ASSETS / FOOTER_FILES[layout.directory]) as asset:
                    mask = asset.getchannel("A")
                footers[layout.directory] = (mask, ((layout.size[0] - mask.width) // 2, layout.copy[0]))
            elif font:
                footers[layout.directory] = text_mask(layout, font, message)
            else:
                footers[layout.directory] = font_error
        except (OSError, ValueError) as error:
            footers[layout.directory] = str(error)
    report = {"output": str(run), "styles": []}
    sources = {source for _, files, _, bboxes, _ in jobs
               for slot, source in files.items() if slot not in bboxes}
    if sources:
        print(f"检测 {len(sources)} 张原片的鞋体轮廓", flush=True)
    masks = foreground_bounds(sources)

    for style, files, overrides, bboxes, c6_note in jobs:
        record = {"name": style, "files": [], "issues": []}
        if c6_note:
            record["notes"] = {"C6": c6_note}
        report["styles"].append(record)
        for slot, label in ANGLES.items():
            if slot not in files:
                record["issues"].append({
                    "slot": slot, "reason": f"未确认{label}原片",
                    "missing_outputs": [f"{layout.directory}/{slot}.jpg" for layout in LAYOUTS]
                    + (["方图/y.jpg"] if slot == "C1" else []),
                })
                continue
            source = files[slot]
            try:
                photo = open_photo(source)
                mask = masks.get(str(source))
                box = bboxes.get(slot)
                method = "manual" if box is not None else "estimated"
                if box is None and mask and tuple(mask["size"]) == photo.size:
                    box, method = mask["box"], "vision"
                if box is not None:
                    left, top, right, bottom = box
                    if not (0 <= left < right <= photo.width and 0 <= top < bottom <= photo.height):
                        raise ValueError(f"{slot} 包围盒超出原片范围")
                exact = box is None and reference_match(source, photo, slot)
                try:
                    comp = None if exact else composition(photo, slot, box)
                except ValueError:
                    if slot not in {"C5", "C6"}:
                        raise
                    comp = None
            except (OSError, ValueError, ImageCms.PyCMSError) as error:
                record["issues"].append({"slot": slot, "source": str(source), "reason": str(error)})
                continue
            for layout in LAYOUTS:
                path = run / style / layout.directory / f"{slot}.jpg"
                y_canvas = None
                try:
                    footer = footers.get(layout.directory, font_error)
                    if slot == "C1" and logo is None:
                        raise ValueError(logo_error)
                    if slot != "C1" and isinstance(footer, str):
                        raise ValueError(footer)
                    if slot == "C5":
                        canvas, plan = heel_photo(photo, layout, comp, overrides[slot].get(layout.directory))
                    elif slot == "C6":
                        canvas, plan = cover_photo(photo, layout, style, source, comp, overrides[slot].get(layout.directory))
                    else:
                        canvas, plan = regular_photo(photo, layout, slot, comp)
                    plan["subject_method"] = "reference" if exact else method
                    assess_geometry(slot, layout, photo.size, plan, box, footer)
                    if slot == "C1":
                        if layout.directory == "方图":
                            y_canvas = canvas.copy()
                        draw_logo(canvas, layout, logo)
                    else:
                        mask, (left, top) = footer
                        canvas.paste("black", (left, top, left + mask.width, top + mask.height), mask)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    canvas.save(path, **JPEG_OPTIONS)
                    verify_photo(path, layout)
                    record["files"].append({"slot": slot, "ratio": layout.directory, "source": str(source),
                                            "path": str(path), "plan": plan})
                except (OSError, ValueError, ImageCms.PyCMSError) as error:
                    path.unlink(missing_ok=True)
                    record["issues"].append({"slot": slot, "ratio": layout.directory,
                                             "source": str(source), "reason": str(error)})
                    continue
                if y_canvas is not None:
                    y_path = path.with_name("y.jpg")
                    try:
                        y_canvas.save(y_path, **JPEG_OPTIONS)
                        verify_photo(y_path, layout)
                        record["files"].append({"slot": "y", "ratio": layout.directory,
                                                "source": str(source), "path": str(y_path),
                                                "plan": plan, "derived_from": "C1"})
                    except (OSError, ValueError, ImageCms.PyCMSError) as error:
                        y_path.unlink(missing_ok=True)
                        record["issues"].append({"slot": "y", "ratio": layout.directory,
                                                 "source": str(source), "reason": str(error)})
        record["file_check_passed"] = len(record["files"]) == FILES_PER_STYLE and not record["issues"]
        print(f"{style}: {len(record['files'])}/{FILES_PER_STYLE} 张通过文件检查", flush=True)
    write_json(run / "处理记录.json", report)
    print(run)


def review(args):
    batch = args.batch.resolve(strict=True)
    scratch = args.work.resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    report = read_json(batch / "处理记录.json")
    all_sheets = []
    for number, record in enumerate(report["styles"], 1):
        for index, layout in enumerate(LAYOUTS, 1):
            items = [(slot, batch / record["name"] / layout.directory / f"{slot}.jpg")
                     for slot in OUTPUT_SLOTS[layout.directory]]
            items = [(slot, path) for slot, path in items if path.is_file()]
            if items:
                all_sheets.append({"name": record["name"], "ratio": layout.directory,
                                   "sheets": contact_sheets(items, scratch, f"output-{number:03}-{index}")})
    target = scratch / "review.json"
    write_json(target, all_sheets)
    print(target)


def pack(args):
    run = args.batch.resolve(strict=True)
    report = read_json(run / "处理记录.json")
    layouts = {layout.directory: layout for layout in LAYOUTS}
    files = []
    for style in report["styles"]:
        name = validate_name(style["name"])
        for item in style["files"]:
            layout = layouts[item["ratio"]]
            slot = item["slot"]
            if slot not in OUTPUT_SLOTS[layout.directory]:
                raise ValueError("处理记录有无效的图位编号")
            file = run / name / layout.directory / f"{slot}.jpg"
            verify_photo(file, layout)
            files.append(file)
    if not files:
        raise ValueError("该批次没有可打包的成品")
    archive = run.with_name(run.name + ".zip")
    expected = sorted(file.relative_to(run).as_posix() for file in files)
    with zipfile.ZipFile(archive, "x") as package:
        for file in files:
            package.write(file, file.relative_to(run).as_posix())
    with zipfile.ZipFile(archive) as package:
        if sorted(package.namelist()) != expected or package.testzip() is not None:
            raise ValueError("ZIP 图片清单或完整性校验失败")
    print(archive)


def parser():
    command = argparse.ArgumentParser(description=__doc__)
    modes = command.add_subparsers(required=True)
    indexing = modes.add_parser("inspect", help="扫描原片并生成给 Agent 查看用的联系表")
    indexing.add_argument("input", type=Path)
    indexing.add_argument("--work", type=Path, required=True)
    indexing.add_argument("--logo", type=Path)
    indexing.set_defaults(handler=inspect)
    sides = modes.add_parser("side-review", help="生成每款 C1 单鞋与 C3 双鞋原片的放大对照")
    for flag in ("inventory", "mapping", "work"):
        sides.add_argument("--" + flag, type=Path, required=True)
    sides.set_defaults(handler=side_review)
    angles = modes.add_parser("angle-review", help="生成 C1/C3 与 C5/C6 的放大对照")
    for flag in ("inventory", "mapping", "work"):
        angles.add_argument("--" + flag, type=Path, required=True)
    angles.set_defaults(handler=angle_review)
    rendering = modes.add_parser("render", help="按 Agent 已核对的图位表导出")
    for flag in ("inventory", "mapping", "output"):
        rendering.add_argument("--" + flag, type=Path, required=True)
    rendering.add_argument("--logo", type=Path, default=ASSETS / "logo.png")
    rendering.add_argument("--font", type=Path)
    rendering.add_argument("--copy")
    rendering.set_defaults(handler=render)
    reviewing = modes.add_parser("review", help="读取真实成品，生成验收联系表")
    reviewing.add_argument("batch", type=Path)
    reviewing.add_argument("--work", type=Path, required=True)
    reviewing.set_defaults(handler=review)
    packaging = modes.add_parser("pack", help="将已验收 JPG 按款色目录打包")
    packaging.add_argument("batch", type=Path)
    packaging.set_defaults(handler=pack)
    return command


def main():
    args = parser().parse_args()
    try:
        args.handler(args)
    except (KeyError, TypeError, ValueError, OSError, ImageCms.PyCMSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
