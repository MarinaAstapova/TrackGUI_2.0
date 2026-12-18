"""TrackMe 3.0: project isolation, Track IDs, and on-canvas labels."""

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
from labelme.track_ids import duplicate_track_ids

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
    """frames: list of (stem, shapes or None)."""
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


def _ids(path):
    return [shape.get("track_id") for shape in _read(path)["shapes"]]


def _labels(path):
    return [shape.get("label") for shape in _read(path)["shapes"]]


def _unique_labels(win):
    labels = []
    for row in range(win.uniqLabelList.count()):
        labels.append(win.uniqLabelList.item(row).data(QtCore.Qt.UserRole))
    return labels


def _history(win):
    return [
        win.IDDialog.IDList.item(i).text() for i in range(win.IDDialog.IDList.count())
    ]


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


def _qt_shape(label, track_id, x):
    shape = Shape(label=label, shape_type="rectangle", track_id=str(track_id))
    shape.addPoint(QtCore.QPointF(x, 16))
    shape.addPoint(QtCore.QPointF(x + 26, 40))
    shape.close()
    return shape


def test_1_project_switching_drops_previous_state(qtbot):
    root = tempfile.mkdtemp()
    try:
        project_a = _project(
            root,
            "alpha",
            [
                ("a0", [_rect("carp", 7, x=10)]),
                ("a1", [_rect("carp", 8, x=40)]),
            ],
        )
        project_b = _project(
            root,
            "beta",
            [("b0", [_rect("trout", 2, x=12)])],
        )
        before_a = open(osp.join(project_a, "a0.json"), "rb").read()

        win = _open(qtbot, project_a)
        win._config["keep_prev"] = True
        assert any(shape.label == "carp" for shape in win.canvas.shapes)
        assert "7" in [str(shape.track_id) for shape in win.canvas.shapes]
        assert "carp_7" in _unique_labels(win)
        assert "7" in _history(win)
        win.canvas.selectShapes([win.canvas.shapes[0]])
        win.copySelectedShape()
        assert win._copied_shapes

        win.switchProject(project_b)

        assert osp.normpath(win.lastOpenDir) == osp.normpath(project_b)
        assert all(
            osp.normpath(project_b) in osp.normpath(path) for path in win.imageList
        )
        assert all(
            osp.normpath(project_a) not in osp.normpath(path) for path in win.imageList
        )
        assert win.canvas.shapes
        assert {shape.label for shape in win.canvas.shapes} == {"trout"}
        assert {str(shape.track_id) for shape in win.canvas.shapes} == {"2"}
        assert "carp" not in _unique_labels(win)
        assert "carp_7" not in _unique_labels(win)
        assert "7" not in _history(win)
        assert "8" not in _history(win)
        assert not win._copied_shapes
        for backup in win.canvas.shapesBackups:
            assert all(shape.label != "carp" for shape in backup)
        assert open(osp.join(project_a, "a0.json"), "rb").read() == before_a
        assert not any("carp" in text for text in win.track_id_warnings)
    finally:
        shutil.rmtree(root)


def test_2_reopening_project_reloads_saved_annotations(qtbot):
    root = tempfile.mkdtemp()
    try:
        project_a = _project(
            root,
            "alpha",
            [
                ("a0", [_rect("carp", 7, x=10), _rect("pike", 8, x=50)]),
                ("a1", [_rect("carp", 7, x=18)]),
            ],
        )
        project_b = _project(root, "beta", [("b0", None)])
        win = _open(qtbot, project_a)
        assert {str(shape.track_id) for shape in win.canvas.shapes} == {"7", "8"}

        win.switchProject(project_b)
        assert win.canvas.shapes == []

        win.switchProject(project_a)
        assert {shape.label for shape in win.canvas.shapes} == {"carp", "pike"}
        assert {str(shape.track_id) for shape in win.canvas.shapes} == {"7", "8"}
        win.openNextImg()
        assert [shape.label for shape in win.canvas.shapes] == ["carp"]
        assert [str(shape.track_id) for shape in win.canvas.shapes] == ["7"]
        assert _ids(osp.join(project_a, "a0.json")) == ["7", "8"]
        assert _ids(osp.join(project_a, "a1.json")) == ["7"]
    finally:
        shutil.rmtree(root)


