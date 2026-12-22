"""Track ID focus mode: isolate one fish without changing annotations."""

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
from labelme.widgets.canvas import FOCUS_DIMMED_OPACITY

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytestmark = pytest.mark.gui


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


def _image(path):
    Image.new("RGB", (120, 90), (30, 60, 90)).save(path)


def _rect(label, track_id, x=10, y=12):
    return {
        "label": label,
        "points": [[x, y], [x + 30, y + 24]],
        "group_id": None,
        "description": "",
        "shape_type": "rectangle",
        "flags": {},
        "track_id": str(track_id),
        "mask": None,
    }


def _write_json(path, image_name, shapes):
    data = {
        "version": "5.4.1",
        "flags": {},
        "shapes": shapes,
        "imagePath": image_name,
        "imageData": None,
        "imageHeight": 90,
        "imageWidth": 120,
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)


def _project(root, name, frames):
    folder = osp.join(root, name)
    os.makedirs(folder)
    for stem, shapes in frames:
        _image(osp.join(folder, stem + ".jpg"))
        if shapes is not None:
            _write_json(
                osp.join(folder, stem + ".json"),
                stem + ".jpg",
                shapes,
            )
    return folder


def _read(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _open(qtbot, folder):
    win = labelme.app.MainWindow()
    qtbot.addWidget(win)
    win.resize(900, 700)
    win.show()
    win._config["validate_label"] = None
    win.switchProject(folder)

    def _loaded():
        assert win.lastOpenDir
        assert osp.normpath(win.lastOpenDir) == osp.normpath(folder)
        assert win.imageData is not None

    if win.imageList:
        qtbot.waitUntil(_loaded)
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
    assert win.trackFocusModeCombo.currentData() == mode
    assert win._focus_display_mode == mode


def _enable_focus(win):
    _set_focus_display_mode(win, "isolated")
    assert win._focus_mode is True
    assert win.canvas.focus_mode is True
    assert win.canvas.focus_display_mode == "isolated"


def _visible_shapes(win):
    return [shape for shape in win.canvas.shapes if win.canvas.isVisible(shape)]


def _visible_track_ids(win):
    return [str(shape.track_id) for shape in _visible_shapes(win)]


def _snapshot_shapes(win):
    snapshot = []
    for shape in win.canvas.shapes:
        snapshot.append(
            {
                "label": shape.label,
                "track_id": shape.track_id,
                "group_id": shape.group_id,
                "points": [(point.x(), point.y()) for point in shape.points],
                "line_color": shape.line_color.getRgb(),
                "fill_color": shape.fill_color.getRgb(),
            }
        )
    return snapshot


def _status_blob(win):
    return " | ".join(
        [
            win.track_focus_status_text(),
            win.trackFocusStatusLabel.text(),
            win.statusBar().currentMessage(),
        ]
    )


def test_1_polygon_ids_selects_track_id_not_label_or_index(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                (
                    "f0",
                    [
                        _rect("15", 3, x=8),
                        _rect("carp", 15, x=48),
                        _rect("pike", 8, x=82),
                    ],
                )
            ],
        )
        win = _open(qtbot, project)
        assert [str(shape.track_id) for shape in win.canvas.shapes] == [
            "3",
            "15",
            "8",
        ]
        assert [shape.label for shape in win.canvas.shapes] == ["15", "carp", "pike"]
        assert [item.text() for item in win.IDList] == ["3", "15", "8"]
        for item in win.IDList:
            assert item.text() == str(item.shape().track_id)
            assert item.shape() in win.canvas.shapes

        item = _select_track_id(win, 15)
        assert item.shape().label == "carp"
        assert str(item.shape().track_id) == "15"
        assert win._focused_track_id == "15"
        selected = win.IDList.selectedItems()
        assert item in selected
        assert len(selected) == 1
        assert selected[0].shape() is item.shape()
        # The class label "15" belongs to Track ID 3, not the focused fish.
        assert win.canvas.shapes[0].label == "15"
        assert str(win.canvas.shapes[0].track_id) == "3"
        assert win._focused_track_id != str(win.canvas.shapes[0].track_id)
    finally:
        shutil.rmtree(root)


