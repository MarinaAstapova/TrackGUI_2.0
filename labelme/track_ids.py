"""Track ID helpers that do not depend on label-name validation.

The same Track ID may identify one object across frames. Two shapes on the
same frame must not share a Track ID. ``validate_label`` is intentionally
not consulted here.
"""


def track_id_key(track_id):
    """Return a comparable key, or None when the value is not a Track ID."""
    if track_id is None:
        return None
    text = str(track_id).strip()
    if text == "" or text.lower() == "none":
        return None
    if text.isdigit():
        # "12" and "012" are the same Track ID.
        return str(int(text))
    return text


def parse_track_id_int(track_id):
    key = track_id_key(track_id)
    if key is None or not str(key).isdigit():
        return None
    return int(key)


def duplicate_track_ids(track_ids):
    """Return duplicate Track ID keys in first-seen order."""
    counts = {}
    order = []
    for track_id in track_ids:
        key = track_id_key(track_id)
        if key is None:
            continue
        if key not in counts:
            order.append(key)
            counts[key] = 0
        counts[key] += 1
    return [key for key in order if counts[key] > 1]


def next_track_id_from_values(track_ids):
    """Next free numeric Track ID: max + 1, or 1 when none exist."""
    max_id = None
    for track_id in track_ids:
        number = parse_track_id_int(track_id)
        if number is None:
            continue
        if max_id is None or number > max_id:
            max_id = number
    if max_id is None:
        return 1
    return max_id + 1


def format_duplicate_warning(track_id):
    return (
        "Обнаружены две рамки с одинаковым Track ID = {tid} на текущем кадре. "
        "Каждому объекту на одном кадре должен соответствовать уникальный "
        "Track ID. Измените идентификатор одной из рамок."
    ).format(tid=track_id)


def format_preexisting_warning(problems):
    """Build a load-time warning. ``problems`` is (frame name, track id)."""
    lines = [
        "В загруженных аннотациях найдены повторяющиеся Track ID на одном "
        "кадре. Исходные JSON-файлы не изменены и не удалены."
    ]
    for frame_name, track_id in problems:
        lines.append(
            "Кадр {frame}: обнаружены рамки с одинаковым Track ID = {tid}.".format(
                frame=frame_name,
                tid=track_id,
            )
        )
    lines.append(
        "Каждому объекту на одном кадре должен соответствовать уникальный " "Track ID."
    )
    return "\n".join(lines)