def test_3_duplicate_track_id_warns_and_blocks_save(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [("f0", [_rect("fish", 12, x=10)])],
        )
        json_path = osp.join(project, "f0.json")
        original = open(json_path, "rb").read()
        win = _open(qtbot, project)
        assert win._config["validate_label"] is None
        assert duplicate_track_ids(["12", "12"]) == ["12"]

        win.canvas.selectShapes([win.canvas.shapes[0]])
        win.duplicateSelectedShape()

        assert len(win.canvas.shapes) == 2
        assert {str(shape.track_id) for shape in win.canvas.shapes} == {"12"}
        assert all(shape.track_id_conflict for shape in win.canvas.shapes)
        win.canvas.repaint()
        QtWidgets.QApplication.processEvents()
        assert win.track_id_warnings
        warning = win.track_id_warnings[-1]
        assert (
            "Обнаружены две рамки с одинаковым Track ID = 12 на текущем кадре."
            in warning
        )
        assert "уникальный Track ID" in warning
        assert open(json_path, "rb").read() == original
        win.saveFile()
        assert open(json_path, "rb").read() == original
        assert win.dirty is True

        win.canvas.shapes[1].track_id = "13"
        win.note_track_id_used("13")
        win.setDirty()
        assert _ids(json_path) == ["12", "13"]
        assert not any(shape.track_id_conflict for shape in win.canvas.shapes)

        saved = open(json_path, "rb").read()
        shape13 = next(
            shape for shape in win.canvas.shapes if str(shape.track_id) == "13"
        )
        win.canvas.selectShapes([shape13])

        def _set_duplicate():
            if win.IDDialog.isVisible():
                win.IDDialog.edit_track_id.setText("12")
                win.IDDialog.edit.setText("12")
                win.IDDialog.accept()

        QtCore.QTimer.singleShot(0, _set_duplicate)
        win.editID()
        assert {str(shape.track_id) for shape in win.canvas.shapes} == {"12"}
        assert all(shape.track_id_conflict for shape in win.canvas.shapes)
        assert any("Track ID = 12" in text for text in win.track_id_warnings)
        assert open(json_path, "rb").read() == saved
    finally:
        shutil.rmtree(root)


def test_4_same_track_id_across_frames_is_allowed(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                ("f0", [_rect("fish", 9, x=10)]),
                ("f1", [_rect("fish", 9, x=20)]),
            ],
        )
        win = _open(qtbot, project)
        assert win.track_id_warnings == []
        assert [str(shape.track_id) for shape in win.canvas.shapes] == ["9"]
        assert not any(shape.track_id_conflict for shape in win.canvas.shapes)

        win.openNextImg()
        assert [str(shape.track_id) for shape in win.canvas.shapes] == ["9"]
        assert win.track_id_warnings == []
        assert not any(shape.track_id_conflict for shape in win.canvas.shapes)
        win.saveFile()
        data = _read(osp.join(project, "f1.json"))
        assert [shape["track_id"] for shape in data["shapes"]] == ["9"]
        assert [
            shape["track_id"] for shape in _read(osp.join(project, "f0.json"))["shapes"]
        ] == ["9"]
        assert win.dirty is False
    finally:
        shutil.rmtree(root)


def test_5_track_id_display_toggle_does_not_change_json(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [("f0", [_rect("fish", 5, x=8), _rect("fish", 6, x=12)])],
        )
        json_path = osp.join(project, "f0.json")
        win = _open(qtbot, project)
        original = open(json_path, "rb").read()
        points = [
            [(point.x(), point.y()) for point in shape.points]
            for shape in win.canvas.shapes
        ]
        win.canvas.scale = 1.0
        assert win.actions.showTrackIds.text() == "Показывать Track ID"
        assert win.actions.showTrackIds.isChecked()
        assert win.canvas.show_track_ids is True
        win.canvas.repaint()
        QtWidgets.QApplication.processEvents()
        badges_on = win.canvas.trackIdBadges()
        assert [text for text, _rect in badges_on] == ["5", "6"]
        assert not badges_on[0][1].intersects(badges_on[1][1])

        win.actions.showTrackIds.trigger()
        assert win.canvas.show_track_ids is False
        assert win.canvas.trackIdBadges() == []
        assert open(json_path, "rb").read() == original
        assert [
            [(point.x(), point.y()) for point in shape.points]
            for shape in win.canvas.shapes
        ] == points

        win.actions.showTrackIds.trigger()
        assert win.canvas.show_track_ids is True
        assert [text for text, _rect in win.canvas.trackIdBadges()] == ["5", "6"]
        assert open(json_path, "rb").read() == original
        saved = _read(json_path)
        for shape in saved["shapes"]:
            assert "track_id_conflict" not in shape
            assert set(shape) <= {
                "label",
                "points",
                "group_id",
                "description",
                "shape_type",
                "flags",
                "track_id",
                "mask",
            }
    finally:
        shutil.rmtree(root)


def test_6_next_track_id_uses_the_whole_sequence(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [
                ("f0", [_rect("fish", 4, x=10)]),
                ("f1", [_rect("fish", 11, x=10)]),
                ("f2", [_rect("fish", 25, x=10)]),
            ],
        )
        win = _open(qtbot, project)
        # Current frame only has 4; the suggestion must still see 25.
        assert [str(shape.track_id) for shape in win.canvas.shapes] == ["4"]
        assert win.suggest_next_track_id() == 26

        def _accept():
            if win.IDDialog.isVisible():
                assert win.IDDialog.edit_track_id.text() == "26", (
                    win.IDDialog.edit_track_id.text(),
                    win.IDDialog.edit.text(),
                )
                win.IDDialog.validate()

        QtCore.QTimer.singleShot(0, _accept)
        entered = win.IDDialog.popUp(text="26", track_id="26")
        assert entered == "26"
        win.note_track_id_used(entered)
        assert win.suggest_next_track_id() == 27

        def _type_higher():
            if win.IDDialog.isVisible():
                win.IDDialog.edit_track_id.setText("40")
                win.IDDialog.accept()

        QtCore.QTimer.singleShot(0, _type_higher)
        edited = win.IDDialog.popUp(text="27", track_id="27")
        assert edited == "40"
        win.note_track_id_used(edited)
        assert win.suggest_next_track_id() == 41

        # Reusing an existing id on another frame does not rewind the counter.
        win.openNextImg()
        win.note_track_id_used("11")
        assert win.suggest_next_track_id() == 41
    finally:
        shutil.rmtree(root)