def test_2_focus_mode_hides_other_boxes_but_keeps_track_id_label(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                (
                    "f0",
                    [
                        _rect("carp", 4, x=8),
                        _rect("pike", 15, x=48),
                        _rect("trout", 21, x=82),
                    ],
                )
            ],
        )
        win = _open(qtbot, project)
        _select_track_id(win, 15)
        _enable_focus(win)

        assert len(win.canvas.shapes) == 3
        assert _visible_track_ids(win) == ["15"]
        assert [str(shape.track_id) for shape in win.canvas.shapes] == [
            "4",
            "15",
            "21",
        ]
        win.canvas.scale = 1.0
        win.canvas.show_track_ids = True
        badges = win.canvas.trackIdBadges()
        assert [text for text, _rect in badges] == ["15"]
        assert "Режим фокусировки: Track ID = 15" in _status_blob(win)

        hidden = [shape for shape in win.canvas.shapes if str(shape.track_id) != "15"]
        focused = next(
            shape for shape in win.canvas.shapes if str(shape.track_id) == "15"
        )
        for shape in hidden:
            assert win.canvas.isVisible(shape) is False
            center = shape.boundingRect().center()
            hit = None
            for candidate in reversed(
                [s for s in win.canvas.shapes if win.canvas.isVisible(s)]
            ):
                if candidate.containsPoint(center):
                    hit = candidate
                    break
            assert hit is None
        assert win.canvas.isVisible(focused) is True
        assert win.IDList.selectedItems()
        assert str(win.IDList.selectedItems()[0].shape().track_id) == "15"
    finally:
        shutil.rmtree(root)


def test_3_focus_survives_forward_and_backward_navigation(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                ("f0", [_rect("carp", 15, x=8), _rect("pike", 4, x=50)]),
                ("f1", [_rect("pike", 4, x=52), _rect("carp", 15, x=18)]),
                ("f2", [_rect("carp", 15, x=28), _rect("trout", 9, x=60)]),
                ("f3", [_rect("trout", 9, x=62), _rect("carp", 15, x=36)]),
            ],
        )
        win = _open(qtbot, project)
        _select_track_id(win, 15)
        _enable_focus(win)
        assert win._focused_track_id == "15"
        assert _visible_track_ids(win) == ["15"]

        for _ in range(3):
            win.openNextImg()
            assert win._focus_mode is True
            assert win._focused_track_id == "15"
            assert win.canvas.focus_mode is True
            assert _visible_track_ids(win) == ["15"]
            assert "15" in [str(shape.track_id) for shape in win.canvas.shapes]

        for _ in range(3):
            win.openPrevImg()
            assert win._focus_mode is True
            assert win._focused_track_id == "15"
            assert _visible_track_ids(win) == ["15"]
        assert osp.basename(win.filename) == "f0.jpg"
    finally:
        shutil.rmtree(root)


def test_4_missing_track_id_shows_no_boxes_and_keeps_focus(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                ("f0", [_rect("carp", 15, x=8), _rect("pike", 4, x=50)]),
                ("f1", [_rect("pike", 4, x=52), _rect("trout", 9, x=70)]),
                ("f2", [_rect("pike", 4, x=54)]),
            ],
        )
        win = _open(qtbot, project)
        _select_track_id(win, 15)
        _enable_focus(win)
        assert _visible_track_ids(win) == ["15"]

        win.openNextImg()
        assert osp.basename(win.filename) == "f1.jpg"
        assert win._focus_mode is True
        assert win._focused_track_id == "15"
        assert [str(shape.track_id) for shape in win.canvas.shapes] == ["4", "9"]
        assert _visible_shapes(win) == []
        assert win.canvas.trackIdBadges() == []
        status = _status_blob(win)
        assert "Track ID = 15" in status
        assert "не найден на этом кадре" in status
        assert "4" not in _visible_track_ids(win)
        assert "9" not in _visible_track_ids(win)

        win.openNextImg()
        assert win._focused_track_id == "15"
        assert _visible_shapes(win) == []
        assert "не найден на этом кадре" in _status_blob(win)
    finally:
        shutil.rmtree(root)


