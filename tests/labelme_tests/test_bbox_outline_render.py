"""Bounding boxes render as outlines so the fish inside stays visible."""

import json
import os
import os.path as osp
import shutil
import tempfile

import pytest
from PIL import Image
from qtpy import QtCore
from qtpy import QtWidgets

import labelme.app
from labelme.shape import Shape
from labelme.widgets.canvas import FOCUS_DIMMED_OPACITY

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytestmark = pytest.mark.gui

IMAGE_WIDTH = 240
IMAGE_HEIGHT = 180


@pytest.fixture(autouse=True)
def _close_message_boxes(qtbot):
    """Close modal warnings so offscreen tests are not blocked."""
    timer = QtCore.QTimer()
    timer.setInterval(20)

    def _close():
        for widget in QtWidgets.QApplication.topLevelWidgets():
            if isinstance(widget, QtWidgets.QMessageBox) and widget.isVisible():
                widget.done(0)

    timer.timeout.connect(_close)
    timer.start()
    yield
    timer.stop()


def _fish_pixel(x, y):
    return ((x * 7) % 256, (y * 11) % 256, (x * 3 + y * 5) % 256)


def _image(path):
    image = Image.new("RGB", (IMAGE_WIDTH, IMAGE_HEIGHT))
    pixels = image.load()
    for y in range(IMAGE_HEIGHT):
        for x in range(IMAGE_WIDTH):
            pixels[x, y] = _fish_pixel(x, y)
    image.save(path, quality=95)


def _rect(label, track_id, x1, y1, x2, y2):
    return {
        "label": label,
        "points": [[x1, y1], [x2, y2]],
        "group_id": None,
        "description": "",
        "shape_type": "rectangle",
        "flags": {},
        "track_id": str(track_id),
        "mask": None,
    }


def _dense_shapes():
    """Overlapping boxes covering most of the frame."""
    return [
        _rect("carp", 1, 18, 36, 96, 108),
        _rect("pike", 2, 48, 42, 128, 118),
        _rect("trout", 3, 78, 34, 158, 112),
        _rect("perch", 4, 28, 78, 118, 150),
        _rect("bass", 5, 88, 72, 176, 148),
        _rect("eel", 6, 118, 48, 206, 128),
        _rect("roach", 7, 58, 88, 148, 162),
        _rect("bream", 8, 138, 86, 220, 164),
    ]


def _write_json(path, image_name, shapes):
    data = {
        "version": "5.4.1",
        "flags": {},
        "shapes": shapes,
        "imagePath": image_name,
        "imageData": None,
        "imageHeight": IMAGE_HEIGHT,
        "imageWidth": IMAGE_WIDTH,
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)


def _project(root, name, shapes):
    folder = osp.join(root, name)
    os.makedirs(folder)
    _image(osp.join(folder, "f0.jpg"))
    _write_json(osp.join(folder, "f0.json"), "f0.jpg", shapes)
    return folder