def test_7_track_id_counter_restarts_for_an_empty_project(qtbot):
    root = tempfile.mkdtemp()
    try:
        project_a = _project(
            root,
            "alpha",
            [("a0", [_rect("fish", 30, x=10)])],
        )
        project_b = _project(root, "empty", [("b0", None)])
        win = _open(qtbot, project_a)
        assert win.suggest_next_track_id() == 31

        win.switchProject(project_b)
        assert win.canvas.shapes == []
        assert win.suggest_next_track_id() == 1
        assert "30" not in _history(win)

        def _accept():
            if win.IDDialog.isVisible():
                assert win.IDDialog.edit_track_id.text() == "1"
                win.IDDialog.accept()

        QtCore.QTimer.singleShot(0, _accept)
        assert win.IDDialog.popUp(text="1", track_id="1") == "1"
    finally:
        shutil.rmtree(root)


def test_8_saving_after_switch_keeps_projects_separate(qtbot):
    root = tempfile.mkdtemp()
    try:
        project_a = _project(root, "alpha", [("a0", None), ("a1", None)])
        project_b = _project(root, "beta", [("b0", None)])
        win = _open(qtbot, project_a)
        win.loadShapes([_qt_shape("carp", 4, 12)])
        win.note_track_id_used("4")
        win.setDirty()
        alpha_json = osp.join(project_a, "a0.json")
        assert _labels(alpha_json) == ["carp"]
        assert _ids(alpha_json) == ["4"]
        alpha_bytes = open(alpha_json, "rb").read()
        assert not osp.exists(osp.join(project_a, "a1.json"))

        win.switchProject(project_b)
        assert win.canvas.shapes == []
        assert not osp.exists(osp.join(project_b, "b0.json"))
        win.loadShapes([_qt_shape("trout", 8, 20), _qt_shape("eel", 9, 60)])
        win.note_track_id_used("8")
        win.note_track_id_used("9")
        win.setDirty()

        beta_json = osp.join(project_b, "b0.json")
        assert _labels(beta_json) == ["trout", "eel"]
        assert _ids(beta_json) == ["8", "9"]
        assert open(alpha_json, "rb").read() == alpha_bytes
        assert _labels(alpha_json) == ["carp"]
        beta_text = open(beta_json, encoding="utf-8").read()
        assert "carp" not in beta_text
        assert "a0.jpg" not in beta_text
        alpha_text = open(alpha_json, encoding="utf-8").read()
        assert "trout" not in alpha_text
        assert "eel" not in alpha_text
        assert not osp.exists(osp.join(project_a, "a1.json"))
        assert not osp.exists(osp.join(project_b, "a0.json"))
    finally:
        shutil.rmtree(root)


def test_keep_previous_stays_inside_the_open_project(qtbot):
    root = tempfile.mkdtemp()
    try:
        project_a = _project(
            root,
            "alpha",
            [("a0", [_rect("carp", 3, x=10)]), ("a1", None)],
        )
        project_b = _project(root, "beta", [("b0", None)])
        before = open(osp.join(project_a, "a0.json"), "rb").read()
        win = _open(qtbot, project_a)
        win._config["keep_prev"] = True
        win.openNextImg()
        assert [shape.label for shape in win.canvas.shapes] == ["carp"]
        assert [str(shape.track_id) for shape in win.canvas.shapes] == ["3"]
        assert _ids(osp.join(project_a, "a1.json")) == ["3"]
        assert open(osp.join(project_a, "a0.json"), "rb").read() == before
        assert win.track_id_warnings == []

        win.switchProject(project_b)
        assert win.canvas.shapes == []
        assert not osp.exists(osp.join(project_b, "b0.json"))
        assert open(osp.join(project_a, "a0.json"), "rb").read() == before
    finally:
        shutil.rmtree(root)


def test_preexisting_duplicate_track_ids_warn_without_rewriting(qtbot):
    root = tempfile.mkdtemp()
    try:
        project = _project(
            root,
            "seq",
            [("f0", [_rect("fish", 3, x=10), _rect("fish", 3, x=50)])],
        )
        json_path = osp.join(project, "f0.json")
        before = open(json_path, "rb").read()
        win = _open(qtbot, project)
        assert any("Track ID = 3" in text for text in win.track_id_warnings)
        assert "не изменены" in win.track_id_warnings[-1]
        assert all(shape.track_id_conflict for shape in win.canvas.shapes)
        assert open(json_path, "rb").read() == before
        assert _ids(json_path) == ["3", "3"]
    finally:
        shutil.rmtree(root)