def test_5_reappearing_track_id_is_shown_again(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                ("f0", [_rect("carp", 15, x=8), _rect("pike", 4, x=50)]),
                ("f1", [_rect("pike", 4, x=52)]),
                ("f2", [_rect("pike", 4, x=54)]),
                ("f3", [_rect("carp", 15, x=30), _rect("pike", 4, x=58)]),
            ],
        )
        win = _open(qtbot, project)
        _select_track_id(win, 15)
        _enable_focus(win)

        win.openNextImg()
        win.openNextImg()
        assert win._focused_track_id == "15"
        assert _visible_shapes(win) == []

        win.openNextImg()
        assert osp.basename(win.filename) == "f3.jpg"
        assert win._focus_mode is True
        assert win._focused_track_id == "15"
        assert _visible_track_ids(win) == ["15"]
        focused = _visible_shapes(win)[0]
        assert focused.points[0].x() == 30
        assert [text for text, _rect in win.canvas.trackIdBadges()] == ["15"]
        assert win.IDList.selectedItems()
        assert str(win.IDList.selectedItems()[0].shape().track_id) == "15"
        assert "Режим фокусировки: Track ID = 15" in _status_blob(win)
        assert "не найден" not in win.track_focus_status_text()
    finally:
        shutil.rmtree(root)


def test_6_switching_track_id_updates_focus(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                (
                    "f0",
                    [
                        _rect("carp", 15, x=8),
                        _rect("pike", 4, x=48),
                        _rect("trout", 9, x=82),
                    ],
                ),
                (
                    "f1",
                    [
                        _rect("trout", 9, x=70),
                        _rect("carp", 15, x=20),
                        _rect("pike", 4, x=44),
                    ],
                ),
            ],
        )
        win = _open(qtbot, project)
        _select_track_id(win, 15)
        _enable_focus(win)
        assert _visible_track_ids(win) == ["15"]

        _select_track_id(win, 4)
        assert win._focus_mode is True
        assert win._focused_track_id == "4"
        assert _visible_track_ids(win) == ["4"]
        assert [text for text, _rect in win.canvas.trackIdBadges()] == ["4"]
        assert str(win.IDList.selectedItems()[0].shape().track_id) == "4"
        assert "Режим фокусировки: Track ID = 4" in _status_blob(win)

        win.openNextImg()
        assert win._focused_track_id == "4"
        assert _visible_track_ids(win) == ["4"]
        _select_track_id(win, 9)
        assert win._focused_track_id == "9"
        assert _visible_track_ids(win) == ["9"]
        assert len(win.canvas.shapes) == 3
    finally:
        shutil.rmtree(root)


def test_7_show_all_objects_restores_original_shapes(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                (
                    "f0",
                    [
                        _rect("carp", 15, x=8),
                        _rect("pike", 4, x=48),
                        _rect("trout", 9, x=82),
                    ],
                )
            ],
        )
        json_path = osp.join(project, "f0.json")
        original = open(json_path, "rb").read()
        win = _open(qtbot, project)
        before = _snapshot_shapes(win)
        _select_track_id(win, 15)
        _enable_focus(win)
        assert _visible_track_ids(win) == ["15"]
        assert _snapshot_shapes(win) == before

        win.showAllObjectsButton.click()
        QtWidgets.QApplication.processEvents()
        assert win._focus_mode is False
        assert win.canvas.focus_mode is False
        assert sorted(_visible_track_ids(win)) == ["15", "4", "9"]
        assert _snapshot_shapes(win) == before
        assert open(json_path, "rb").read() == original
        assert win.trackFocusModeCombo.currentData() == "all"
        assert win.actions.trackFocusMode.isChecked() is False
        assert win.actions.trackFocusDimmed.isChecked() is False

        _enable_focus(win)
        win.actions.trackFocusMode.trigger()
        QtWidgets.QApplication.processEvents()
        assert win._focus_mode is False
        assert win._focus_display_mode == "all"
        assert win.trackFocusModeCombo.currentData() == "all"
        assert sorted(_visible_track_ids(win)) == ["15", "4", "9"]
        assert _snapshot_shapes(win) == before
    finally:
        shutil.rmtree(root)


