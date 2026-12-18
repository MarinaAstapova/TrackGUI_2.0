from qtpy import QT_VERSION
from qtpy import QtCore
from qtpy import QtGui
from qtpy import QtWidgets

import labelme.utils
from labelme.logger import logger

QT5 = QT_VERSION[0] == "5"


# TODO(unknown):
# - Calculate optimal position so as not to go out of screen area.


class IDQLineEdit(QtWidgets.QLineEdit):
    def setListWidget(self, list_widget):
        self.list_widget = list_widget

    def keyPressEvent(self, e):
        if e.key() in [QtCore.Qt.Key_Up, QtCore.Qt.Key_Down]:
            self.list_widget.keyPressEvent(e)
        else:
            super(IDQLineEdit, self).keyPressEvent(e)


class IDDialog(QtWidgets.QDialog):
    def __init__(
        self,
        text="Enter object id",
        parent=None,
        ids=None,
        sort_ids=True,
        show_text_field=True,
        completion="startswith",
        fit_to_content=None
    ):
        if fit_to_content is None:
            fit_to_content = {"row": False, "column": True}
        self._fit_to_content = fit_to_content

        super(IDDialog, self).__init__(parent)
        self.edit = IDQLineEdit()
        self.edit.setPlaceholderText(text)
        self.edit.setValidator(labelme.utils.labelValidator())
        self.edit.editingFinished.connect(self.postProcess)
        self.edit.textChanged.connect(self._syncTrackIdFromEdit)

        self.edit_track_id = QtWidgets.QLineEdit()
        self.edit_track_id.setPlaceholderText("Track ID")
        self.edit_track_id.setValidator(
            QtGui.QRegExpValidator(QtCore.QRegExp(r"\d*"), None)
        )
        self.edit_track_id.textChanged.connect(self._syncEditFromTrackId)
        layout = QtWidgets.QVBoxLayout()
        if show_text_field:
            layout_edit = QtWidgets.QHBoxLayout()
            layout_edit.addWidget(self.edit, 6)
            layout_edit.addWidget(self.edit_track_id, 2)
            layout.addLayout(layout_edit)
        # buttons
        self.buttonBox = bb = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel,
            QtCore.Qt.Horizontal,
            self,
        )
        bb.button(bb.Ok).setIcon(labelme.utils.newIcon("done"))
        bb.button(bb.Cancel).setIcon(labelme.utils.newIcon("undo"))
        bb.accepted.connect(self.validate)
        bb.rejected.connect(self.reject)
        layout.addWidget(bb)
        # ID_list
        self.IDList = QtWidgets.QListWidget()
        if self._fit_to_content["row"]:
            self.IDList.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        if self._fit_to_content["column"]:
            self.IDList.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self._sort_labels = sort_ids
        if ids:
            self.IDList.addItems(ids)
        if self._sort_labels:
            self.IDList.sortItems()
        else:
            self.IDList.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        self.IDList.currentItemChanged.connect(self.IDSelected)
        self.IDList.itemDoubleClicked.connect(self.IDDoubleClicked)
        self._suppress_selection = False
        self._accepted_track_id = None
        self.IDList.setFixedHeight(150)
        self.edit.setListWidget(self.IDList)
        layout.addWidget(self.IDList)
        self.setLayout(layout)
        # completion
        # completer = QtWidgets.QCompleter()
        # if not QT5 and completion != "startswith":
        #     logger.warn(
        #         "completion other than 'startswith' is only "
        #         "supported with Qt5. Using 'startswith'"
        #     )
        #     completion = "startswith"
        # if completion == "startswith":
        #     completer.setCompletionMode(QtWidgets.QCompleter.InlineCompletion)
        #     # Default settings.
        #     # completer.setFilterMode(QtCore.Qt.MatchStartsWith)
        # elif completion == "contains":
        #     completer.setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        #     completer.setFilterMode(QtCore.Qt.MatchContains)
        # else:
        #     raise ValueError("Unsupported completion: {}".format(completion))
        # completer.setModel(self.IDList.model())
        completer = QtWidgets.QCompleter(self.IDList.model(), self)
        completer.activated.connect(self.popUp)
        self.edit.setCompleter(completer)

    def addIDHistory(self, id):
        if id is None:
            return
        id = str(id)
        if id == "" or id == "None":
            return
        if self.IDList.findItems(id, QtCore.Qt.MatchExactly):
            return
        self.IDList.addItem(id)
        if self._sort_labels:
            self.IDList.sortItems()

    def clearHistory(self):
        """Drop project-specific Track ID history. Does not touch disk."""
        self.IDList.clear()
        self.edit.clear()
        self.edit_track_id.clear()

    def _stripped(self, value):
        if value is None:
            return ""
        if hasattr(value, "strip"):
            return value.strip()
        return str(value).trimmed()

    def _syncTrackIdFromEdit(self, text):
        if not self.edit.hasFocus():
            return
        if self.edit_track_id.text() != text:
            self.edit_track_id.setText(text)

    def _syncEditFromTrackId(self, text):
        if not self.edit_track_id.hasFocus():
            return
        if self.edit.text() != text:
            self.edit.setText(text)

    def prefill(self, text=None, track_id=None):
        """Show ``track_id`` in the Track ID field and the primary field."""
        if track_id is None:
            track_value = "" if text is None else str(text)
        else:
            track_value = str(track_id)
        if text is None:
            text = track_value
        else:
            text = str(text)
        self.edit.setText(text)
        self.edit_track_id.setText(track_value)
        self.edit.setSelection(0, len(text))
        self.edit_track_id.setSelection(0, len(track_value))

    def currentTrackId(self):
        """Track ID entered by the user. The Track ID field wins when set."""
        track_text = self._stripped(self.edit_track_id.text())
        if track_text:
            return track_text
        return self._stripped(self.edit.text())

    def IDSelected(self, item):
        if item is None or self._suppress_selection:
            return
        self.edit.setText(item.text())
        self.edit_track_id.setText(item.text())

    def _enable_selection(self):
        self._suppress_selection = False

    def validate(self):
        self._accepted_track_id = self.currentTrackId()
        if self._accepted_track_id:
            self.accept()

    def accept(self):
        # Snapshot before close. Closing the dialog can move the history
        # selection and would otherwise replace the Track ID the user confirmed.
        if not self._accepted_track_id:
            self._accepted_track_id = self.currentTrackId()
        self._suppress_selection = True
        super(IDDialog, self).accept()

    def IDDoubleClicked(self,item):
        self.validate()

    def postProcess(self):
        text = self.edit.text()
        if hasattr(text, "strip"):
            text = text.strip()
        else:
            text = text.trimmed()
        self.edit.setText(text)

    def popUp(self, text=None, move=True, track_id=None):
        if self._fit_to_content["row"]:
            self.IDList.setMinimumHeight(
                self.IDList.sizeHintForRow(0) * self.IDList.count() + 2
            )
        if self._fit_to_content["column"]:
            self.IDList.setMinimumWidth(self.IDList.sizeHintForColumn(0) + 2)
        # if text is None, the previous label in self.edit is kept
        if text is None and track_id is None:
            text = self.edit.text()
        # Ignore the history list's current row until the dialog is up.
        # Otherwise opening the dialog replaces the suggested Track ID
        # with whatever row was left selected from the previous shape.
        self._suppress_selection = True
        self._accepted_track_id = None
        self.IDList.setCurrentItem(None)
        self.prefill(text=text, track_id=track_id)
        text = self.edit.text()

        items = self.IDList.findItems(text, QtCore.Qt.MatchFixedString)
        if items:
            if len(items) != 1:
                logger.warning("ID list has duplicate '{}'".format(text))
            self.IDList.setCurrentItem(items[0])
            row = self.IDList.row(items[0])
            self.edit.completer().setCurrentRow(row)
        self.prefill(text=text, track_id=track_id if track_id is not None else text)

        self.setWindowTitle(self.tr("Track ID"))
        self.edit_track_id.setFocus(QtCore.Qt.PopupFocusReason)
        QtCore.QTimer.singleShot(0, self._enable_selection)
        if move:
            self.move(QtGui.QCursor.pos())
        if self.exec_():
            if self._accepted_track_id:
                return self._accepted_track_id
            return self.currentTrackId()
        else:
            return None
