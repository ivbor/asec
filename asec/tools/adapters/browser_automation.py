"""Deterministic browser-automation validation adapter.

The supervised tool lifecycle owns approval and execution. This adapter consumes
browser observation records and scores whether a GUI route is ready enough for
pixel-oriented validation. A live browser runner can later produce the same
observation shape.
"""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any

from asec.runtime.config import Config
from asec.tools.dependency_graph import resolve_tool_dependencies
from asec.tools.results import ToolExecutionResult


REQUIRED_ARTIFACTS = ("browser_screenshot", "diff_image", "heatmap_image", "overlay_image", "metrics_json")


def execute(config: Config, args: dict[str, Any]) -> ToolExecutionResult:
    route = str(args["route"])
    viewports = [int(viewport) for viewport in args["viewports"]]
    inferred_dependencies = {"local_server", "browser_automation_runtime"} if args.get("observations") else set()
    dependency_resolution = resolve_tool_dependencies(
        "browser_automation",
        args.get("dependencies", []),
        inferred_available=inferred_dependencies,
    )
    observations = _observations_by_viewport(args.get("observations", []))
    image_artifacts = _image_artifacts_by_viewport(args.get("images", []))
    image_refs = _image_refs_by_viewport(args.get("images", []))
    render_results = _render_html_screenshots(config, image_refs)
    viewport_results = [
        _score_viewport(config, viewport, observations.get(viewport), image_artifacts, image_refs, render_results)
        for viewport in viewports
    ]
    measured_results = [result for result in viewport_results if result["status"] != "missing_observation"]
    overall_score = _overall_score(measured_results)
    blocked_dependencies = dependency_resolution["blocked_dependencies"]
    status = "blocked_dependencies" if blocked_dependencies else _overall_status(viewport_results, measured_results)
    payload = {
        "route": route,
        "viewports": viewports,
        "dependency_graph": dependency_resolution["graph"],
        "dependencies": dependency_resolution["dependencies"],
        "blocked_dependencies": blocked_dependencies,
        "required_artifacts": list(REQUIRED_ARTIFACTS),
        "images": args.get("images", []),
        "render_results": render_results,
        "status": status,
        "quality_score": overall_score,
        "viewport_results": viewport_results,
    }
    summary = f"browser automation validation {status}: quality_score={overall_score}"
    return ToolExecutionResult(0 if status == "passed" else 1, json.dumps(payload, sort_keys=True), "", summary, None, 0)