def test_8_save_and_autosave_write_hidden_objects_unchanged(qtbot):
    root = tempfile.mkdtemp()
    try:
        frames = [
            (
                "f0",
                [
                    _rect("carp", 15, x=8),
                    _rect("pike", 4, x=48),
                    _rect("trout", 9, x=82),
                ],
            ),
            (
                "f1",
                [
                    _rect("pike", 4, x=50),
                    _rect("carp", 15, x=18),
                ],
            ),
            (
                "f2",
                [
                    _rect("trout", 9, x=60),
                    _rect("pike", 4, x=52),
                    _rect("carp", 15, x=28),
                ],
            ),
        ]
        project = _project(root, "seq", frames)
        originals = {
            stem: _read(osp.join(project, stem + ".json")) for stem, _shapes in frames
        }
        win = _open(qtbot, project)
        _select_track_id(win, 15)
        _enable_focus(win)
        assert len(win.canvas.shapes) == 3
        assert _visible_track_ids(win) == ["15"]

        win.saveFile()
        saved0 = _read(osp.join(project, "f0.json"))
        assert [shape["track_id"] for shape in saved0["shapes"]] == ["15", "4", "9"]
        assert [shape["label"] for shape in saved0["shapes"]] == [
            "carp",
            "pike",
            "trout",
        ]
        assert saved0["shapes"][0]["points"] == originals["f0"]["shapes"][0]["points"]
        assert saved0["shapes"][1]["points"] == originals["f0"]["shapes"][1]["points"]
        assert saved0["shapes"][2]["points"] == originals["f0"]["shapes"][2]["points"]

        win._config["auto_save"] = True
        win.setDirty()
        assert len(_read(osp.join(project, "f0.json"))["shapes"]) == 3

        win.openNextImg()
        assert win._focused_track_id == "15"
        assert len(win.canvas.shapes) == 2
        assert _visible_track_ids(win) == ["15"]
        win.setDirty()
        saved1 = _read(osp.join(project, "f1.json"))
        assert [shape["track_id"] for shape in saved1["shapes"]] == ["4", "15"]
        assert [shape["label"] for shape in saved1["shapes"]] == ["pike", "carp"]
        win.saveFile()
        saved1_manual = _read(osp.join(project, "f1.json"))
        assert [shape["track_id"] for shape in saved1_manual["shapes"]] == [
            "4",
            "15",
        ]

        win.openNextImg()
        assert len(win.canvas.shapes) == 3
        win.saveFile()
        saved2 = _read(osp.join(project, "f2.json"))
        assert [shape["track_id"] for shape in saved2["shapes"]] == ["9", "4", "15"]
        assert [shape["label"] for shape in saved2["shapes"]] == [
            "trout",
            "pike",
            "carp",
        ]
        for stem, data in originals.items():
            current = _read(osp.join(project, stem + ".json"))
            assert [shape["track_id"] for shape in current["shapes"]] == [
                shape["track_id"] for shape in data["shapes"]
            ]
            assert [shape["label"] for shape in current["shapes"]] == [
                shape["label"] for shape in data["shapes"]
            ]
            assert [shape["points"] for shape in current["shapes"]] == [
                shape["points"] for shape in data["shapes"]
            ]
            for shape in current["shapes"]:
                assert "focus_mode" not in shape
                assert "track_id_conflict" not in shape
    finally:
        shutil.rmtree(root)