def _read(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _open(qtbot, folder):
    win = labelme.app.MainWindow()
    qtbot.addWidget(win)
    win.resize(980, 760)
    win.show()
    win._config["validate_label"] = None
    win.switchProject(folder)

    def _loaded():
        assert win.lastOpenDir
        assert osp.normpath(win.lastOpenDir) == osp.normpath(folder)
        assert win.imageData is not None

    if win.imageList:
        qtbot.waitUntil(_loaded)
    win.setZoom(100)
    QtWidgets.QApplication.processEvents()
    return win


def _id_item(win, track_id):
    wanted = str(track_id)
    for item in win.IDList:
        shape = item.shape()
        if shape is not None and str(shape.track_id) == wanted:
            return item
    raise AssertionError("Polygon IDs has no Track ID {}".format(track_id))


def _select_track_id(win, track_id):
    item = _id_item(win, track_id)
    win.IDList.clearSelection()
    win.IDList.selectItem(item)
    QtWidgets.QApplication.processEvents()
    return item


def _set_focus_display_mode(win, mode):
    index = win.trackFocusModeCombo.findData(mode)
    assert index >= 0
    win.trackFocusModeCombo.setCurrentIndex(index)
    QtWidgets.QApplication.processEvents()
    assert win._focus_display_mode == mode


def _shape_by_track_id(win, track_id):
    wanted = str(track_id)
    for shape in win.canvas.shapes:
        if str(shape.track_id) == wanted:
            return shape
    raise AssertionError("No shape with Track ID {}".format(track_id))


def _deselect_all(win):
    win.canvas.deSelectShape()
    for shape in win.canvas.shapes:
        shape.selected = False
    win.canvas.hShape = None
    QtWidgets.QApplication.processEvents()


def _render(win, show_track_ids=False):
    previous = win.canvas.show_track_ids
    win.canvas.show_track_ids = show_track_ids
    win.canvas.repaint()
    QtWidgets.QApplication.processEvents()
    grabbed = win.canvas.grab().toImage()
    win.canvas.show_track_ids = previous
    win.canvas.repaint()
    QtWidgets.QApplication.processEvents()
    return grabbed


def _render_background(win):
    """Grab the fish image with no boxes painted."""
    saved_shapes = list(win.canvas.shapes)
    saved_current = win.canvas.current
    win.canvas.shapes = []
    win.canvas.current = None
    background = _render(win, show_track_ids=False)
    win.canvas.shapes = saved_shapes
    win.canvas.current = saved_current
    return background


def _source_image(win):
    return win.canvas.pixmap.toImage()


def _widget_xy(canvas, x, y):
    offset = canvas.offsetToCenter()
    scale = canvas.scale if canvas.scale else 1.0
    return (x + offset.x()) * scale, (y + offset.y()) * scale


def _pixel(image, px, py):
    px = min(max(int(px), 0), image.width() - 1)
    py = min(max(int(py), 0), image.height() - 1)
    return image.pixelColor(px, py)


def _color_at(image, canvas, x, y):
    wx, wy = _widget_xy(canvas, x, y)
    dpr = image.devicePixelRatio() or 1.0
    return _pixel(image, round(wx * dpr), round(wy * dpr))


def _neighborhood(image, canvas, x, y, radius=1):
    wx, wy = _widget_xy(canvas, x, y)
    dpr = image.devicePixelRatio() or 1.0
    cx = int(round(wx * dpr))
    cy = int(round(wy * dpr))
    colors = []
    for dx in range(-radius, radius + 1):
        for dy in range(-radius, radius + 1):
            colors.append(_pixel(image, cx + dx, cy + dy))
    return colors


def _rgb(color):
    return color.red(), color.green(), color.blue()


def _distance(color_a, color_b):
    ar, ag, ab = _rgb(color_a) if hasattr(color_a, "red") else color_a
    br, bg, bb = _rgb(color_b) if hasattr(color_b, "red") else color_b
    return abs(ar - br) + abs(ag - bg) + abs(ab - bb)


def _source_color(source, x, y):
    return source.pixelColor(int(x), int(y))


def _box_points(shape):
    xs = [point.x() for point in shape.points]
    ys = [point.y() for point in shape.points]
    return min(xs), min(ys), max(xs), max(ys)


def _near_any_contour(shapes, x, y, margin=5):
    for shape in shapes:
        x1, y1, x2, y2 = _box_points(shape)
        on_vertical = (abs(x - x1) <= margin or abs(x - x2) <= margin) and (
            y1 - margin <= y <= y2 + margin
        )
        on_horizontal = (abs(y - y1) <= margin or abs(y - y2) <= margin) and (
            x1 - margin <= x <= x2 + margin
        )
        if on_vertical or on_horizontal:
            return True
    return False


def _interior_samples(shape, all_shapes):
    x1, y1, x2, y2 = _box_points(shape)
    samples = []
    x = x1 + 10
    while x <= x2 - 10:
        y = y1 + 10
        while y <= y2 - 10:
            if not _near_any_contour(all_shapes, x, y):
                samples.append((x, y))
            y += 8
        x += 8
    if not samples:
        samples.append(((x1 + x2) / 2.0, (y1 + y2) / 2.0))
    return samples


def _assert_interior_matches_image(win, rendered, background, shapes):
    for shape in shapes:
        samples = _interior_samples(shape, shapes)
        assert samples, "No interior samples for Track ID {}".format(shape.track_id)
        for x, y in samples:
            painted = _color_at(rendered, win.canvas, x, y)
            original = _color_at(background, win.canvas, x, y)
            nearby_painted = _neighborhood(rendered, win.canvas, x, y, radius=1)
            nearby_original = _neighborhood(background, win.canvas, x, y, radius=1)
            best = min(
                _distance(paint, orig)
                for paint in nearby_painted
                for orig in nearby_original
            )
            assert best <= 4, (
                "Interior of Track ID {} at ({:.1f}, {:.1f}) was tinted: "
                "{} vs {}".format(
                    shape.track_id,
                    x,
                    y,
                    _rgb(painted),
                    _rgb(original),
                )
            )


def _edge_neighborhood(shape):
    x1, y1, x2, y2 = _box_points(shape)
    mid_x = (x1 + x2) / 2.0
    mid_y = (y1 + y2) / 2.0
    samples = []
    for delta in range(-3, 4):
        samples.append((mid_x + delta, y1))
        samples.append((mid_x + delta, y2))
        samples.append((x1, mid_y + delta))
        samples.append((x2, mid_y + delta))
    return samples


def _edge_pixels(win, rendered, background, shape):
    painted_pixels = []
    max_delta = 0
    for x, y in _edge_neighborhood(shape):
        originals = _neighborhood(background, win.canvas, x, y, radius=2)
        original = originals[len(originals) // 2]
        for painted in _neighborhood(rendered, win.canvas, x, y, radius=2):
            delta = _distance(painted, original)
            if delta > max_delta:
                max_delta = delta
            if delta > 12:
                painted_pixels.append(painted)
    return painted_pixels, max_delta


def _assert_contour_uses_color(
    win, rendered, background, shape, expected, max_distance=90
):
    painted_pixels, delta = _edge_pixels(win, rendered, background, shape)
    assert delta > 18, "Track ID {} contour was not painted over the image".format(
        shape.track_id
    )
    matches = [
        painted
        for painted in painted_pixels
        if _distance(painted, expected) <= max_distance
    ]
    assert matches, "Track ID {} contour is not close to {}".format(
        shape.track_id,
        expected if not hasattr(expected, "red") else _rgb(expected),
    )
    return matches[0]


def _blend(foreground, background, alpha):
    fr, fg, fb = _rgb(foreground) if hasattr(foreground, "red") else foreground
    br, bg, bb = _rgb(background) if hasattr(background, "red") else background
    return (
        int(round(alpha * fr + (1.0 - alpha) * br)),
        int(round(alpha * fg + (1.0 - alpha) * bg)),
        int(round(alpha * fb + (1.0 - alpha) * bb)),
    )


def _add_new_box(win, track_id="99"):
    shape = Shape(label="newfish", shape_type="rectangle", track_id=str(track_id))
    shape.addPoint(QtCore.QPointF(150, 96))
    shape.addPoint(QtCore.QPointF(214, 156))
    shape.close()
    win.canvas.loadShapes([shape], replace=False)
    win.addLabel(shape)
    win._update_shape_color(shape)
    return shape


def test_all_objects_mode_draws_outlines_without_interior_fill(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(root, "seq", _dense_shapes())
        win = _open(qtbot, project)
        _deselect_all(win)
        background = _render_background(win)
        rendered = _render(win, show_track_ids=False)

        assert len(win.canvas.shapes) == 8
        _assert_interior_matches_image(win, rendered, background, win.canvas.shapes)

        colors = []
        for shape in win.canvas.shapes:
            painted = _assert_contour_uses_color(
                win, rendered, background, shape, shape.line_color
            )
            colors.append(_rgb(painted))
        assert len(set(colors)) >= 6
    finally:
        shutil.rmtree(root)


def test_selected_hovered_and_new_boxes_stay_unfilled(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(root, "seq", _dense_shapes())
        win = _open(qtbot, project)
        background = _render_background(win)

        selected = _shape_by_track_id(win, 3)
        win.canvas.selectShapes([selected])
        QtWidgets.QApplication.processEvents()
        rendered = _render(win, show_track_ids=False)
        _assert_interior_matches_image(win, rendered, background, win.canvas.shapes)
        assert selected.fill is False

        hovered = _shape_by_track_id(win, 5)
        win.canvas.hShape = hovered
        rendered = _render(win, show_track_ids=False)
        _assert_interior_matches_image(win, rendered, background, win.canvas.shapes)
        assert hovered.fill is False

        created = _add_new_box(win, "99")
        win.canvas.selectShapes([created])
        QtWidgets.QApplication.processEvents()
        rendered = _render(win, show_track_ids=False)
        _assert_interior_matches_image(win, rendered, background, win.canvas.shapes)
        _assert_contour_uses_color(
            win, rendered, background, created, created.select_line_color
        )
        assert created.fill is False
        assert created.line_color.getRgb()[:3] != selected.line_color.getRgb()[:3]
    finally:
        shutil.rmtree(root)


def test_dimmed_mode_dims_only_outlines_and_keeps_fish_visible(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(root, "seq", _dense_shapes())
        win = _open(qtbot, project)
        _select_track_id(win, 3)
        _set_focus_display_mode(win, "dimmed")
        image_background = _render_background(win)
        rendered = _render(win, show_track_ids=False)

        focused = _shape_by_track_id(win, 3)
        dimmed = [shape for shape in win.canvas.shapes if shape is not focused]
        _assert_interior_matches_image(
            win, rendered, image_background, win.canvas.shapes
        )

        focused_pixels, focused_delta = _edge_pixels(
            win, rendered, image_background, focused
        )
        assert focused_delta > 40
        # Focused boxes stay fully opaque: white selection outline, yellow
        # highlight, and/or the Track ID color, never a faded contour.
        highlight = (255, 220, 0)
        assert any(
            _distance(pixel, focused.line_color) <= 90
            or _distance(pixel, focused.select_line_color) <= 90
            or _distance(pixel, highlight) <= 90
            for pixel in focused_pixels
        )

        dimmed_colors = []
        source = _source_image(win)
        for shape in dimmed:
            x1, y1, x2, y2 = _box_points(shape)
            background = _source_color(source, (x1 + x2) / 2.0, y2)
            expected = _blend(shape.line_color, background, FOCUS_DIMMED_OPACITY)
            painted_pixels, delta = _edge_pixels(win, rendered, image_background, shape)
            assert delta > 8, "Dimmed Track ID {} contour disappeared".format(
                shape.track_id
            )
            faded = [
                pixel for pixel in painted_pixels if _distance(pixel, expected) <= 80
            ]
            assert faded, "Dimmed Track ID {} contour is not a faded {}".format(
                shape.track_id,
                _rgb(shape.line_color),
            )
            # The faded contour must stay closer to the blend than a full
            # opacity Track ID outline would be.
            assert _distance(faded[0], shape.line_color) > _distance(faded[0], expected)
            dimmed_colors.append(shape.line_color.getRgb()[:3])
        assert len(set(dimmed_colors)) >= 5
        assert win.canvas.last_focus_paint[-1]["track_id"] == "3"
        assert win.canvas.last_focus_paint[-1]["opacity"] == 1.0
    finally:
        shutil.rmtree(root)


def test_isolated_mode_focused_box_has_no_interior_fill(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(root, "seq", _dense_shapes())
        win = _open(qtbot, project)
        _select_track_id(win, 3)
        _set_focus_display_mode(win, "isolated")
        background = _render_background(win)
        rendered = _render(win, show_track_ids=False)

        visible = [shape for shape in win.canvas.shapes if win.canvas.isVisible(shape)]
        assert [str(shape.track_id) for shape in visible] == ["3"]
        _assert_interior_matches_image(win, rendered, background, visible)
        focused = visible[0]
        painted_pixels, delta = _edge_pixels(win, rendered, background, focused)
        assert delta > 40
        assert focused.fill is False
        assert painted_pixels
    finally:
        shutil.rmtree(root)


def test_track_id_labels_remain_readable_in_both_modes(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(root, "seq", _dense_shapes())
        win = _open(qtbot, project)
        badges = win.canvas.trackIdBadges()
        assert {text for text, _rect in badges} == {
            "1",
            "2",
            "3",
            "4",
            "5",
            "6",
            "7",
            "8",
        }

        rendered = _render(win, show_track_ids=True)
        readable = 0
        for text, rect in badges:
            samples = []
            for x in (rect.left() + 2, rect.center().x(), rect.right() - 2):
                for y in (rect.top() + 2, rect.center().y(), rect.bottom() - 2):
                    samples.extend(_neighborhood(rendered, win.canvas, x, y, radius=1))
            has_dark_fill = any(
                color.red() < 80 and color.green() < 80 and color.blue() < 80
                for color in samples
            )
            has_light_text = any(
                color.red() > 180 and color.green() > 180 and color.blue() > 180
                for color in samples
            )
            if has_dark_fill and has_light_text:
                readable += 1
        assert readable >= 6

        _select_track_id(win, 3)
        _set_focus_display_mode(win, "dimmed")
        dimmed_badges = win.canvas.trackIdBadgePaintInfo()
        assert {item["text"] for item in dimmed_badges} == {
            "1",
            "2",
            "3",
            "4",
            "5",
            "6",
            "7",
            "8",
        }
        focused_badge = next(item for item in dimmed_badges if item["text"] == "3")
        assert focused_badge["opacity"] == 1.0
        assert focused_badge["highlighted"] is True
        for item in dimmed_badges:
            if item["text"] != "3":
                assert item["opacity"] == FOCUS_DIMMED_OPACITY
                assert item["dimmed"] is True

        rendered = _render(win, show_track_ids=True)
        focused_rect = next(
            rect for text, rect in win.canvas.trackIdBadges() if text == "3"
        )
        focused_samples = _neighborhood(
            rendered,
            win.canvas,
            focused_rect.left() + 3,
            focused_rect.center().y(),
            radius=1,
        )
        # Highlighted focused badge is bright yellow with dark text nearby.
        assert any(
            color.red() > 160 and color.green() > 140 for color in focused_samples
        )
    finally:
        shutil.rmtree(root)


def test_outline_rendering_does_not_change_save_or_autosave(qtbot):
    root = tempfile.mkdtemp()
    try:
        original_shapes = _dense_shapes()
        project = _project(root, "seq", original_shapes)
        original = _read(osp.join(project, "f0.json"))
        win = _open(qtbot, project)

        _deselect_all(win)
        _render(win, show_track_ids=True)
        win.saveFile()
        saved = _read(osp.join(project, "f0.json"))
        assert [shape["track_id"] for shape in saved["shapes"]] == [
            shape["track_id"] for shape in original["shapes"]
        ]
        assert [shape["points"] for shape in saved["shapes"]] == [
            shape["points"] for shape in original["shapes"]
        ]
        assert [shape["label"] for shape in saved["shapes"]] == [
            shape["label"] for shape in original["shapes"]
        ]

        _select_track_id(win, 3)
        _set_focus_display_mode(win, "dimmed")
        _render(win, show_track_ids=True)
        win._config["auto_save"] = True
        win.setDirty()
        autosaved = _read(osp.join(project, "f0.json"))
        assert [shape["track_id"] for shape in autosaved["shapes"]] == [
            shape["track_id"] for shape in original["shapes"]
        ]
        assert [shape["points"] for shape in autosaved["shapes"]] == [
            shape["points"] for shape in original["shapes"]
        ]
        for shape in autosaved["shapes"]:
            assert "focus_mode" not in shape
            assert "focus_display_mode" not in shape
            assert "track_id_conflict" not in shape

        created = _add_new_box(win, "99")
        win.canvas.selectShapes([created])
        win.setDirty()
        after_create = _read(osp.join(project, "f0.json"))
        assert "99" in [shape["track_id"] for shape in after_create["shapes"]]
        assert len(after_create["shapes"]) == 9
        new_shape = next(
            shape for shape in after_create["shapes"] if shape["track_id"] == "99"
        )
        assert new_shape["label"] == "newfish"
        assert new_shape["shape_type"] == "rectangle"
    finally:
        shutil.rmtree(root)