def _observations_by_viewport(raw: Any) -> dict[int, dict[str, Any]]:
    if not isinstance(raw, list):
        return {}
    observations: dict[int, dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        viewport = item.get("viewport")
        if isinstance(viewport, int) and not isinstance(viewport, bool):
            observations[viewport] = item
    return observations


def _image_artifacts_by_viewport(raw: Any) -> dict[int | None, set[str]]:
    if not isinstance(raw, list):
        return {}
    artifacts: dict[int | None, set[str]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if not isinstance(kind, str) or not kind.strip():
            continue
        viewport = item.get("viewport")
        key: int | None = viewport if isinstance(viewport, int) and not isinstance(viewport, bool) else None
        artifacts.setdefault(key, set()).add(kind)
    return artifacts


def _image_refs_by_viewport(raw: Any) -> dict[int | None, dict[str, str]]:
    if not isinstance(raw, list):
        return {}
    refs: dict[int | None, dict[str, str]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        path = item.get("path")
        if not isinstance(kind, str) or not isinstance(path, str) or not path.strip():
            continue
        viewport = item.get("viewport")
        key: int | None = viewport if isinstance(viewport, int) and not isinstance(viewport, bool) else None
        refs.setdefault(key, {})[kind] = path
    return refs


def _score_viewport(
    config: Config,
    viewport: int,
    observation: dict[str, Any] | None,
    image_artifacts: dict[int | None, set[str]],
    image_refs: dict[int | None, dict[str, str]],
    render_results: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    supplied_image_artifacts = image_artifacts.get(viewport, set()) | image_artifacts.get(None, set())
    supplied_image_refs = {**image_refs.get(None, {}), **image_refs.get(viewport, {})}
    computed_diff = _computed_image_diff(config, supplied_image_refs, render_results.get(str(viewport)))
    if observation is None:
        if computed_diff["status"] == "computed":
            observation = {
                "viewport": viewport,
                "nonblank": True,
                "mean_delta": computed_diff["mean_delta"],
                "overlap_count": 0,
                "top_diffs": [],
                "artifacts": list(supplied_image_artifacts),
            }
        else:
            return {
                "viewport": viewport,
                "status": "missing_observation",
                "quality_score": 0,
                "nonblank": False,
                "mean_delta": None,
                "computed_diff": computed_diff,
                "heatmap_score": None,
                "overlap_count": None,
                "top_diffs": [],
                "missing_artifacts": [
                    artifact for artifact in REQUIRED_ARTIFACTS if artifact not in supplied_image_artifacts
                ],
            }
    artifacts = observation.get("artifacts")
    artifact_set = {str(item) for item in artifacts} if isinstance(artifacts, list) else set()
    artifact_set |= supplied_image_artifacts
    missing_artifacts = [artifact for artifact in REQUIRED_ARTIFACTS if artifact not in artifact_set]
    nonblank = observation.get("nonblank") is True
    mean_delta = computed_diff["mean_delta"] if computed_diff["status"] == "computed" else observation.get("mean_delta")
    if not isinstance(mean_delta, (int, float)) or isinstance(mean_delta, bool) or mean_delta < 0:
        mean_delta = 100.0
    overlap_count = observation.get("overlap_count")
    if not isinstance(overlap_count, int) or isinstance(overlap_count, bool) or overlap_count < 0:
        overlap_count = 999
    top_diffs = _top_diffs(observation.get("top_diffs"))
    heatmap_score = _heatmap_score(top_diffs)
    score = 100
    if not nonblank:
        score -= 50
    score -= min(50, round(float(mean_delta) * 2.5))
    score -= min(40, int(heatmap_score / 2))
    score -= min(30, overlap_count * 10)
    score -= len(missing_artifacts) * 5
    score = max(0, score)
    status = "passed" if score >= 80 and nonblank and overlap_count == 0 and not missing_artifacts else "failed"
    return {
        "viewport": viewport,
        "status": status,
        "quality_score": score,
        "nonblank": nonblank,
        "mean_delta": float(mean_delta),
        "computed_diff": computed_diff,
        "heatmap_score": heatmap_score,
        "overlap_count": overlap_count,
        "top_diffs": top_diffs,
        "missing_artifacts": missing_artifacts,
    }


def _render_html_screenshots(
    config: Config,
    image_refs: dict[int | None, dict[str, str]],
) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for viewport, refs in image_refs.items():
        if viewport is None or "html_document" not in refs or "browser_screenshot" not in refs:
            continue
        viewport_key = str(viewport)
        reference = refs.get("reference_image")
        if not reference:
            results[viewport_key] = {"status": "skipped", "reason": "reference_image is required"}
            continue
        try:
            reference_image = _read_png_rgba(_resolve_image_path(config, reference))
            output_path = _resolve_image_path(config, refs["browser_screenshot"])
            output_path.parent.mkdir(parents=True, exist_ok=True)
            _render_html_to_png(
                _resolve_image_path(config, refs["html_document"]),
                output_path,
                width=reference_image["width"],
                height=reference_image["height"],
            )
        except ValueError as exc:
            results[viewport_key] = {"status": "failed", "error": str(exc)}
            continue
        results[viewport_key] = {
            "status": "rendered",
            "html_document": refs["html_document"],
            "browser_screenshot": refs["browser_screenshot"],
            "width": reference_image["width"],
            "height": reference_image["height"],
            "renderer": "firefox",
        }
    return results


def _render_html_to_png(html_path: Path, output_path: Path, *, width: int, height: int) -> None:
    if not html_path.is_file():
        raise ValueError(f"html document not found: {html_path}")
    firefox = shutil.which("firefox")
    if firefox is None:
        raise ValueError("firefox is required to render html_document screenshots")
    failures: list[str] = []
    for attempt in range(3):
        with tempfile.TemporaryDirectory(prefix="asec-firefox-profile-") as profile:
            command = [
                firefox,
                "--headless",
                "--profile",
                profile,
                "--screenshot",
                str(output_path),
                "--window-size",
                f"{width},{height}",
                html_path.resolve().as_uri(),
            ]
            completed = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
        if completed.returncode == 0 and output_path.is_file():
            return
        detail = (completed.stderr or completed.stdout).strip()
        failures.append(detail or f"returncode={completed.returncode}")
        if attempt < 2:
            time.sleep(0.5)
    raise ValueError(f"firefox screenshot failed: {' | '.join(failures)}")


def _computed_image_diff(
    config: Config,
    refs: dict[str, str],
    render_result: dict[str, Any] | None,
) -> dict[str, Any]:
    reference = refs.get("reference_image")
    screenshot = refs.get("browser_screenshot")
    if not reference or not screenshot:
        return {
            "mean_delta": None,
            "status": "missing_images",
            "reference_image": reference,
            "browser_screenshot": screenshot,
            "render_result": render_result,
        }
    reference_path = _resolve_image_path(config, reference)
    screenshot_path = _resolve_image_path(config, screenshot)
    try:
        reference_image = _read_png_rgba(reference_path)
        screenshot_image = _read_png_rgba(screenshot_path)
        mean_delta = _mean_pixel_delta(reference_image, screenshot_image)
        top_diffs = _computed_top_diffs(reference_image, screenshot_image)
        artifacts = _write_comparison_artifacts(config, refs, reference_image, screenshot_image, mean_delta, top_diffs)
    except ValueError as exc:
        return {
            "mean_delta": None,
            "status": "failed",
            "error": str(exc),
            "reference_image": reference,
            "browser_screenshot": screenshot,
            "render_result": render_result,
        }
    return {
        "mean_delta": mean_delta,
        "status": "computed",
        "reference_image": reference,
        "browser_screenshot": screenshot,
        "render_result": render_result,
        "width": reference_image["width"],
        "height": reference_image["height"],
        "top_diffs": top_diffs,
        "artifacts": artifacts,
    }


def _resolve_image_path(config: Config, path: str) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else config.root / candidate


def _mean_pixel_delta(first: dict[str, Any], second: dict[str, Any]) -> float:
    if first["width"] != second["width"] or first["height"] != second["height"]:
        raise ValueError(
            "image dimensions differ: "
            f"{first['width']}x{first['height']} vs {second['width']}x{second['height']}"
        )
    first_pixels = first["pixels"]
    second_pixels = second["pixels"]
    total = 0
    for left, right in zip(first_pixels, second_pixels, strict=True):
        total += abs(left - right)
    return round(total / len(first_pixels), 4)


def _write_comparison_artifacts(
    config: Config,
    refs: dict[str, str],
    reference_image: dict[str, Any],
    screenshot_image: dict[str, Any],
    mean_delta: float,
    top_diffs: list[dict[str, Any]],
) -> dict[str, str]:
    if reference_image["width"] != screenshot_image["width"] or reference_image["height"] != screenshot_image["height"]:
        raise ValueError(
            "image dimensions differ: "
            f"{reference_image['width']}x{reference_image['height']} vs "
            f"{screenshot_image['width']}x{screenshot_image['height']}"
        )
    writers = {
        "diff_image": lambda path: _write_png_rgba(
            path,
            reference_image["width"],
            reference_image["height"],
            _diff_pixels(reference_image["pixels"], screenshot_image["pixels"]),
        ),
        "heatmap_image": lambda path: _write_png_rgba(
            path,
            reference_image["width"],
            reference_image["height"],
            _heatmap_pixels(reference_image["pixels"], screenshot_image["pixels"]),
        ),
        "overlay_image": lambda path: _write_png_rgba(
            path,
            reference_image["width"],
            reference_image["height"],
            _overlay_pixels(reference_image["pixels"], screenshot_image["pixels"]),
        ),
        "metrics_json": lambda path: _write_metrics_json(
            path,
            {
                "status": "computed",
                "mean_delta": mean_delta,
                "width": reference_image["width"],
                "height": reference_image["height"],
                "reference_image": refs.get("reference_image"),
                "browser_screenshot": refs.get("browser_screenshot"),
                "top_diffs": top_diffs,
            },
        ),
    }
    written: dict[str, str] = {}
    for kind, writer in writers.items():
        path_ref = refs.get(kind)
        if not path_ref:
            continue
        path = _resolve_image_path(config, path_ref)
        path.parent.mkdir(parents=True, exist_ok=True)
        writer(path)
        written[kind] = path_ref
    return written


def _computed_top_diffs(
    reference_image: dict[str, Any],
    screenshot_image: dict[str, Any],
    *,
    columns: int = 12,
    rows: int = 8,
    limit: int = 8,
) -> list[dict[str, Any]]:
    width = int(reference_image["width"])
    height = int(reference_image["height"])
    columns = max(1, min(columns, width))
    rows = max(1, min(rows, height))
    reference_pixels = reference_image["pixels"]
    screenshot_pixels = screenshot_image["pixels"]
    regions: list[dict[str, Any]] = []
    for row in range(rows):
        top = round(row * height / rows)
        bottom = round((row + 1) * height / rows)
        for column in range(columns):
            left = round(column * width / columns)
            right = round((column + 1) * width / columns)
            total = 0
            count = 0
            for y in range(top, bottom):
                pixel_offset = (y * width + left) * 4
                for _x in range(left, right):
                    total += abs(reference_pixels[pixel_offset] - screenshot_pixels[pixel_offset])
                    total += abs(reference_pixels[pixel_offset + 1] - screenshot_pixels[pixel_offset + 1])
                    total += abs(reference_pixels[pixel_offset + 2] - screenshot_pixels[pixel_offset + 2])
                    total += abs(reference_pixels[pixel_offset + 3] - screenshot_pixels[pixel_offset + 3])
                    count += 4
                    pixel_offset += 4
            if count == 0:
                continue
            mean_delta = round(total / count, 4)
            if mean_delta <= 0:
                continue
            area = max(1, (right - left) * (bottom - top))
            severity = round(min(100.0, mean_delta / 191.25 * 100), 2)
            regions.append(
                {
                    "label": f"tile_r{row + 1}_c{column + 1}",
                    "box": {"x": left, "y": top, "width": right - left, "height": bottom - top},
                    "mean_delta": mean_delta,
                    "max_delta": None,
                    "area_ratio": round(area / (width * height), 6),
                    "severity": severity,
                }
            )
    return sorted(regions, key=lambda region: region["mean_delta"], reverse=True)[:limit]


def _diff_pixels(reference_pixels: bytes, screenshot_pixels: bytes) -> bytes:
    output = bytearray()
    for index in range(0, len(reference_pixels), 4):
        red = abs(reference_pixels[index] - screenshot_pixels[index])
        green = abs(reference_pixels[index + 1] - screenshot_pixels[index + 1])
        blue = abs(reference_pixels[index + 2] - screenshot_pixels[index + 2])
        alpha = max(reference_pixels[index + 3], screenshot_pixels[index + 3])
        output.extend([red, green, blue, alpha])
    return bytes(output)


def _heatmap_pixels(reference_pixels: bytes, screenshot_pixels: bytes) -> bytes:
    output = bytearray()
    for index in range(0, len(reference_pixels), 4):
        delta = round(
            (
                abs(reference_pixels[index] - screenshot_pixels[index])
                + abs(reference_pixels[index + 1] - screenshot_pixels[index + 1])
                + abs(reference_pixels[index + 2] - screenshot_pixels[index + 2])
                + abs(reference_pixels[index + 3] - screenshot_pixels[index + 3])
            )
            / 4
        )
        output.extend([255, max(0, 255 - delta), max(0, 255 - delta), 255])
    return bytes(output)


def _overlay_pixels(reference_pixels: bytes, screenshot_pixels: bytes) -> bytes:
    output = bytearray()
    for left, right in zip(reference_pixels, screenshot_pixels, strict=True):
        output.append(round((left + right) / 2))
    return bytes(output)


def _write_metrics_json(path: Path, metrics: dict[str, Any]) -> None:
    path.write_text(json.dumps(metrics, sort_keys=True), encoding="utf-8")


def _write_png_rgba(path: Path, width: int, height: int, pixels: bytes) -> None:
    expected = width * height * 4
    if len(pixels) != expected:
        raise ValueError(f"invalid RGBA payload size: expected {expected}, got {len(pixels)}")
    raw = bytearray()
    stride = width * 4
    for offset in range(0, len(pixels), stride):
        raw.append(0)
        raw.extend(pixels[offset : offset + stride])
    payload = _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    payload += _png_chunk(b"IDAT", zlib.compress(bytes(raw)))
    payload += _png_chunk(b"IEND", b"")
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + payload)


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def _read_png_rgba(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"image not found: {path}")
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"unsupported image format for pixel diff: {path}")
    offset = 8
    width = height = color_type = bit_depth = None
    compressed = bytearray()
    while offset < len(data):
        if offset + 8 > len(data):
            raise ValueError(f"malformed PNG chunk header: {path}")
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = data[offset + 4 : offset + 8]
        chunk_data = data[offset + 8 : offset + 8 + length]
        offset += 12 + length
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type = struct.unpack(">IIBB", chunk_data[:10])
        elif chunk_type == b"IDAT":
            compressed.extend(chunk_data)
        elif chunk_type == b"IEND":
            break
    if width is None or height is None or bit_depth is None or color_type is None:
        raise ValueError(f"PNG is missing IHDR: {path}")
    if bit_depth != 8 or color_type not in {2, 6}:
        raise ValueError(f"unsupported PNG encoding for pixel diff: {path}")
    channels = 4 if color_type == 6 else 3
    stride = width * channels
    raw = zlib.decompress(bytes(compressed))
    rows: list[bytes] = []
    position = 0
    previous = bytes(stride)
    for _ in range(height):
        filter_type = raw[position]
        position += 1
        scanline = bytearray(raw[position : position + stride])
        position += stride
        _unfilter_scanline(scanline, previous, filter_type, channels)
        rows.append(bytes(scanline))
        previous = bytes(scanline)
    pixels = bytearray()
    for row in rows:
        if channels == 4:
            pixels.extend(row)
        else:
            for index in range(0, len(row), 3):
                pixels.extend(row[index : index + 3])
                pixels.append(255)
    return {"width": width, "height": height, "pixels": bytes(pixels)}


def _unfilter_scanline(scanline: bytearray, previous: bytes, filter_type: int, channels: int) -> None:
    for index, value in enumerate(scanline):
        left = scanline[index - channels] if index >= channels else 0
        up = previous[index]
        up_left = previous[index - channels] if index >= channels else 0
        if filter_type == 0:
            continue
        if filter_type == 1:
            scanline[index] = (value + left) & 0xFF
        elif filter_type == 2:
            scanline[index] = (value + up) & 0xFF
        elif filter_type == 3:
            scanline[index] = (value + ((left + up) // 2)) & 0xFF
        elif filter_type == 4:
            scanline[index] = (value + _paeth(left, up, up_left)) & 0xFF
        else:
            raise ValueError(f"unsupported PNG filter: {filter_type}")


def _paeth(left: int, up: int, up_left: int) -> int:
    estimate = left + up - up_left
    distance_left = abs(estimate - left)
    distance_up = abs(estimate - up)
    distance_up_left = abs(estimate - up_left)
    if distance_left <= distance_up and distance_left <= distance_up_left:
        return left
    if distance_up <= distance_up_left:
        return up
    return up_left


def _top_diffs(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    diffs: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        box = item.get("box")
        if not isinstance(box, dict):
            continue
        normalized_box = {
            "x": _non_negative_int(box.get("x")),
            "y": _non_negative_int(box.get("y")),
            "width": _positive_int(box.get("width")),
            "height": _positive_int(box.get("height")),
        }
        if None in normalized_box.values():
            continue
        mean_delta = _non_negative_float(item.get("mean_delta"))
        max_delta = _non_negative_float(item.get("max_delta"))
        area_ratio = _bounded_float(item.get("area_ratio"), minimum=0.0, maximum=1.0)
        severity = _bounded_float(item.get("severity"), minimum=0.0, maximum=100.0)
        diffs.append(
            {
                "label": str(item.get("label") or "unnamed_region"),
                "box": normalized_box,
                "mean_delta": mean_delta if mean_delta is not None else 0.0,
                "max_delta": max_delta if max_delta is not None else 0.0,
                "area_ratio": area_ratio if area_ratio is not None else 0.0,
                "severity": severity if severity is not None else 0.0,
            }
        )
    return sorted(diffs, key=lambda diff: diff["severity"], reverse=True)


def _heatmap_score(top_diffs: list[dict[str, Any]]) -> int:
    if not top_diffs:
        return 0
    weighted = sum(float(diff["severity"]) * max(float(diff["area_ratio"]), 0.01) for diff in top_diffs[:5])
    peak = max(float(diff["severity"]) for diff in top_diffs[:5])
    return min(100, round(max(peak, weighted)))


def _non_negative_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _positive_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def _non_negative_float(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
        return float(value)
    return None


def _bounded_float(value: Any, *, minimum: float, maximum: float) -> float | None:
    number = _non_negative_float(value)
    if number is None or number < minimum or number > maximum:
        return None
    return number


def _overall_score(results: list[dict[str, Any]]) -> int:
    if not results:
        return 0
    return round(sum(int(result["quality_score"]) for result in results) / len(results))


def _overall_status(viewport_results: list[dict[str, Any]], measured_results: list[dict[str, Any]]) -> str:
    if not measured_results or any(result["status"] == "missing_observation" for result in viewport_results):
        return "incomplete"
    return "passed" if all(result["status"] == "passed" for result in measured_results) else "failed"