def test_9_opening_another_project_resets_focus_mode(qtbot):
    root = tempfile.mkdtemp()
    try:
        project_a = _project(
            root,
            "alpha",
            [
                ("a0", [_rect("carp", 15, x=8), _rect("pike", 4, x=48)]),
                ("a1", [_rect("carp", 15, x=18)]),
            ],
        )
        project_b = _project(
            root,
            "beta",
            [("b0", [_rect("trout", 2, x=12), _rect("eel", 7, x=50)])],
        )
        before_a = open(osp.join(project_a, "a0.json"), "rb").read()
        win = _open(qtbot, project_a)
        _select_track_id(win, 15)
        _enable_focus(win)
        assert win._focused_track_id == "15"
        assert _visible_track_ids(win) == ["15"]

        win.switchProject(project_b)
        assert win._focus_mode is False
        assert win._focused_track_id is None
        assert win.canvas.focus_mode is False
        assert win.canvas.focus_track_id is None
        assert win.canvas.focus_display_mode == "all"
        assert win._focus_display_mode == "all"
        assert win.trackFocusModeCombo.currentData() == "all"
        assert win.actions.trackFocusMode.isChecked() is False
        assert win.actions.trackFocusDimmed.isChecked() is False
        assert {str(shape.track_id) for shape in win.canvas.shapes} == {"2", "7"}
        assert sorted(_visible_track_ids(win)) == ["2", "7"]
        assert "15" not in _visible_track_ids(win)
        assert win.track_focus_status_text() == "Режим фокусировки: Выкл."
        assert open(osp.join(project_a, "a0.json"), "rb").read() == before_a
    finally:
        shutil.rmtree(root)


def _enable_dimmed(win):
    _set_focus_display_mode(win, "dimmed")
    assert win._focus_mode is False
    assert win.canvas.focus_mode is False
    assert win.canvas.focus_display_mode == "dimmed"
    assert win.actions.trackFocusDimmed.isChecked() is True
    assert win.actions.trackFocusMode.isChecked() is False


def _paint_canvas(win):
    win.canvas.repaint()
    QtWidgets.QApplication.processEvents()
    return list(win.canvas.last_focus_paint)


def test_10_mode_selector_switches_all_three_display_modes(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                (
                    "f0",
                    [
                        _rect("carp", 15, x=8),
                        _rect("pike", 4, x=48),
                        _rect("trout", 9, x=82),
                    ],
                )
            ],
        )
        win = _open(qtbot, project)
        labels = [
            win.trackFocusModeCombo.itemText(i)
            for i in range(win.trackFocusModeCombo.count())
        ]
        assert labels == [
            "Все объекты",
            "Полупрозрачные остальные",
            "Только выбранный Track ID",
        ]
        assert win.trackFocusModeCombo.currentData() == "all"
        _select_track_id(win, 15)

        _set_focus_display_mode(win, "dimmed")
        assert win.canvas.focus_display_mode == "dimmed"
        assert win.actions.trackFocusDimmed.isChecked() is True
        assert sorted(_visible_track_ids(win)) == ["15", "4", "9"]
        assert "Полупрозрачные остальные: Track ID = 15" in _status_blob(win)

        _set_focus_display_mode(win, "isolated")
        assert win.canvas.focus_mode is True
        assert _visible_track_ids(win) == ["15"]
        assert "Режим фокусировки: Track ID = 15" in _status_blob(win)

        _set_focus_display_mode(win, "all")
        assert win.canvas.focus_display_mode == "all"
        assert sorted(_visible_track_ids(win)) == ["15", "4", "9"]
        assert win.actions.trackFocusDimmed.isChecked() is False
        assert win.actions.trackFocusMode.isChecked() is False

        win.actions.trackFocusDimmed.trigger()
        QtWidgets.QApplication.processEvents()
        assert win._focus_display_mode == "dimmed"
        assert win.trackFocusModeCombo.currentData() == "dimmed"

        win.actions.trackFocusMode.trigger()
        QtWidgets.QApplication.processEvents()
        assert win._focus_display_mode == "isolated"
        assert win.trackFocusModeCombo.currentData() == "isolated"
        assert win.actions.trackFocusDimmed.isChecked() is False

        win.showAllObjectsButton.click()
        QtWidgets.QApplication.processEvents()
        assert win._focus_display_mode == "all"
        assert win.trackFocusModeCombo.currentData() == "all"
        assert sorted(_visible_track_ids(win)) == ["15", "4", "9"]
        assert win._focused_track_id == "15"
    finally:
        shutil.rmtree(root)


def test_11_dimmed_mode_paints_context_and_keeps_all_shapes(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                (
                    "f0",
                    [
                        _rect("carp", 4, x=8),
                        _rect("pike", 15, x=48),
                        _rect("trout", 21, x=82),
                    ],
                )
            ],
        )
        win = _open(qtbot, project)
        before = _snapshot_shapes(win)
        _select_track_id(win, 15)
        _enable_dimmed(win)

        assert len(win.canvas.shapes) == 3
        assert sorted(_visible_track_ids(win)) == ["15", "21", "4"]
        assert _snapshot_shapes(win) == before
        paint_order = [str(shape.track_id) for shape in win.canvas.shapesInPaintOrder()]
        assert paint_order[-1] == "15"
        assert set(paint_order[:-1]) == {"4", "21"}

        painted = _paint_canvas(win)
        assert [item["track_id"] for item in painted][-1] == "15"
        focused = next(item for item in painted if item["track_id"] == "15")
        dimmed = [item for item in painted if item["track_id"] != "15"]
        assert focused["opacity"] == 1.0
        assert focused["highlighted"] is True
        assert focused["dimmed"] is False
        assert dimmed
        for item in dimmed:
            assert item["opacity"] == FOCUS_DIMMED_OPACITY
            assert 0.20 <= item["opacity"] <= 0.25
            assert item["dimmed"] is True
            assert item["highlighted"] is False

        badges = win.canvas.trackIdBadgePaintInfo()
        assert {item["text"] for item in badges} == {"4", "15", "21"}
        focused_badge = next(item for item in badges if item["text"] == "15")
        assert focused_badge["opacity"] == 1.0
        assert focused_badge["highlighted"] is True
        for item in badges:
            if item["text"] != "15":
                assert item["opacity"] == FOCUS_DIMMED_OPACITY
                assert item["dimmed"] is True

        hidden_in_isolated = [
            shape for shape in win.canvas.shapes if str(shape.track_id) != "15"
        ]
        for shape in hidden_in_isolated:
            assert win.canvas.isVisible(shape) is True
            assert win.canvas.isDimmed(shape) is True
            center = shape.boundingRect().center()
            hit = None
            for candidate in reversed(
                [s for s in win.canvas.shapes if win.canvas.isVisible(s)]
            ):
                if candidate.containsPoint(center):
                    hit = candidate
                    break
            assert hit is shape
        assert len(list(win.IDList)) == 3
        assert [item.text() for item in win.IDList] == ["4", "15", "21"]
    finally:
        shutil.rmtree(root)


def test_12_dimmed_mode_survives_frame_navigation(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                ("f0", [_rect("carp", 15, x=8), _rect("pike", 4, x=50)]),
                ("f1", [_rect("pike", 4, x=52), _rect("carp", 15, x=18)]),
                ("f2", [_rect("carp", 15, x=28), _rect("trout", 9, x=60)]),
                ("f3", [_rect("trout", 9, x=62), _rect("carp", 15, x=36)]),
            ],
        )
        win = _open(qtbot, project)
        _select_track_id(win, 15)
        _enable_dimmed(win)
        assert win._focused_track_id == "15"

        for _ in range(3):
            win.openNextImg()
            assert win._focus_display_mode == "dimmed"
            assert win._focused_track_id == "15"
            assert win.canvas.focus_display_mode == "dimmed"
            assert win.canvas.focus_mode is False
            assert "15" in [str(shape.track_id) for shape in win.canvas.shapes]
            painted = _paint_canvas(win)
            focused = [item for item in painted if item["track_id"] == "15"]
            assert focused and focused[0]["opacity"] == 1.0
            assert painted[-1]["track_id"] == "15"
            for item in painted:
                if item["track_id"] != "15":
                    assert item["opacity"] == FOCUS_DIMMED_OPACITY

        for _ in range(3):
            win.openPrevImg()
            assert win._focus_display_mode == "dimmed"
            assert win._focused_track_id == "15"
            assert win.trackFocusModeCombo.currentData() == "dimmed"
        assert osp.basename(win.filename) == "f0.jpg"
    finally:
        shutil.rmtree(root)


def test_13_dimmed_mode_missing_and_reappearing_track_id(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                ("f0", [_rect("carp", 15, x=8), _rect("pike", 4, x=50)]),
                ("f1", [_rect("pike", 4, x=52), _rect("trout", 9, x=70)]),
                ("f2", [_rect("pike", 4, x=54)]),
                ("f3", [_rect("carp", 15, x=30), _rect("pike", 4, x=58)]),
            ],
        )
        win = _open(qtbot, project)
        _select_track_id(win, 15)
        _enable_dimmed(win)

        win.openNextImg()
        assert osp.basename(win.filename) == "f1.jpg"
        assert win._focus_display_mode == "dimmed"
        assert win._focused_track_id == "15"
        assert [str(shape.track_id) for shape in win.canvas.shapes] == ["4", "9"]
        assert sorted(_visible_track_ids(win)) == ["4", "9"]
        painted = _paint_canvas(win)
        assert {item["track_id"] for item in painted} == {"4", "9"}
        for item in painted:
            assert item["opacity"] == FOCUS_DIMMED_OPACITY
            assert item["highlighted"] is False
        status = _status_blob(win)
        assert "Track ID = 15" in status
        assert "не найден на этом кадре" in status
        assert "Полупрозрачные остальные" in status

        win.openNextImg()
        assert win._focused_track_id == "15"
        assert win._focus_display_mode == "dimmed"
        assert "не найден на этом кадре" in _status_blob(win)

        win.openNextImg()
        assert osp.basename(win.filename) == "f3.jpg"
        assert win._focus_display_mode == "dimmed"
        assert win._focused_track_id == "15"
        painted = _paint_canvas(win)
        assert painted[-1]["track_id"] == "15"
        assert painted[-1]["opacity"] == 1.0
        assert painted[-1]["highlighted"] is True
        pike = next(item for item in painted if item["track_id"] == "4")
        assert pike["opacity"] == FOCUS_DIMMED_OPACITY
        assert win.IDList.selectedItems()
        assert str(win.IDList.selectedItems()[0].shape().track_id) == "15"
        assert "Полупрозрачные остальные: Track ID = 15" in _status_blob(win)
        assert "не найден" not in win.track_focus_status_text()
    finally:
        shutil.rmtree(root)


def test_14_switching_track_id_updates_dimmed_highlight(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                (
                    "f0",
                    [
                        _rect("carp", 15, x=8),
                        _rect("pike", 4, x=48),
                        _rect("trout", 9, x=82),
                    ],
                ),
                (
                    "f1",
                    [
                        _rect("trout", 9, x=70),
                        _rect("carp", 15, x=20),
                        _rect("pike", 4, x=44),
                    ],
                ),
            ],
        )
        win = _open(qtbot, project)
        _select_track_id(win, 15)
        _enable_dimmed(win)
        painted = _paint_canvas(win)
        assert painted[-1]["track_id"] == "15"

        _select_track_id(win, 4)
        assert win._focus_display_mode == "dimmed"
        assert win._focused_track_id == "4"
        painted = _paint_canvas(win)
        assert painted[-1]["track_id"] == "4"
        assert painted[-1]["opacity"] == 1.0
        for item in painted:
            if item["track_id"] != "4":
                assert item["opacity"] == FOCUS_DIMMED_OPACITY
        badges = win.canvas.trackIdBadgePaintInfo()
        focused_badge = next(item for item in badges if item["text"] == "4")
        assert focused_badge["highlighted"] is True
        assert "Полупрозрачные остальные: Track ID = 4" in _status_blob(win)

        win.openNextImg()
        assert win._focused_track_id == "4"
        assert win._focus_display_mode == "dimmed"
        _select_track_id(win, 9)
        assert win._focused_track_id == "9"
        painted = _paint_canvas(win)
        assert painted[-1]["track_id"] == "9"
        assert len(win.canvas.shapes) == 3
    finally:
        shutil.rmtree(root)


def test_15_dimmed_save_and_autosave_keep_all_objects(qtbot):
    root = tempfile.mkdtemp()
    try:
        frames = [
            (
                "f0",
                [
                    _rect("carp", 15, x=8),
                    _rect("pike", 4, x=48),
                    _rect("trout", 9, x=82),
                ],
            ),
            (
                "f1",
                [
                    _rect("pike", 4, x=50),
                    _rect("carp", 15, x=18),
                ],
            ),
        ]
        project = _project(root, "seq", frames)
        originals = {
            stem: _read(osp.join(project, stem + ".json")) for stem, _shapes in frames
        }
        win = _open(qtbot, project)
        before = _snapshot_shapes(win)
        _select_track_id(win, 15)
        _enable_dimmed(win)
        assert len(win.canvas.shapes) == 3
        assert _snapshot_shapes(win) == before

        win.saveFile()
        saved0 = _read(osp.join(project, "f0.json"))
        assert [shape["track_id"] for shape in saved0["shapes"]] == ["15", "4", "9"]
        assert [shape["label"] for shape in saved0["shapes"]] == [
            "carp",
            "pike",
            "trout",
        ]
        assert saved0["shapes"][0]["points"] == originals["f0"]["shapes"][0]["points"]
        assert saved0["shapes"][1]["points"] == originals["f0"]["shapes"][1]["points"]
        assert saved0["shapes"][2]["points"] == originals["f0"]["shapes"][2]["points"]
        for shape in saved0["shapes"]:
            assert "focus_mode" not in shape
            assert "focus_display_mode" not in shape
            assert shape["group_id"] is None

        win._config["auto_save"] = True
        win.setDirty()
        autosaved = _read(osp.join(project, "f0.json"))
        assert [shape["track_id"] for shape in autosaved["shapes"]] == [
            "15",
            "4",
            "9",
        ]
        assert [shape["points"] for shape in autosaved["shapes"]] == [
            shape["points"] for shape in originals["f0"]["shapes"]
        ]

        win.openNextImg()
        assert win._focus_display_mode == "dimmed"
        assert win._focused_track_id == "15"
        assert len(win.canvas.shapes) == 2
        win.setDirty()
        saved1 = _read(osp.join(project, "f1.json"))
        assert [shape["track_id"] for shape in saved1["shapes"]] == ["4", "15"]
        assert [shape["label"] for shape in saved1["shapes"]] == ["pike", "carp"]
        win.saveFile()
        saved1_manual = _read(osp.join(project, "f1.json"))
        assert [shape["track_id"] for shape in saved1_manual["shapes"]] == [
            "4",
            "15",
        ]
        assert [shape["points"] for shape in saved1_manual["shapes"]] == [
            shape["points"] for shape in originals["f1"]["shapes"]
        ]
    finally:
        shutil.rmtree(root)


def test_16_opening_another_project_resets_dimmed_mode(qtbot):
    root = tempfile.mkdtemp()
    try:
        project_a = _project(
            root,
            "alpha",
            [
                ("a0", [_rect("carp", 15, x=8), _rect("pike", 4, x=48)]),
                ("a1", [_rect("carp", 15, x=18)]),
            ],
        )
        project_b = _project(
            root,
            "beta",
            [("b0", [_rect("trout", 2, x=12), _rect("eel", 7, x=50)])],
        )
        before_a = open(osp.join(project_a, "a0.json"), "rb").read()
        win = _open(qtbot, project_a)
        _select_track_id(win, 15)
        _enable_dimmed(win)
        assert win._focused_track_id == "15"

        win.switchProject(project_b)
        assert win._focus_mode is False
        assert win._focus_display_mode == "all"
        assert win._focused_track_id is None
        assert win.canvas.focus_mode is False
        assert win.canvas.focus_display_mode == "all"
        assert win.canvas.focus_track_id is None
        assert win.trackFocusModeCombo.currentData() == "all"
        assert win.actions.trackFocusMode.isChecked() is False
        assert win.actions.trackFocusDimmed.isChecked() is False
        assert {str(shape.track_id) for shape in win.canvas.shapes} == {"2", "7"}
        assert sorted(_visible_track_ids(win)) == ["2", "7"]
        painted = _paint_canvas(win)
        for item in painted:
            assert item["opacity"] == 1.0
            assert item["dimmed"] is False
        assert win.track_focus_status_text() == "Режим фокусировки: Выкл."
        assert open(osp.join(project_a, "a0.json"), "rb").read() == before_a
    finally:
        shutil.rmtree(root)
